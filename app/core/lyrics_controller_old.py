"""
Controller for Lyrics mode workflow.
Orchestrates Demucs → Whisper → Render pipeline.
"""
import json
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any, List
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from .replicate_client import ReplicateClient
from .lyrics_models import (
    WordToken, Phrase, LyricsProject,
    DEMUCS_MODEL_SLUG, WHISPER_MODEL_SLUG
)
from .lyrics_layout import compute_best_layout, auto_phrase_words
from .lyrics_ass import generate_ass_file
from .lyrics_render import render_lyrics_video
from .logger import DualLogger


class LyricsWorkerSignals(QObject):
    """Signals for lyrics workers."""
    stage_started = Signal(str)
    stage_progress = Signal(str, str, int)  # stage, message, percent
    stage_completed = Signal(str, dict)  # stage, outputs
    stage_failed = Signal(str, str)  # stage, error
    log = Signal(str)


class DemucsWorker(QRunnable):
    """Worker for Demucs vocal separation."""
    
    def __init__(self, audio_path: Path, project: LyricsProject, client: ReplicateClient, logger: DualLogger):
        super().__init__()
        self.audio_path = audio_path
        self.project = project
        self.client = client
        self.logger = logger
        self.signals = LyricsWorkerSignals()
    
    @Slot()
    def run(self):
        try:
            self.signals.stage_started.emit("demucs")
            self.signals.stage_progress.emit("demucs", "Separating vocals with Spleeter...", 0)
            self.logger.info(f"[Demucs] Starting vocal separation for {self.audio_path.name}")
            self.logger.info(f"[Demucs] Using model: {DEMUCS_MODEL_SLUG}")
            
            # Run Demucs (actually Spleeter now)
            success, stem_urls, pred_id, metadata = self.client.run_demucs_vocals(
                self.audio_path,
                model_slug=DEMUCS_MODEL_SLUG
            )
            
            if not success:
                error_msg = metadata.get('error', 'Unknown error')
                self.logger.error(f"[Demucs] Failed: {error_msg}")
                self.signals.stage_failed.emit("demucs", error_msg)
                return
            
            self.signals.stage_progress.emit("demucs", "Downloading vocals...", 50)
            
            # Download vocals stem - handle different output formats
            vocals_url = None
            if isinstance(stem_urls, dict):
                # Try different common key names
                vocals_url = stem_urls.get('vocals') or stem_urls.get('vocal') or stem_urls.get('voice')
            elif isinstance(stem_urls, list) and len(stem_urls) > 0:
                # Some models return a list, vocals is typically first
                vocals_url = stem_urls[0]
            elif isinstance(stem_urls, str):
                # Some models return a single URL
                vocals_url = stem_urls
            
            if not vocals_url:
                error_msg = f"No vocals stem in output. Got: {stem_urls}"
                self.logger.error(f"[Demucs] {error_msg}")
                self.signals.stage_failed.emit("demucs", error_msg)
                return
            
            vocals_path = self.project.get_stems_dir() / "vocals.wav"
            download_success, download_error = self.client.download_file(vocals_url, vocals_path)
            
            if not download_success:
                self.logger.error(f"[Demucs] Download failed: {download_error}")
                self.signals.stage_failed.emit("demucs", download_error)
                return
            
            self.project.vocals_wav = vocals_path
            self.logger.info(f"[Demucs] Complete: {vocals_path.name}")
            
            self.signals.stage_progress.emit("demucs", "Complete", 100)
            self.signals.stage_completed.emit("demucs", {"vocals_path": vocals_path})
            
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            self.logger.error(f"[Demucs] {error_msg}")
            self.signals.stage_failed.emit("demucs", error_msg)


class WhisperWorker(QRunnable):
    """Worker for Whisper transcription."""
    
    def __init__(
        self,
        vocals_path: Path,
        project: LyricsProject,
        client: ReplicateClient,
        logger: DualLogger,
        language: Optional[str] = None,
        pause_gap_threshold: float = 0.6,
        max_words_per_phrase: int = 7
    ):
        super().__init__()
        self.vocals_path = vocals_path
        self.project = project
        self.client = client
        self.logger = logger
        self.language = language
        self.pause_gap_threshold = pause_gap_threshold
        self.max_words_per_phrase = max_words_per_phrase
        self.signals = LyricsWorkerSignals()
    
    @Slot()
    def run(self):
        try:
            self.signals.stage_started.emit("transcribe")
            self.signals.stage_progress.emit("transcribe", "Transcribing with Whisper...", 0)
            self.logger.info(f"[Whisper] Starting transcription for {self.vocals_path.name}")
            
            # Run Whisper
            success, transcript_data, pred_id, metadata = self.client.run_whisper_timestamped(
                self.vocals_path,
                language=self.language,
                model_slug=WHISPER_MODEL_SLUG
            )
            
            if not success:
                error_msg = metadata.get('error', 'Unknown error')
                self.logger.error(f"[Whisper] Failed: {error_msg}")
                self.signals.stage_failed.emit("transcribe", error_msg)
                return
            
            self.signals.stage_progress.emit("transcribe", "Processing transcript...", 50)
            
            # Save raw whisper output
            raw_json_path = self.project.get_transcript_dir() / "raw_whisper.json"
            with open(raw_json_path, 'w') as f:
                json.dump(transcript_data, f, indent=2)
            self.project.raw_whisper_json = raw_json_path
            
            # Normalize to WordToken format
            words = self._normalize_transcript(transcript_data)
            
            if not words:
                error_msg = "No words found in transcript"
                self.logger.error(f"[Whisper] {error_msg}")
                self.signals.stage_failed.emit("transcribe", error_msg)
                return
            
            # Save words.json (canonical)
            self.project.save_words(words)
            self.logger.info(f"[Whisper] Extracted {len(words)} words")
            
            # Auto-generate phrases
            phrases = auto_phrase_words(
                words,
                pause_gap_threshold=self.pause_gap_threshold,
                max_words_per_phrase=self.max_words_per_phrase
            )
            
            # Save phrases.json (canonical)
            self.project.save_phrases(phrases)
            self.logger.info(f"[Whisper] Created {len(phrases)} phrases")
            
            self.signals.stage_progress.emit("transcribe", "Complete", 100)
            self.signals.stage_completed.emit("transcribe", {
                "words": words,
                "phrases": phrases,
                "words_json": self.project.words_json,
                "phrases_json": self.project.phrases_json
            })
            
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            self.logger.error(f"[Whisper] {error_msg}")
            self.signals.stage_failed.emit("transcribe", error_msg)
    
    def _normalize_transcript(self, transcript_data: Dict[str, Any]) -> List[WordToken]:
        """
        Normalize Whisper output to WordToken format.
        Handles various WhisperX output formats.
        """
        words = []
        word_id = 0
        
        # Debug: Log the keys in the transcript data
        self.logger.debug(f"[Whisper] Transcript data keys: {list(transcript_data.keys())}")
        if isinstance(transcript_data, dict):
            for key in transcript_data.keys():
                val = transcript_data[key]
                if isinstance(val, list):
                    self.logger.debug(f"[Whisper] {key} is a list with {len(val)} items")
                    if len(val) > 0:
                        self.logger.debug(f"[Whisper] First {key} item keys: {list(val[0].keys()) if isinstance(val[0], dict) else type(val[0])}")
                else:
                    self.logger.debug(f"[Whisper] {key} is {type(val)}")
        
        # WhisperX typically returns {"segments": [...], "word_segments": [...]}
        # Try different extraction strategies
        
        if 'word_segments' in transcript_data:
            # Direct word segments
            for segment in transcript_data['word_segments']:
                word = WordToken(
                    id=word_id,
                    text=segment.get('word', '').strip(),
                    start=max(0.0, float(segment.get('start', 0))),
                    end=max(0.0, float(segment.get('end', 0))),
                    confidence=segment.get('score')
                )
                if word.text:
                    words.append(word)
                    word_id += 1
        
        elif 'segments' in transcript_data:
            # Extract words from segments
            for segment in transcript_data['segments']:
                if 'words' in segment:
                    # Segment has word-level timing
                    for word_data in segment['words']:
                        word = WordToken(
                            id=word_id,
                            text=word_data.get('word', '').strip(),
                            start=max(0.0, float(word_data.get('start', 0))),
                            end=max(0.0, float(word_data.get('end', 0))),
                            confidence=word_data.get('score')
                        )
                        if word.text:
                            words.append(word)
                            word_id += 1
                else:
                    # Segment only has phrase-level timing, split text into words
                    # and distribute timing evenly
                    text = segment.get('text', '').strip()
                    start = max(0.0, float(segment.get('start', 0)))
                    end = max(0.0, float(segment.get('end', 0)))
                    
                    if text:
                        # Split text into words
                        segment_words = text.split()
                        num_words = len(segment_words)
                        
                        if num_words > 0:
                            duration = end - start
                            word_duration = duration / num_words
                            
                            for i, word_text in enumerate(segment_words):
                                word_start = start + (i * word_duration)
                                word_end = word_start + word_duration
                                
                                word = WordToken(
                                    id=word_id,
                                    text=word_text,
                                    start=word_start,
                                    end=word_end,
                                    confidence=None  # No confidence for evenly distributed words
                                )
                                words.append(word)
                                word_id += 1
        
        # Ensure monotonic timing and clean text
        for i, word in enumerate(words):
            word.text = word.text.strip()
            if i > 0 and word.start < words[i-1].end:
                word.start = words[i-1].end
            if word.end <= word.start:
                word.end = word.start + 0.1
        
        return words


class RenderWorker(QRunnable):
    """Worker for rendering lyrics video."""
    
    def __init__(
        self,
        project: LyricsProject,
        logger: DualLogger,
        width: int,
        height: int,
        fps: int,
        render_type: str,
        background_mode: str,
        background_video: Optional[Path],
        font_name: str,
        scale_x: int,
        blur: float,
        margin_l: int,
        margin_t: int,
        margin_r: int,
        margin_b: int,
        alignment: int
    ):
        super().__init__()
        self.project = project
        self.logger = logger
        self.width = width
        self.height = height
        self.fps = fps
        self.render_type = render_type
        self.background_mode = background_mode
        self.background_video = background_video
        self.font_name = font_name
        self.scale_x = scale_x
        self.blur = blur
        self.margin_l = margin_l
        self.margin_t = margin_t
        self.margin_r = margin_r
        self.margin_b = margin_b
        self.alignment = alignment
        self.signals = LyricsWorkerSignals()
    
    @Slot()
    def run(self):
        try:
            self.signals.stage_started.emit("render")
            self.signals.stage_progress.emit("render", "Computing layout...", 0)
            self.logger.info("[Render] Starting render process")
            
            # Load words and phrases
            words = self.project.load_words()
            phrases = self.project.load_phrases()
            
            if not words or not phrases:
                error_msg = "No words or phrases to render"
                self.logger.error(f"[Render] {error_msg}")
                self.signals.stage_failed.emit("render", error_msg)
                return
            
            # Compute layout
            layout = compute_best_layout(
                words, phrases,
                self.width, self.height,
                self.margin_l, self.margin_t, self.margin_r, self.margin_b,
                self.font_name, self.scale_x
            )
            
            # Save layout.json
            self.project.save_layout(layout)
            self.logger.info(f"[Render] Layout computed: {len(layout.phrases)} phrases")
            
            self.signals.stage_progress.emit("render", "Generating ASS subtitles...", 20)
            
            # Generate ASS file
            ass_path = self.project.get_subtitles_dir() / "lyrics.ass"
            
            # Determine colors based on background mode
            if self.background_mode == "transparent":
                primary_color = "&H000000"  # Black text
                back_color = "&H00000000"   # Transparent
            else:
                primary_color = "&H000000"  # Black text
                back_color = "&HFFFFFF"     # White background (though not used for bg)
            
            ass_success = generate_ass_file(
                ass_path,
                words, phrases, layout,
                font_name=self.font_name,
                scale_x=self.scale_x,
                blur=self.blur,
                primary_color=primary_color,
                back_color=back_color,
                alignment=self.alignment,
                target_w=self.width,
                target_h=self.height
            )
            
            if not ass_success:
                error_msg = "Failed to generate ASS file"
                self.logger.error(f"[Render] {error_msg}")
                self.signals.stage_failed.emit("render", error_msg)
                return
            
            self.project.ass_file = ass_path
            self.logger.info(f"[Render] ASS file generated: {ass_path.name}")
            
            self.signals.stage_progress.emit("render", "Rendering video...", 40)
            
            # Determine output path and render type
            renders_dir = self.project.get_renders_dir()
            
            if self.render_type == "burn" and self.background_video:
                output_name = f"burned_on_bg_{self.width}x{self.height}.mp4"
                output_path = renders_dir / output_name
                actual_render_type = "burn"
            elif self.background_mode == "transparent":
                output_name = f"alpha_{self.width}x{self.height}.mov"
                output_path = renders_dir / output_name
                actual_render_type = "transparent"
            else:
                output_name = f"white_{self.width}x{self.height}.mp4"
                output_path = renders_dir / output_name
                actual_render_type = "white"
            
            # Render video with audio
            audio_path = self.project.input_audio
            if not audio_path or not audio_path.exists():
                error_msg = "Input audio not found"
                self.logger.error(f"[Render] {error_msg}")
                self.signals.stage_failed.emit("render", error_msg)
                return
            
            render_success, render_error = render_lyrics_video(
                ass_path,
                audio_path,
                output_path,
                self.width,
                self.height,
                self.fps,
                actual_render_type,
                self.background_video
            )
            
            if not render_success:
                self.logger.error(f"[Render] Failed: {render_error}")
                self.signals.stage_failed.emit("render", render_error)
                return
            
            self.project.rendered_videos.append(output_path)
            self.logger.info(f"[Render] Video rendered: {output_path.name}")
            
            self.signals.stage_progress.emit("render", "Complete", 100)
            self.signals.stage_completed.emit("render", {
                "layout_json": self.project.layout_json,
                "ass_file": self.project.ass_file,
                "video_path": output_path
            })
            
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            self.logger.error(f"[Render] {error_msg}")
            self.signals.stage_failed.emit("render", error_msg)


class LyricsController(QObject):
    """Controller for Lyrics mode workflow."""
    
    # Signals
    stage_started = Signal(str)
    stage_progress = Signal(str, str, int)
    stage_completed = Signal(str, dict)
    stage_failed = Signal(str, str)
    log = Signal(str)
    all_stages_completed = Signal()
    
    def __init__(self, client: ReplicateClient, config_dir: Path):
        super().__init__()
        self.client = client
        self.config_dir = config_dir
        self.threadpool = QThreadPool()
        self.threadpool.setMaxThreadCount(1)  # One stage at a time
        
        self.current_project: Optional[LyricsProject] = None
        self.current_audio: Optional[Path] = None
        self.is_running = False
        self.run_all_mode = False
        self.cached_render_settings = None
        
        # Logger (UI only for now, log_file will be set when project is created)
        # Create a dummy log file path for now
        dummy_log = config_dir / "logs" / "temp.log"
        dummy_log.parent.mkdir(parents=True, exist_ok=True)
        self.logger = DualLogger(log_file=dummy_log, ui_callback=self.log.emit)
    
    def create_project(self, audio_path: Path, output_folder: Path) -> LyricsProject:
        """Create a new lyrics project."""
        audio_name = audio_path.stem
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        project_name = f"{audio_name}__{timestamp}"
        
        project_dir = output_folder / project_name
        project = LyricsProject(project_dir, audio_name)
        
        # Copy input audio to project
        input_audio_dest = project.get_input_dir() / audio_path.name
        import shutil
        shutil.copy2(audio_path, input_audio_dest)
        project.input_audio = input_audio_dest
        
        # Set up logger for this project
        log_file = project.get_logs_dir() / "run.log"
        self.logger = DualLogger(log_file=log_file, ui_callback=self.log.emit)
        
        return project
    
    def set_project(self, project: LyricsProject, audio_path: Path):
        """Set current project."""
        self.current_project = project
        self.current_audio = audio_path
    
    def run_all(self, settings):
        """Run all stages (Demucs → Whisper → Render)."""
        self.log.emit("[Controller] run_all called")
        
        if not self.current_project or not self.current_audio:
            self.log.emit("Error: No project or audio set")
            return
        
        self.log.emit(f"[Controller] Project: {self.current_project.project_dir.name}")
        self.log.emit(f"[Controller] Audio: {self.current_audio.name}")
        
        self.run_all_mode = True
        self.cached_render_settings = settings
        self.log.emit("[Controller] Starting Demucs stage...")
        self.run_demucs()
    
    def run_demucs(self):
        """Run Demucs vocal separation."""
        self.log.emit("[Controller] run_demucs called")
        
        if not self.current_project or not self.current_audio:
            self.log.emit("Error: No project or audio set")
            return
        
        if self.is_running:
            self.log.emit("Error: A task is already running")
            return
        
        self.log.emit("[Controller] Creating Demucs worker...")
        self.is_running = True
        
        worker = DemucsWorker(
            self.current_audio,
            self.current_project,
            self.client,
            self.logger
        )
        
        self.log.emit("[Controller] Connecting worker signals...")
        worker.signals.stage_started.connect(self.stage_started)
        worker.signals.stage_progress.connect(self.stage_progress)
        worker.signals.stage_completed.connect(self._on_demucs_completed)
        worker.signals.stage_failed.connect(self._on_stage_failed)
        worker.signals.log.connect(self.log)
        
        self.log.emit("[Controller] Starting Demucs worker on threadpool...")
        self.threadpool.start(worker)
        self.log.emit("[Controller] Demucs worker started")
    
    @Slot(str, dict)
    def _on_demucs_completed(self, stage: str, outputs: dict):
        self.is_running = False
        self.stage_completed.emit(stage, outputs)
        
        if self.run_all_mode:
            self.run_transcribe()
    
    def run_transcribe(self, language: Optional[str] = None, pause_gap: float = 0.6, max_words: int = 7):
        """Run Whisper transcription."""
        if not self.current_project or not self.current_project.vocals_wav:
            self.log.emit("Error: No vocals found. Run Demucs first.")
            return
        
        if self.is_running:
            self.log.emit("Error: A task is already running")
            return
        
        self.is_running = True
        
        worker = WhisperWorker(
            self.current_project.vocals_wav,
            self.current_project,
            self.client,
            self.logger,
            language=language,
            pause_gap_threshold=pause_gap,
            max_words_per_phrase=max_words
        )
        
        worker.signals.stage_started.connect(self.stage_started)
        worker.signals.stage_progress.connect(self.stage_progress)
        worker.signals.stage_completed.connect(self._on_transcribe_completed)
        worker.signals.stage_failed.connect(self._on_stage_failed)
        worker.signals.log.connect(self.log)
        
        self.threadpool.start(worker)
    
    @Slot(str, dict)
    def _on_transcribe_completed(self, stage: str, outputs: dict):
        self.is_running = False
        self.stage_completed.emit(stage, outputs)
        
        # Don't auto-render - let user edit first
        # But if run_all_mode, we do render
        if self.run_all_mode:
            self.run_render(self.cached_render_settings)
    
    def run_render(self, settings):
        """Run render stage."""
        if not self.current_project:
            self.log.emit("Error: No project set")
            return
        
        if not self.current_project.words_json or not self.current_project.phrases_json:
            self.log.emit("Error: No transcript found. Run transcription first.")
            return
        
        if self.is_running:
            self.log.emit("Error: A task is already running")
            return
        
        # Cache settings for run_all_mode
        self.cached_render_settings = settings
        
        self.is_running = True
        
        # Parse resolution
        width, height = map(int, settings['resolution'].split('x'))
        
        worker = RenderWorker(
            self.current_project,
            self.logger,
            width, height,
            settings['fps'],
            settings['render_type'],
            settings['background_mode'],
            settings.get('background_video'),
            settings['font_name'],
            settings['scale_x'],
            settings['blur'],
            settings['margin_l'],
            settings['margin_t'],
            settings['margin_r'],
            settings['margin_b'],
            settings['alignment']
        )
        
        worker.signals.stage_started.connect(self.stage_started)
        worker.signals.stage_progress.connect(self.stage_progress)
        worker.signals.stage_completed.connect(self._on_render_completed)
        worker.signals.stage_failed.connect(self._on_stage_failed)
        worker.signals.log.connect(self.log)
        
        self.threadpool.start(worker)
    
    @Slot(str, dict)
    def _on_render_completed(self, stage: str, outputs: dict):
        self.is_running = False
        self.run_all_mode = False
        self.stage_completed.emit(stage, outputs)
        self.all_stages_completed.emit()
    
    @Slot(str, str)
    def _on_stage_failed(self, stage: str, error: str):
        self.is_running = False
        self.run_all_mode = False
        self.stage_failed.emit(stage, error)
    
    def cancel(self):
        """Cancel current operation."""
        if self.is_running:
            self.run_all_mode = False
            self.threadpool.clear()
            self.log.emit("Cancellation requested")

