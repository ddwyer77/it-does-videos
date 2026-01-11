"""
Controller for Lyrics mode workflow - Quality Overhaul Version.
Orchestrates vocal separation (Demucs/Spleeter) → Whisper transcription → Render pipeline.
Supports word-level timestamps, punctuation-aware phrases, and project manifests.
"""
import json
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any, List
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from .replicate_client import ReplicateClient
from .lyrics_models import WordToken, Phrase, LyricsProject
from .lyrics_constants import (
    DEMUCS_MODEL_SLUG, SPLEETER_MODEL_SLUG,
    WHISPER_TIMESTAMPED_MODEL_SLUG, OPENAI_WHISPER_MODEL_SLUG
)
from .lyrics_transcript import (
    normalize_whisper_timestamped,
    fallback_even_distribution,
    save_words_json
)
from .lyrics_phrase import auto_phrase_words
from .lyrics_layout import compute_best_layout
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


class SeparatorWorker(QRunnable):
    """Worker for vocal separation (Demucs or Spleeter)."""
    
    def __init__(
        self,
        audio_path: Path,
        project: LyricsProject,
        client: ReplicateClient,
        logger: DualLogger,
        separator_model: str = "demucs"
    ):
        super().__init__()
        self.audio_path = audio_path
        self.project = project
        self.client = client
        self.logger = logger
        self.separator_model = separator_model
        self.signals = LyricsWorkerSignals()
    
    @Slot()
    def run(self):
        try:
            self.signals.stage_started.emit("vocals")
            
            # Choose model based on settings
            if self.separator_model == "spleeter":
                model_slug = SPLEETER_MODEL_SLUG
                model_name = "Spleeter"
            else:
                model_slug = DEMUCS_MODEL_SLUG
                model_name = "Demucs"
            
            self.signals.stage_progress.emit("vocals", f"Separating vocals with {model_name}...", 0)
            self.logger.info(f"[Vocals] Starting vocal separation for {self.audio_path.name}")
            self.logger.info(f"[Vocals] Using model: {model_slug}")
            
            # Run vocal separation
            success, stem_urls, pred_id, metadata = self.client.run_demucs_vocals(
                self.audio_path,
                model_slug=model_slug
            )
            
            if not success:
                error_msg = metadata.get('error', 'Unknown error')
                self.logger.error(f"[Vocals] Failed: {error_msg}")
                self.signals.stage_failed.emit("vocals", error_msg)
                return
            
            self.signals.stage_progress.emit("vocals", "Downloading vocals...", 50)
            
            # Find vocals URL
            vocals_url = None
            for key in ['vocals', 'vocal', 'voice']:
                if key in stem_urls:
                    vocals_url = stem_urls[key]
                    break
            
            if not vocals_url:
                error_msg = f"No vocals stem found. Available: {list(stem_urls.keys())}"
                self.logger.error(f"[Vocals] {error_msg}")
                self.signals.stage_failed.emit("vocals", error_msg)
                return
            
            # Download vocals
            vocals_output_path = self.project.get_stems_dir() / "vocals.wav"
            download_success, download_error = self.client.download_file(vocals_url, vocals_output_path)
            
            if not download_success:
                self.logger.error(f"[Vocals] Download failed: {download_error}")
                self.signals.stage_failed.emit("vocals", download_error)
                return
            
            self.project.vocals_wav = vocals_output_path
            self.logger.info(f"[Vocals] Complete: {vocals_output_path.name}")
            
            self.signals.stage_completed.emit("vocals", {
                'vocals_path': vocals_output_path,
                'prediction_id': pred_id,
                'model': model_slug
            })
            
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            self.logger.error(f"[Vocals] {error_msg}")
            self.signals.stage_failed.emit("vocals", error_msg)


class TranscribeWorker(QRunnable):
    """Worker for Whisper transcription with word-level timestamps."""
    
    def __init__(
        self,
        audio_path: Path,
        project: LyricsProject,
        client: ReplicateClient,
        logger: DualLogger,
        transcription_model: str = "whisper_timestamped",
        language: Optional[str] = None,
        pause_gap_threshold: float = 0.6,
        max_words_per_phrase: int = 7,
        punctuation_breaks: bool = True
    ):
        super().__init__()
        self.audio_path = audio_path
        self.project = project
        self.client = client
        self.logger = logger
        self.transcription_model = transcription_model
        self.language = language
        self.pause_gap_threshold = pause_gap_threshold
        self.max_words_per_phrase = max_words_per_phrase
        self.punctuation_breaks = punctuation_breaks
        self.signals = LyricsWorkerSignals()
    
    @Slot()
    def run(self):
        try:
            self.signals.stage_started.emit("transcribe")
            
            # Choose model based on settings
            if self.transcription_model == "openai_whisper":
                model_slug = OPENAI_WHISPER_MODEL_SLUG
                model_name = "OpenAI Whisper (segments)"
            else:
                model_slug = WHISPER_TIMESTAMPED_MODEL_SLUG
                model_name = "Whisper (word-level)"
            
            self.signals.stage_progress.emit("transcribe", f"Transcribing with {model_name}...", 0)
            self.logger.info(f"[Transcribe] Starting transcription for {self.audio_path.name}")
            self.logger.info(f"[Transcribe] Using model: {model_slug}")
            
            # Run Whisper
            success, transcript_data, pred_id, metadata = self.client.run_whisper_timestamped(
                self.audio_path,
                language=self.language if self.language != "auto" else None,
                model_slug=model_slug
            )
            
            if not success:
                error_msg = metadata.get('error', 'Unknown error')
                self.logger.error(f"[Transcribe] Failed: {error_msg}")
                self.signals.stage_failed.emit("transcribe", error_msg)
                return
            
            self.signals.stage_progress.emit("transcribe", "Processing transcript...", 50)
            
            # Save raw output
            raw_json_path = self.project.get_transcript_dir() / f"raw_{self.transcription_model}.json"
            with open(raw_json_path, 'w', encoding='utf-8') as f:
                json.dump(transcript_data, f, indent=2, ensure_ascii=False)
            self.project.raw_whisper_json = raw_json_path
            self.logger.info(f"[Transcribe] Raw output saved: {raw_json_path.name}")
            
            # Normalize to WordToken format
            if self.transcription_model == "openai_whisper":
                words = fallback_even_distribution(transcript_data)
                source = "openai_whisper_distributed"
            else:
                words = normalize_whisper_timestamped(transcript_data)
                source = "whisper_timestamped"
            
            if not words:
                error_msg = "No words found in transcript"
                self.logger.error(f"[Transcribe] {error_msg}")
                self.signals.stage_failed.emit("transcribe", error_msg)
                return
            
            self.logger.info(f"[Transcribe] Extracted {len(words)} words")
            
            # Save words.json with metadata
            detected_language = transcript_data.get('detected_language', 'unknown')
            save_words_json(
                self.project.get_transcript_dir() / "words.json",
                words,
                metadata={
                    'source': source,
                    'language': detected_language,
                    'model': model_slug
                }
            )
            self.project.words_json = self.project.get_transcript_dir() / "words.json"
            
            # Auto-generate phrases with punctuation awareness
            phrases = auto_phrase_words(
                words,
                pause_gap_threshold=self.pause_gap_threshold,
                max_words_per_phrase=self.max_words_per_phrase,
                punctuation_breaks=self.punctuation_breaks
            )
            
            self.logger.info(f"[Transcribe] Created {len(phrases)} phrases")
            
            # Save phrases.json
            phrases_data = {
                "phrases": [p.to_dict() for p in phrases],
                "pause_gap_threshold": self.pause_gap_threshold,
                "max_words_per_phrase": self.max_words_per_phrase,
                "punctuation_breaks": self.punctuation_breaks
            }
            phrases_json_path = self.project.get_transcript_dir() / "phrases.json"
            with open(phrases_json_path, 'w', encoding='utf-8') as f:
                json.dump(phrases_data, f, indent=2, ensure_ascii=False)
            self.project.phrases_json = phrases_json_path
            
            self.signals.stage_progress.emit("transcribe", "Complete", 100)
            self.signals.stage_completed.emit("transcribe", {
                "words": words,
                "phrases": phrases,
                "prediction_id": pred_id,
                "model": model_slug,
                "language": detected_language
            })
            
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            self.logger.error(f"[Transcribe] {error_msg}")
            import traceback
            self.logger.error(traceback.format_exc())
            self.signals.stage_failed.emit("transcribe", error_msg)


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
        audio_source_path: Path,  # Which audio to use in output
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
        self.audio_source_path = audio_source_path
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
            
            # Compute layout (with word ID groupings)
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
            
            # Generate ASS file (using word IDs)
            ass_path = self.project.get_subtitles_dir() / "lyrics.ass"
            
            # Determine colors based on background mode
            if self.background_mode == "transparent":
                primary_color = "&H000000"  # Black text
                back_color = "&H00000000"   # Transparent
            else:
                primary_color = "&H000000"  # Black text
                back_color = "&HFFFFFF"     # White background
            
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
            resolution_str = f"{self.width}x{self.height}"
            
            if self.render_type == "burn" and self.background_video:
                output_name = f"burned_on_bg_{resolution_str}.mp4"
                render_mode = "burn"
            elif self.background_mode == "transparent":
                output_name = f"alpha_{resolution_str}.mov"
                render_mode = "transparent"
            else:
                output_name = f"white_{resolution_str}.mp4"
                render_mode = "white"
            
            output_path = renders_dir / output_name
            
            # Render video (with alpha fallback for transparent)
            success, error = render_lyrics_video(
                ass_file=ass_path,
                audio_file=self.audio_source_path,
                output_path=output_path,
                width=self.width,
                height=self.height,
                fps=self.fps,
                render_type=render_mode,
                background_video=self.background_video
            )
            
            if not success:
                self.logger.error(f"[Render] Failed: {error}")
                self.signals.stage_failed.emit("render", error or "Unknown error")
                return
            
            self.project.rendered_videos.append(output_path)
            self.logger.info(f"[Render] Complete: {output_path.name}")
            
            self.signals.stage_progress.emit("render", "Complete", 100)
            self.signals.stage_completed.emit("render", {
                "output_path": output_path,
                "render_type": render_mode,
                "resolution": resolution_str
            })
            
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            self.logger.error(f"[Render] {error_msg}")
            import traceback
            self.logger.error(traceback.format_exc())
            self.signals.stage_failed.emit("render", error_msg)


class LyricsController(QObject):
    """Controller for Lyrics mode workflow with quality enhancements."""
    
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
        self.cached_settings = None
        
        # Prediction IDs for manifest
        self.prediction_ids = {}
        
        # Logger (will be updated when project is created)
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
        
        self.logger.info(f"Project created: {project_name}")
        
        return project
    
    def load_existing_project(self, project_dir: Path) -> Optional[LyricsProject]:
        """Load an existing project from manifest."""
        project = LyricsProject.from_manifest(project_dir)
        if not project:
            return None
        
        # Set up logger
        log_file = project.get_logs_dir() / "run.log"
        self.logger = DualLogger(log_file=log_file, ui_callback=self.log.emit)
        self.logger.info(f"Project loaded: {project_dir.name}")
        
        return project
    
    def set_project(self, project: LyricsProject, audio_path: Path):
        """Set current project and audio."""
        self.current_project = project
        self.current_audio = audio_path
        self.prediction_ids = {}
    
    def run_all(self, settings):
        """Run complete pipeline: vocals → transcribe → render."""
        self.log.emit("[Controller] run_all called")
        
        if not self.current_project or not self.current_audio:
            self.log.emit("Error: No project or audio set")
            return
        
        self.run_all_mode = True
        self.cached_settings = settings
        
        self.log.emit(f"[Controller] Project: {self.current_project.project_dir.name}")
        self.log.emit(f"[Controller] Audio: {self.current_audio.name}")
        self.log.emit("[Controller] Starting vocal separation stage...")
        
        # Save initial manifest
        self._update_manifest()
        
        # Start with vocals
        self.run_vocals(settings.get('separator_model', 'demucs'))
    
    def run_vocals(self, separator_model: str = "demucs"):
        """Run vocal separation."""
        self.log.emit("[Controller] run_vocals called")
        
        if not self.current_project or not self.current_audio:
            self.log.emit("Error: No project or audio set")
            return
        
        if self.is_running:
            self.log.emit("Error: A task is already running")
            return
        
        self.is_running = True
        
        worker = SeparatorWorker(
            self.current_audio,
            self.current_project,
            self.client,
            self.logger,
            separator_model=separator_model
        )
        
        worker.signals.stage_started.connect(self.stage_started)
        worker.signals.stage_progress.connect(self.stage_progress)
        worker.signals.stage_completed.connect(self._on_vocals_completed)
        worker.signals.stage_failed.connect(self._on_stage_failed)
        worker.signals.log.connect(self.log)
        
        self.threadpool.start(worker)
    
    @Slot(str, dict)
    def _on_vocals_completed(self, stage: str, outputs: dict):
        self.is_running = False
        self.stage_completed.emit(stage, outputs)
        
        # Save prediction ID
        if 'prediction_id' in outputs:
            self.prediction_ids['vocals'] = outputs['prediction_id']
        
        self._update_manifest()
        
        if self.run_all_mode:
            settings = self.cached_settings or {}
            self.run_transcribe(
                transcription_model=settings.get('transcription_model', 'whisper_timestamped'),
                language=settings.get('language', 'auto'),
                pause_gap=settings.get('pause_gap_threshold', 0.6),
                max_words=settings.get('max_words_per_phrase', 7),
                punctuation_breaks=settings.get('punctuation_phrase_breaks', True)
            )
    
    def run_transcribe(
        self,
        transcription_model: str = "whisper_timestamped",
        language: Optional[str] = None,
        pause_gap: float = 0.6,
        max_words: int = 7,
        punctuation_breaks: bool = True
    ):
        """Run transcription."""
        self.log.emit("[Controller] run_transcribe called")
        
        if not self.current_project:
            self.log.emit("Error: No project set")
            return
        
        if not self.current_project.vocals_wav or not self.current_project.vocals_wav.exists():
            self.log.emit("Error: No vocals file found")
            return
        
        if self.is_running:
            self.log.emit("Error: A task is already running")
            return
        
        self.is_running = True
        
        worker = TranscribeWorker(
            self.current_project.vocals_wav,
            self.current_project,
            self.client,
            self.logger,
            transcription_model=transcription_model,
            language=language,
            pause_gap_threshold=pause_gap,
            max_words_per_phrase=max_words,
            punctuation_breaks=punctuation_breaks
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
        
        # Save prediction ID
        if 'prediction_id' in outputs:
            self.prediction_ids['transcribe'] = outputs['prediction_id']
        
        self._update_manifest()
        
        if self.run_all_mode:
            self.run_render()
    
    def run_render(self):
        """Run render stage."""
        self.log.emit("[Controller] run_render called")
        
        if not self.current_project:
            self.log.emit("Error: No project set")
            return
        
        if not self.cached_settings:
            self.log.emit("Error: No settings cached")
            return
        
        if self.is_running:
            self.log.emit("Error: A task is already running")
            return
        
        self.is_running = True
        
        settings = self.cached_settings
        
        # Determine audio source
        if settings.get('audio_source') == 'vocals_audio' and self.current_project.vocals_wav:
            audio_source_path = self.current_project.vocals_wav
        else:
            audio_source_path = self.current_project.input_audio or self.current_audio
        
        # Determine background video
        background_video = settings.get('background_video')
        if background_video and not Path(background_video).exists():
            background_video = None
        
        worker = RenderWorker(
            self.current_project,
            self.logger,
            width=settings.get('width', 1080),
            height=settings.get('height', 1920),
            fps=settings.get('fps', 30),
            render_type=settings.get('render_type', 'standalone'),
            background_mode=settings.get('background_mode', 'white'),
            background_video=Path(background_video) if background_video else None,
            audio_source_path=audio_source_path,
            font_name=settings.get('font_name', 'Arial Narrow'),
            scale_x=settings.get('scale_x', 90),
            blur=settings.get('blur', 0.9),
            margin_l=settings.get('margin_l', 120),
            margin_t=settings.get('margin_t', 180),
            margin_r=settings.get('margin_r', 120),
            margin_b=settings.get('margin_b', 180),
            alignment=settings.get('ass_alignment', 7)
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
        self.stage_completed.emit(stage, outputs)
        
        self._update_manifest()
        
        if self.run_all_mode:
            self.run_all_mode = False
            self.all_stages_completed.emit()
            self.log.emit("✓ All stages completed!")
    
    @Slot(str, str)
    def _on_stage_failed(self, stage: str, error: str):
        self.is_running = False
        self.run_all_mode = False
        self.stage_failed.emit(stage, error)
        self.log.emit(f"ERROR: {stage} failed - {error}")
    
    def _update_manifest(self):
        """Update project manifest with current state."""
        if not self.current_project:
            return
        
        try:
            manifest_data = {
                "created_at": datetime.now().isoformat(),
                "settings": self.cached_settings or {},
                "model_slugs": {
                    "vocals": self.cached_settings.get('separator_model', 'demucs') if self.cached_settings else 'demucs',
                    "transcribe": self.cached_settings.get('transcription_model', 'whisper_timestamped') if self.cached_settings else 'whisper_timestamped',
                },
                "prediction_ids": self.prediction_ids
            }
            
            self.current_project.save_manifest(manifest_data)
        except Exception as e:
            self.logger.error(f"Failed to update manifest: {e}")
    
    def cancel(self):
        """Cancel current operation."""
        self.is_running = False
        self.run_all_mode = False
        # Note: Cannot stop running workers, but can prevent chain continuation
        self.log.emit("Cancellation requested (current operation will finish)")


