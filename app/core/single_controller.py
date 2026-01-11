"""Controller for single-item video generation workflow."""

from pathlib import Path
from typing import Optional, Dict, Any
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from dataclasses import dataclass

from .replicate_client import ReplicateClient
from .ffmpeg_mux import (
    mux_audio_to_video, find_ffmpeg, extract_last_frame,
    concatenate_videos, get_media_duration
)


@dataclass
class SingleSessionState:
    """Holds state for a single video generation session."""
    image_path: Optional[Path] = None
    audio_path: Optional[Path] = None
    expanded_image_path: Optional[Path] = None
    raw_video_path: Optional[Path] = None
    final_video_path: Optional[Path] = None
    
    expand_prediction_id: Optional[str] = None
    video_prediction_id: Optional[str] = None
    expand_time: Optional[float] = None
    video_time: Optional[float] = None


class SingleWorkerSignals(QObject):
    """Signals for single workers."""
    stage_started = Signal(str)  # stage name
    stage_completed = Signal(str, dict)  # stage name, outputs dict
    stage_failed = Signal(str, str)  # stage name, error message
    log = Signal(str)  # log message
    progress_update = Signal(str, str)  # stage, message


class ExpandSingleWorker(QRunnable):
    """Worker for expanding a single image."""
    
    def __init__(self, image_path: Path, output_dir: Path, client: ReplicateClient):
        super().__init__()
        self.image_path = image_path
        self.output_dir = output_dir
        self.client = client
        self.signals = SingleWorkerSignals()
    
    @Slot()
    def run(self):
        try:
            self.signals.stage_started.emit("expand")
            self.signals.log.emit(f"Starting image expansion...")
            
            # Expand image
            success, output_url, pred_id, metadata = self.client.expand_image(
                self.image_path,
                "9:16"
            )
            
            if not success:
                error_msg = metadata.get('error', 'Unknown error')
                self.signals.stage_failed.emit("expand", error_msg)
                return
            
            # Download expanded image
            expanded_path = self.output_dir / f"{self.image_path.stem}__expanded.png"
            download_success, download_error = self.client.download_file(output_url, expanded_path)
            
            if not download_success:
                self.signals.stage_failed.emit("expand", download_error)
                return
            
            self.signals.log.emit(f"Expand complete: {expanded_path.name}")
            self.signals.stage_completed.emit("expand", {
                'expanded_path': expanded_path,
                'prediction_id': pred_id,
                'expand_time': metadata.get('predict_time')
            })
            
        except Exception as e:
            self.signals.stage_failed.emit("expand", str(e))


class VideoSingleWorker(QRunnable):
    """Worker for generating a single video."""
    
    def __init__(self, image_path: Path, prompt: str, output_dir: Path, 
                 client: ReplicateClient, duration: int = 10):
        super().__init__()
        self.image_path = image_path
        self.prompt = prompt
        self.output_dir = output_dir
        self.client = client
        self.duration = duration
        self.signals = SingleWorkerSignals()
    
    @Slot()
    def run(self):
        try:
            self.signals.stage_started.emit("video")
            self.signals.log.emit(f"Starting video generation ({self.duration}s)...")
            
            # Validate image exists
            if not self.image_path.exists():
                self.signals.stage_failed.emit("video", f"Image not found: {self.image_path}")
                return
            
            # Generate video
            success, output_url, pred_id, metadata = self.client.generate_video(
                self.image_path,
                self.prompt,
                duration=self.duration
            )
            
            if not success:
                error_msg = metadata.get('error', 'Unknown error')
                self.signals.stage_failed.emit("video", error_msg)
                return
            
            # Download video
            video_path = self.output_dir / f"{self.image_path.stem}__video.mp4"
            download_success, download_error = self.client.download_file(output_url, video_path)
            
            if not download_success:
                self.signals.stage_failed.emit("video", download_error)
                return
            
            self.signals.log.emit(f"Video generation complete: {video_path.name}")
            self.signals.stage_completed.emit("video", {
                'video_path': video_path,
                'prediction_id': pred_id,
                'video_time': metadata.get('predict_time')
            })
            
        except Exception as e:
            self.signals.stage_failed.emit("video", str(e))


class MuxSingleWorker(QRunnable):
    """Worker for muxing audio to a single video."""
    
    def __init__(self, video_path: Path, audio_path: Path, output_path: Path,
                 loop_audio: bool, trim_video: bool, loop_video_for_long_audio: bool,
                 long_audio_mode: str, prompt: str, client: ReplicateClient,
                 raw_videos_dir: Path):
        super().__init__()
        self.video_path = video_path
        self.audio_path = audio_path
        self.output_path = output_path
        self.loop_audio = loop_audio
        self.trim_video = trim_video
        self.loop_video_for_long_audio = loop_video_for_long_audio
        self.long_audio_mode = long_audio_mode
        self.prompt = prompt
        self.client = client
        self.raw_videos_dir = raw_videos_dir
        self.signals = SingleWorkerSignals()
    
    @Slot()
    def run(self):
        try:
            self.signals.stage_started.emit("mux")
            self.signals.log.emit("Starting audio muxing...")
            
            # Handle long audio with double generation if needed
            video_to_mux = self.video_path
            
            if self.loop_video_for_long_audio and self.long_audio_mode == "double_generation":
                audio_duration = get_media_duration(self.audio_path)
                video_duration = get_media_duration(self.video_path)
                
                if audio_duration and video_duration and audio_duration > video_duration + 1:
                    self.signals.log.emit(f"Audio ({audio_duration:.1f}s) > video ({video_duration:.1f}s), generating second video")
                    
                    remaining_duration = audio_duration - video_duration
                    second_video_duration = 6 if remaining_duration <= 6 else 10
                    
                    self.signals.progress_update.emit("mux", "Extracting last frame...")
                    
                    # Extract last frame
                    last_frame_path = self.raw_videos_dir / f"{self.video_path.stem}__lastframe.png"
                    success, error_msg = extract_last_frame(
                        self.video_path,
                        last_frame_path,
                        find_ffmpeg()
                    )
                    
                    if not success:
                        self.signals.stage_failed.emit("mux", f"Failed to extract last frame: {error_msg}")
                        return
                    
                    self.signals.progress_update.emit("mux", f"Generating second video ({second_video_duration}s)...")
                    
                    # Generate second video
                    try:
                        success, second_video_url, _, _ = self.client.generate_video(
                            last_frame_path,
                            self.prompt,
                            duration=second_video_duration
                        )
                        
                        if not success:
                            self.signals.stage_failed.emit("mux", "Second video generation failed")
                            return
                        
                        # Download second video
                        second_video_path = self.raw_videos_dir / f"{self.video_path.stem}__second.mp4"
                        self.client.download_file(second_video_url, second_video_path)
                        
                    except Exception as e:
                        self.signals.stage_failed.emit("mux", f"Second video generation failed: {str(e)}")
                        return
                    
                    # Concatenate videos
                    self.signals.progress_update.emit("mux", "Concatenating videos...")
                    
                    concatenated_path = self.raw_videos_dir / f"{self.video_path.stem}__concatenated.mp4"
                    success, error_msg = concatenate_videos(
                        [self.video_path, second_video_path],
                        concatenated_path,
                        find_ffmpeg()
                    )
                    
                    if not success:
                        self.signals.stage_failed.emit("mux", f"Failed to concatenate: {error_msg}")
                        return
                    
                    video_to_mux = concatenated_path
                    self.signals.log.emit("Videos concatenated successfully")
            
            # Mux audio
            self.signals.progress_update.emit("mux", "Muxing audio...")
            
            success, error_msg = mux_audio_to_video(
                video_to_mux,
                self.audio_path,
                self.output_path,
                loop_audio=self.loop_audio,
                trim_video=self.trim_video,
                loop_video_for_long_audio=self.loop_video_for_long_audio and self.long_audio_mode == "duplicate_reverse",
                ffmpeg_path=find_ffmpeg()
            )
            
            if not success:
                self.signals.stage_failed.emit("mux", error_msg)
                return
            
            self.signals.log.emit(f"Mux complete: {self.output_path.name}")
            self.signals.stage_completed.emit("mux", {
                'final_path': self.output_path
            })
            
        except Exception as e:
            self.signals.stage_failed.emit("mux", str(e))


class SingleController(QObject):
    """Controller for single video generation workflow."""
    
    # Signals
    stage_started = Signal(str)
    stage_completed = Signal(str, dict)
    stage_failed = Signal(str, str)
    log = Signal(str)
    progress_update = Signal(str, str)
    
    def __init__(self, client: ReplicateClient, output_dir: Path):
        super().__init__()
        self.client = client
        self.output_dir = output_dir
        self.threadpool = QThreadPool()
        self.session = SingleSessionState()
        
        # Create output subdirectories
        self.expanded_dir = output_dir / "expanded"
        self.raw_dir = output_dir / "raw"
        self.final_dir = output_dir / "final"
        self.logs_dir = output_dir / "logs"
        
        for dir_path in [self.expanded_dir, self.raw_dir, self.final_dir, self.logs_dir]:
            dir_path.mkdir(parents=True, exist_ok=True)
    
    def set_image(self, image_path: Path):
        """Set the source image."""
        self.session.image_path = image_path
    
    def set_audio(self, audio_path: Optional[Path]):
        """Set the audio file."""
        self.session.audio_path = audio_path
    
    def run_expand(self):
        """Run expand stage."""
        if not self.session.image_path:
            self.stage_failed.emit("expand", "No image selected")
            return
        
        worker = ExpandSingleWorker(
            self.session.image_path,
            self.expanded_dir,
            self.client
        )
        worker.signals.stage_started.connect(self.stage_started)
        worker.signals.stage_completed.connect(self._on_expand_completed)
        worker.signals.stage_failed.connect(self.stage_failed)
        worker.signals.log.connect(self.log)
        
        self.threadpool.start(worker)
    
    def run_video(self, prompt: str, duration: int = 10):
        """Run video generation stage."""
        if not self.session.expanded_image_path:
            self.stage_failed.emit("video", "No expanded image available. Run Expand first.")
            return
        
        worker = VideoSingleWorker(
            self.session.expanded_image_path,
            prompt,
            self.raw_dir,
            self.client,
            duration
        )
        worker.signals.stage_started.connect(self.stage_started)
        worker.signals.stage_completed.connect(self._on_video_completed)
        worker.signals.stage_failed.connect(self.stage_failed)
        worker.signals.log.connect(self.log)
        
        self.threadpool.start(worker)
    
    def run_mux(self, loop_audio: bool, trim_video: bool, loop_video_for_long_audio: bool,
                long_audio_mode: str, prompt: str):
        """Run mux stage."""
        if not self.session.raw_video_path:
            self.stage_failed.emit("mux", "No video available. Run Generate Video first.")
            return
        
        if not self.session.audio_path:
            self.stage_failed.emit("mux", "No audio selected")
            return
        
        final_path = self.final_dir / f"{self.session.image_path.stem}__final.mp4"
        
        worker = MuxSingleWorker(
            self.session.raw_video_path,
            self.session.audio_path,
            final_path,
            loop_audio,
            trim_video,
            loop_video_for_long_audio,
            long_audio_mode,
            prompt,
            self.client,
            self.raw_dir
        )
        worker.signals.stage_started.connect(self.stage_started)
        worker.signals.stage_completed.connect(self._on_mux_completed)
        worker.signals.stage_failed.connect(self.stage_failed)
        worker.signals.log.connect(self.log)
        worker.signals.progress_update.connect(self.progress_update)
        
        self.threadpool.start(worker)
    
    def run_all(self, prompt: str, loop_audio: bool, trim_video: bool,
                loop_video_for_long_audio: bool, long_audio_mode: str):
        """Run all stages sequentially."""
        # This will be implemented using signal chaining
        # Start with expand, and connect signals to trigger next stages
        pass
    
    def reset_session(self):
        """Reset the session state."""
        self.session = SingleSessionState()
        self.session.image_path = None
        self.session.audio_path = None
        self.log.emit("Session reset")
    
    @Slot(str, dict)
    def _on_expand_completed(self, stage: str, outputs: dict):
        """Handle expand completion."""
        self.session.expanded_image_path = outputs['expanded_path']
        self.session.expand_prediction_id = outputs.get('prediction_id')
        self.session.expand_time = outputs.get('expand_time')
        self.stage_completed.emit(stage, outputs)
    
    @Slot(str, dict)
    def _on_video_completed(self, stage: str, outputs: dict):
        """Handle video generation completion."""
        self.session.raw_video_path = outputs['video_path']
        self.session.video_prediction_id = outputs.get('prediction_id')
        self.session.video_time = outputs.get('video_time')
        self.stage_completed.emit(stage, outputs)
    
    @Slot(str, dict)
    def _on_mux_completed(self, stage: str, outputs: dict):
        """Handle mux completion."""
        self.session.final_video_path = outputs['final_path']
        self.stage_completed.emit(stage, outputs)



