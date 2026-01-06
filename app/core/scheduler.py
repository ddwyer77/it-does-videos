"""Scheduler for orchestrating batch processing with QThreadPool."""

from pathlib import Path
from typing import List, Optional, Callable
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from .models import JobItem, JobConfig, JobStatus, AudioLengthBehavior, LongAudioMode
from .replicate_client import ReplicateClient
from .ffmpeg_mux import (
    mux_audio_to_video, find_ffmpeg, extract_last_frame,
    concatenate_videos, get_media_duration
)
from .logger import DualLogger


class WorkerSignals(QObject):
    """Signals for worker threads to communicate with main thread."""
    
    # Signal emitted when a task completes: (item_index, stage, success, error_msg)
    task_completed = Signal(int, str, bool, str)
    
    # Signal for progress updates: (item_index, stage, message)
    progress_update = Signal(int, str, str)


class ExpandWorker(QRunnable):
    """Worker for image expansion stage."""
    
    def __init__(
        self,
        item_index: int,
        item: JobItem,
        config: JobConfig,
        client: ReplicateClient,
        logger: DualLogger,
        output_dir: Path
    ):
        super().__init__()
        self.item_index = item_index
        self.item = item
        self.config = config
        self.client = client
        self.logger = logger
        self.output_dir = output_dir
        self.signals = WorkerSignals()
    
    @Slot()
    def run(self):
        """Run the expansion task."""
        try:
            base_name = self.item.get_base_name()
            self.logger.info(f"[{base_name}] Starting image expansion")
            self.signals.progress_update.emit(self.item_index, "expand", "Expanding...")
            
            # Expand image
            success, output_url, pred_id, metadata = self.client.expand_image(
                self.item.image_path,
                self.config.target_aspect
            )
            
            if not success:
                error_msg = metadata.get('error', 'Unknown error')
                self.logger.error(f"[{base_name}] Expand failed: {error_msg}")
                self.signals.task_completed.emit(self.item_index, "expand", False, error_msg)
                return
            
            # Download expanded image
            expanded_path = self.output_dir / f"{base_name}__expanded.png"
            download_success, download_error = self.client.download_file(output_url, expanded_path)
            
            if not download_success:
                self.logger.error(f"[{base_name}] Download failed: {download_error}")
                self.signals.task_completed.emit(self.item_index, "expand", False, download_error)
                return
            
            self.item.expanded_image_path = expanded_path
            self.item.expand_prediction_id = pred_id
            
            self.logger.info(f"[{base_name}] Expand complete: {expanded_path.name}")
            self.signals.task_completed.emit(self.item_index, "expand", True, "")
            
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            self.logger.error(f"[{self.item.get_base_name()}] {error_msg}")
            self.signals.task_completed.emit(self.item_index, "expand", False, error_msg)


class VideoWorker(QRunnable):
    """Worker for video generation stage."""
    
    def __init__(
        self,
        item_index: int,
        item: JobItem,
        config: JobConfig,
        client: ReplicateClient,
        logger: DualLogger,
        output_dir: Path
    ):
        super().__init__()
        self.item_index = item_index
        self.item = item
        self.config = config
        self.client = client
        self.logger = logger
        self.output_dir = output_dir
        self.signals = WorkerSignals()
    
    @Slot()
    def run(self):
        """Run the video generation task."""
        try:
            base_name = self.item.get_base_name()
            self.logger.info(f"[{base_name}] Starting video generation")
            self.signals.progress_update.emit(self.item_index, "video", "Generating video...")
            
            # Check we have expanded image
            if not self.item.expanded_image_path or not self.item.expanded_image_path.exists():
                error_msg = "Expanded image not found"
                self.logger.error(f"[{base_name}] {error_msg}")
                self.signals.task_completed.emit(self.item_index, "video", False, error_msg)
                return
            
            # Log the image being used
            self.logger.info(f"[{base_name}] Using expanded image: {self.item.expanded_image_path.name}")
            self.logger.info(f"[{base_name}] Image size: {self.item.expanded_image_path.stat().st_size / 1024:.1f} KB")
            
            # Generate video
            success, output_url, pred_id, metadata = self.client.generate_video(
                self.item.expanded_image_path,
                self.config.prompt,
                self.config.video_length_seconds
            )
            
            if not success:
                error_msg = metadata.get('error', 'Unknown error')
                self.logger.error(f"[{base_name}] Video generation failed: {error_msg}")
                self.signals.task_completed.emit(self.item_index, "video", False, error_msg)
                return
            
            # Download video
            raw_video_path = self.output_dir / f"{base_name}__hailuo.mp4"
            download_success, download_error = self.client.download_file(output_url, raw_video_path)
            
            if not download_success:
                self.logger.error(f"[{base_name}] Download failed: {download_error}")
                self.signals.task_completed.emit(self.item_index, "video", False, download_error)
                return
            
            self.item.raw_video_path = raw_video_path
            self.item.video_prediction_id = pred_id
            self.item.video_predict_time = metadata.get('predict_time')
            
            predict_time_str = f" ({self.item.video_predict_time:.1f}s)" if self.item.video_predict_time else ""
            self.logger.info(f"[{base_name}] Video complete{predict_time_str}: {raw_video_path.name}")
            self.signals.task_completed.emit(self.item_index, "video", True, "")
            
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            self.logger.error(f"[{self.item.get_base_name()}] {error_msg}")
            self.signals.task_completed.emit(self.item_index, "video", False, error_msg)


class MuxWorker(QRunnable):
    """Worker for audio muxing stage."""
    
    def __init__(
        self,
        item_index: int,
        item: JobItem,
        config: JobConfig,
        logger: DualLogger,
        output_dir: Path,
        client: 'ReplicateClient',
        raw_videos_dir: Path
    ):
        super().__init__()
        self.item_index = item_index
        self.item = item
        self.config = config
        self.logger = logger
        self.output_dir = output_dir
        self.client = client
        self.raw_videos_dir = raw_videos_dir
        self.signals = WorkerSignals()
    
    @Slot()
    def run(self):
        """Run the audio muxing task."""
        try:
            base_name = self.item.get_base_name()
            
            # Check if we have audio assigned
            if not self.item.assigned_audio_path:
                self.logger.info(f"[{base_name}] No audio assigned, skipping mux")
                self.signals.task_completed.emit(self.item_index, "mux", True, "skipped")
                return
            
            self.logger.info(f"[{base_name}] Starting audio mux")
            self.signals.progress_update.emit(self.item_index, "mux", "Muxing audio...")
            
            # Check we have raw video
            if not self.item.raw_video_path or not self.item.raw_video_path.exists():
                error_msg = "Raw video not found"
                self.logger.error(f"[{base_name}] {error_msg}")
                self.signals.task_completed.emit(self.item_index, "mux", False, error_msg)
                return
            
            # Determine audio behavior
            loop_audio = self.config.audio_length_behavior == AudioLengthBehavior.LOOP_AUDIO
            trim_video = self.config.audio_length_behavior == AudioLengthBehavior.TRIM_VIDEO
            
            # Handle long audio with double generation if needed
            video_to_mux = self.item.raw_video_path
            
            if self.config.loop_video_for_long_audio and self.config.long_audio_mode == LongAudioMode.DOUBLE_GENERATION:
                # Get durations
                audio_duration = get_media_duration(self.item.assigned_audio_path)
                video_duration = get_media_duration(self.item.raw_video_path)
                
                if audio_duration and video_duration and audio_duration > video_duration + 1:
                    self.logger.info(f"[{base_name}] Audio ({audio_duration:.1f}s) > video ({video_duration:.1f}s), generating second video")
                    
                    # Calculate how much more video we need
                    remaining_duration = audio_duration - video_duration
                    
                    # Determine optimal duration for second video (6s or 10s)
                    if remaining_duration <= 6:
                        second_video_duration = 6
                    else:
                        second_video_duration = 10
                    
                    self.logger.info(f"[{base_name}] Using {second_video_duration}s for second video")
                    self.signals.progress_update.emit(self.item_index, "mux", f"Extracting last frame...")
                    
                    # Extract last frame
                    last_frame_path = self.raw_videos_dir / f"{base_name}__lastframe.png"
                    success, error_msg = extract_last_frame(
                        self.item.raw_video_path,
                        last_frame_path,
                        find_ffmpeg()
                    )
                    
                    if not success:
                        self.logger.error(f"[{base_name}] Failed to extract last frame: {error_msg}")
                        self.signals.task_completed.emit(self.item_index, "mux", False, error_msg)
                        return
                    
                    self.logger.info(f"[{base_name}] Generating second video from last frame")
                    self.signals.progress_update.emit(self.item_index, "mux", f"Generating second video ({second_video_duration}s)...")
                    
                    # Generate second video
                    try:
                        second_video_url, _ = self.client.generate_video(
                            last_frame_path,
                            self.config.prompt,
                            duration=second_video_duration
                        )
                        
                        # Download second video
                        second_video_path = self.raw_videos_dir / f"{base_name}__second.mp4"
                        self.client.download_file(second_video_url, second_video_path)
                        self.logger.info(f"[{base_name}] Second video generated")
                        
                    except Exception as e:
                        error_msg = f"Second video generation failed: {str(e)}"
                        self.logger.error(f"[{base_name}] {error_msg}")
                        self.signals.task_completed.emit(self.item_index, "mux", False, error_msg)
                        return
                    
                    # Concatenate videos
                    self.logger.info(f"[{base_name}] Concatenating videos")
                    self.signals.progress_update.emit(self.item_index, "mux", "Concatenating videos...")
                    
                    concatenated_path = self.raw_videos_dir / f"{base_name}__concatenated.mp4"
                    success, error_msg = concatenate_videos(
                        [self.item.raw_video_path, second_video_path],
                        concatenated_path,
                        find_ffmpeg()
                    )
                    
                    if not success:
                        self.logger.error(f"[{base_name}] Failed to concatenate: {error_msg}")
                        self.signals.task_completed.emit(self.item_index, "mux", False, error_msg)
                        return
                    
                    # Use concatenated video for muxing
                    video_to_mux = concatenated_path
                    self.logger.info(f"[{base_name}] Videos concatenated successfully")
            
            # Mux audio
            final_video_path = self.output_dir / f"{base_name}__final.mp4"
            self.signals.progress_update.emit(self.item_index, "mux", "Muxing audio...")
            
            success, error_msg = mux_audio_to_video(
                video_to_mux,
                self.item.assigned_audio_path,
                final_video_path,
                loop_audio=loop_audio,
                trim_video=trim_video,
                loop_video_for_long_audio=self.config.loop_video_for_long_audio and self.config.long_audio_mode == LongAudioMode.DUPLICATE_REVERSE,
                ffmpeg_path=find_ffmpeg()
            )
            
            if not success:
                self.logger.error(f"[{base_name}] Mux failed: {error_msg}")
                self.signals.task_completed.emit(self.item_index, "mux", False, error_msg)
                return
            
            self.item.final_video_path = final_video_path
            
            self.logger.info(f"[{base_name}] Mux complete: {final_video_path.name}")
            self.signals.task_completed.emit(self.item_index, "mux", True, "")
            
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            self.logger.error(f"[{self.item.get_base_name()}] {error_msg}")
            self.signals.task_completed.emit(self.item_index, "mux", False, error_msg)


class BatchScheduler(QObject):
    """Orchestrates batch processing across stages."""
    
    # Signals for UI updates
    job_started = Signal()
    job_completed = Signal()
    item_updated = Signal(int)  # item_index
    stage_progress_updated = Signal(str, int, int)  # stage, done, total
    
    def __init__(
        self,
        items: List[JobItem],
        config: JobConfig,
        logger: DualLogger,
        output_paths: dict
    ):
        super().__init__()
        self.items = items
        self.config = config
        self.logger = logger
        self.output_paths = output_paths
        
        # Thread pool
        self.thread_pool = QThreadPool.globalInstance()
        
        # Replicate client
        self.client = ReplicateClient(config.replicate_token)
        
        # Cancellation flag
        self.cancelled = False
        
        # Stage tracking
        self.active_workers = {"expand": 0, "video": 0, "mux": 0}
        
    def start(self):
        """Start the batch processing."""
        self.cancelled = False
        self.job_started.emit()
        
        self.logger.info(f"Starting batch job: {len(self.items)} items")
        self.logger.info(f"Concurrency - Expand: {self.config.expand_concurrency}, "
                        f"Video: {self.config.video_concurrency}, "
                        f"Mux: {self.config.mux_concurrency}")
        
        # Start expand tasks
        self._schedule_expand_tasks()
    
    def cancel(self):
        """Cancel the job (stop submitting new tasks)."""
        self.cancelled = True
        self.logger.warning("Job cancelled by user")
        
        # Mark all queued items as cancelled
        for item in self.items:
            if item.expand_status == JobStatus.QUEUED:
                item.expand_status = JobStatus.CANCELLED
            if item.video_status == JobStatus.QUEUED:
                item.video_status = JobStatus.CANCELLED
            if item.mux_status == JobStatus.QUEUED:
                item.mux_status = JobStatus.CANCELLED
    
    def retry_failed(self):
        """Retry all failed items from their failed stage."""
        retry_count = 0
        
        for item in self.items:
            # Reset failed stages to queued
            if item.expand_status == JobStatus.FAILED:
                item.expand_status = JobStatus.QUEUED
                item.expand_error = None
                retry_count += 1
            elif item.video_status == JobStatus.FAILED:
                item.video_status = JobStatus.QUEUED
                item.video_error = None
                retry_count += 1
            elif item.mux_status == JobStatus.FAILED:
                item.mux_status = JobStatus.QUEUED
                item.mux_error = None
                retry_count += 1
        
        if retry_count > 0:
            self.logger.info(f"Retrying {retry_count} failed items")
            self.cancelled = False
            
            # Re-schedule tasks
            self._schedule_expand_tasks()
            self._schedule_video_tasks()
            self._schedule_mux_tasks()
        else:
            self.logger.info("No failed items to retry")
    
    def _schedule_expand_tasks(self):
        """Schedule expand tasks up to concurrency limit."""
        if self.cancelled:
            return
        
        for i, item in enumerate(self.items):
            if self.active_workers["expand"] >= self.config.expand_concurrency:
                break
            
            if item.expand_status == JobStatus.QUEUED:
                item.expand_status = JobStatus.RUNNING
                self.active_workers["expand"] += 1
                
                worker = ExpandWorker(
                    i, item, self.config, self.client, self.logger,
                    self.output_paths['expanded_images']
                )
                worker.signals.task_completed.connect(self._on_expand_completed)
                worker.signals.progress_update.connect(self._on_progress_update)
                
                self.thread_pool.start(worker)
                self.item_updated.emit(i)
        
        self._update_stage_progress()
    
    def _schedule_video_tasks(self):
        """Schedule video tasks up to concurrency limit."""
        if self.cancelled:
            return
        
        for i, item in enumerate(self.items):
            if self.active_workers["video"] >= self.config.video_concurrency:
                break
            
            if (item.video_status == JobStatus.QUEUED and 
                item.expand_status == JobStatus.DONE):
                item.video_status = JobStatus.RUNNING
                self.active_workers["video"] += 1
                
                worker = VideoWorker(
                    i, item, self.config, self.client, self.logger,
                    self.output_paths['raw_videos']
                )
                worker.signals.task_completed.connect(self._on_video_completed)
                worker.signals.progress_update.connect(self._on_progress_update)
                
                self.thread_pool.start(worker)
                self.item_updated.emit(i)
        
        self._update_stage_progress()
    
    def _schedule_mux_tasks(self):
        """Schedule mux tasks up to concurrency limit."""
        if self.cancelled:
            return
        
        for i, item in enumerate(self.items):
            if self.active_workers["mux"] >= self.config.mux_concurrency:
                break
            
            if (item.mux_status == JobStatus.QUEUED and 
                item.video_status == JobStatus.DONE):
                
                # Skip mux if no audio
                if not item.assigned_audio_path:
                    item.mux_status = JobStatus.SKIPPED
                    self.item_updated.emit(i)
                    continue
                
                item.mux_status = JobStatus.RUNNING
                self.active_workers["mux"] += 1
                
                worker = MuxWorker(
                    i, item, self.config, self.logger,
                    self.output_paths['final_videos'],
                    self.client,
                    self.output_paths['raw_videos']
                )
                worker.signals.task_completed.connect(self._on_mux_completed)
                worker.signals.progress_update.connect(self._on_progress_update)
                
                self.thread_pool.start(worker)
                self.item_updated.emit(i)
        
        self._update_stage_progress()
    
    @Slot(int, str, bool, str)
    def _on_expand_completed(self, item_index: int, stage: str, success: bool, error_msg: str):
        """Handle expand task completion."""
        item = self.items[item_index]
        self.active_workers["expand"] -= 1
        
        if success:
            item.expand_status = JobStatus.DONE
        else:
            item.expand_status = JobStatus.FAILED
            item.expand_error = error_msg
        
        self.item_updated.emit(item_index)
        self._update_stage_progress()
        
        # Schedule next tasks
        self._schedule_expand_tasks()
        if success:
            self._schedule_video_tasks()
        
        self._check_job_complete()
    
    @Slot(int, str, bool, str)
    def _on_video_completed(self, item_index: int, stage: str, success: bool, error_msg: str):
        """Handle video task completion."""
        item = self.items[item_index]
        self.active_workers["video"] -= 1
        
        if success:
            item.video_status = JobStatus.DONE
        else:
            item.video_status = JobStatus.FAILED
            item.video_error = error_msg
        
        self.item_updated.emit(item_index)
        self._update_stage_progress()
        
        # Schedule next tasks
        self._schedule_video_tasks()
        if success:
            self._schedule_mux_tasks()
        
        self._check_job_complete()
    
    @Slot(int, str, bool, str)
    def _on_mux_completed(self, item_index: int, stage: str, success: bool, error_msg: str):
        """Handle mux task completion."""
        item = self.items[item_index]
        self.active_workers["mux"] -= 1
        
        if error_msg == "skipped":
            item.mux_status = JobStatus.SKIPPED
        elif success:
            item.mux_status = JobStatus.DONE
        else:
            item.mux_status = JobStatus.FAILED
            item.mux_error = error_msg
        
        self.item_updated.emit(item_index)
        self._update_stage_progress()
        
        # Schedule next tasks
        self._schedule_mux_tasks()
        
        self._check_job_complete()
    
    @Slot(int, str, str)
    def _on_progress_update(self, item_index: int, stage: str, message: str):
        """Handle progress update from worker."""
        pass  # Could be used for more detailed UI updates
    
    def _update_stage_progress(self):
        """Update and emit stage progress."""
        for stage_name, status_attr in [
            ("expand", "expand_status"),
            ("video", "video_status"),
            ("mux", "mux_status")
        ]:
            done = sum(1 for item in self.items 
                      if getattr(item, status_attr) in [JobStatus.DONE, JobStatus.SKIPPED])
            total = len(self.items)
            self.stage_progress_updated.emit(stage_name, done, total)
    
    def _check_job_complete(self):
        """Check if all items are complete."""
        all_done = all(
            item.expand_status in [JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED] and
            item.video_status in [JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED] and
            item.mux_status in [JobStatus.DONE, JobStatus.FAILED, JobStatus.SKIPPED, JobStatus.CANCELLED]
            for item in self.items
        )
        
        if all_done and sum(self.active_workers.values()) == 0:
            self.logger.info("Batch job complete")
            self.job_completed.emit()

