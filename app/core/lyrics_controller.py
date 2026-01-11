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
            
            # Log token info for debugging (safe - no secret leakage)
            token = getattr(self.client, 'api_token', '')
            token_present = bool(token)
            token_len = len(token) if token else 0
            token_prefix = token[:3] if len(token) >= 3 else ""
            token_suffix = token[-4:] if len(token) >= 4 else ""
            
            self.logger.info(f"[Vocals] Token check: present={token_present} len={token_len} prefix={token_prefix} suffix=...{token_suffix}")
            
            if not token:
                error_msg = "No Replicate API token set. Please paste your r8_ token in the header."
                self.logger.error(f"[Vocals] {error_msg}")
                self.signals.stage_failed.emit("vocals", error_msg)
                return
            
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


class DraftTranscribeWorker(QRunnable):
    """
    Worker for draft transcription (Step 1).
    Uses Whisper to get transcript TEXT only (no word timestamps or phrases).
    """
    
    def __init__(
        self,
        audio_path: Path,
        project: LyricsProject,
        client: ReplicateClient,
        logger: DualLogger,
        language: Optional[str] = None
    ):
        super().__init__()
        self.audio_path = audio_path
        self.project = project
        self.client = client
        self.logger = logger
        self.language = language
        self.signals = LyricsWorkerSignals()
    
    @Slot()
    def run(self):
        try:
            self.signals.stage_started.emit("transcribe")
            
            # Log token info for debugging (safe - no secret leakage)
            token = getattr(self.client, 'api_token', '')
            token_present = bool(token)
            token_len = len(token) if token else 0
            token_prefix = token[:3] if len(token) >= 3 else ""
            token_suffix = token[-4:] if len(token) >= 4 else ""
            
            self.logger.info(f"[Draft] Token check: present={token_present} len={token_len} prefix={token_prefix} suffix=...{token_suffix}")
            
            if not token:
                error_msg = "No Replicate API token set. Please paste your r8_ token in the header."
                self.logger.error(f"[Draft] {error_msg}")
                self.signals.stage_failed.emit("transcribe", error_msg)
                return
            
            self.signals.stage_progress.emit("transcribe", "Using Whisper (large-v3) for transcript text...", 0)
            self.logger.info(f"[Draft] Using Whisper (large-v3) for transcript text")
            
            # Use transcribe_draft method (Whisper large-v3 quality)
            success, transcript_text, full_response, pred_id, metadata = self.client.transcribe_draft(
                self.audio_path,
                language=self.language if self.language != "auto" else None
            )
            
            if not success:
                error_msg = metadata.get('error', 'Unknown error')
                self.logger.error(f"[Draft] Whisper failed: {error_msg}")
                self.signals.stage_failed.emit("transcribe", error_msg)
                return
            
            # Clean transcript text
            transcript_text = (transcript_text or "").strip()
            if not transcript_text:
                error_msg = "No transcript text extracted from Whisper"
                self.logger.error(f"[Draft] {error_msg}")
                self.signals.stage_failed.emit("transcribe", error_msg)
                return
            
            self.logger.info(f"[Draft] Transcript chars: {len(transcript_text)}")
            
            # Save raw Whisper JSON
            raw_json_path = self.project.get_transcript_dir() / "raw_draft_whisper.json"
            with open(raw_json_path, 'w', encoding='utf-8') as f:
                json.dump(full_response, f, indent=2, ensure_ascii=False)
            self.logger.info(f"[Draft] Raw Whisper saved: {raw_json_path.name}")
            
            # Save extracted transcript text
            transcript_txt_path = self.project.get_transcript_dir() / "draft_transcript.txt"
            with open(transcript_txt_path, 'w', encoding='utf-8') as f:
                f.write(transcript_text)
            self.logger.info(f"[Draft] Transcript text saved: {transcript_txt_path.name}")
            
            # Emit completion with transcript text (no words/phrases)
            self.signals.stage_completed.emit("transcribe", {
                'transcript_text': transcript_text,
                'prediction_id': pred_id,
                'raw_json_path': raw_json_path,
                'transcript_txt_path': transcript_txt_path
            })
            
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            self.logger.error(f"[Draft] {error_msg}")
            import traceback
            self.logger.error(traceback.format_exc())
            self.signals.stage_failed.emit("transcribe", error_msg)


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


class ForceAlignWorker(QRunnable):
    """Worker for forced alignment using guidance lyrics."""
    
    def __init__(
        self,
        audio_path: Path,
        project: LyricsProject,
        client: ReplicateClient,
        logger: DualLogger,
        guidance_text: str,
        show_probabilities: bool = False,
        pause_gap_threshold: float = 0.6,
        max_words_per_phrase: int = 7,
        punctuation_breaks: bool = True,
        original_audio_path: Optional[Path] = None
    ):
        super().__init__()
        self.audio_path = audio_path
        self.project = project
        self.client = client
        self.logger = logger
        self.guidance_text = guidance_text
        self.show_probabilities = show_probabilities
        self.pause_gap_threshold = pause_gap_threshold
        self.max_words_per_phrase = max_words_per_phrase
        self.punctuation_breaks = punctuation_breaks
        self.original_audio_path = original_audio_path  # For retry fallback
        self.signals = LyricsWorkerSignals()
    
    @Slot()
    def run(self):
        try:
            from .lyrics_guidance import (
                normalize_guidance_text,
                extract_aligned_word_items,
                parse_aligned_words,
                build_phrases_from_guidance_lines
            )
            
            self.signals.stage_started.emit("force_align")
            
            # Log token info for debugging (safe - no secret leakage)
            token = getattr(self.client, 'api_token', '')
            token_present = bool(token)
            token_len = len(token) if token else 0
            token_prefix = token[:3] if len(token) >= 3 else ""
            token_suffix = token[-4:] if len(token) >= 4 else ""
            
            self.logger.info(f"[ForceAlign] Token check: present={token_present} len={token_len} prefix={token_prefix} suffix=...{token_suffix}")
            
            if not token:
                error_msg = "No Replicate API token set. Please paste your r8_ token in the header."
                self.logger.error(f"[ForceAlign] {error_msg}")
                self.signals.stage_failed.emit("force_align", error_msg)
                return
            
            self.signals.stage_progress.emit("force_align", "Running forced alignment...", 0)
            self.logger.info(f"[ForceAlign] Starting forced alignment for {self.audio_path.name}")
            self.logger.info(f"[ForceAlign] Guidance text length: {len(self.guidance_text)} chars")
            
            # Normalize guidance text into lines
            guidance_lines = normalize_guidance_text(self.guidance_text)
            if not guidance_lines:
                error_msg = "Guidance text is empty after normalization"
                self.logger.error(f"[ForceAlign] {error_msg}")
                self.signals.stage_failed.emit("force_align", error_msg)
                return
            
            self.logger.info(f"[ForceAlign] Guidance has {len(guidance_lines)} phrase lines")
            
            # Save normalized guidance text
            guidance_file = self.project.get_transcript_dir() / "guidance_lyrics.txt"
            with open(guidance_file, 'w', encoding='utf-8') as f:
                f.write('\n'.join(guidance_lines))
            
            # Prepare full transcript text for alignment (no line breaks for the model)
            full_transcript = ' '.join(guidance_lines)
            
            self.signals.stage_progress.emit("force_align", "Calling Replicate model...", 20)
            
            # Run forced alignment via Replicate
            success, alignment_data, pred_id, metadata = self.client.run_force_align_wordstamps(
                self.audio_path,
                full_transcript,
                show_probabilities=self.show_probabilities
            )
            
            if not success:
                error_msg = metadata.get('error', 'Unknown error')
                self.logger.error(f"[ForceAlign] Failed: {error_msg}")
                self.signals.stage_failed.emit("force_align", error_msg)
                return
            
            self.signals.stage_progress.emit("force_align", "Parsing alignment results...", 60)
            
            # Save raw alignment output
            alignment_raw_file = self.project.get_transcript_dir() / "alignment_raw.json"
            with open(alignment_raw_file, 'w', encoding='utf-8') as f:
                json.dump(alignment_data, f, indent=2, ensure_ascii=False)
            self.logger.info(f"[ForceAlign] Saved raw alignment to {alignment_raw_file.name}")
            
            # DIAGNOSTICS: Log raw output structure
            self.logger.info(f"[ForceAlign] Raw output type: {type(alignment_data).__name__}")
            if isinstance(alignment_data, dict):
                self.logger.info(f"[ForceAlign] Raw output keys: {list(alignment_data.keys())}")
            
            # Extract word items using robust extractor
            word_items = extract_aligned_word_items(alignment_data)
            self.logger.info(f"[ForceAlign] Extracted {len(word_items)} word items from raw output")
            
            # Log sample of first few items
            if word_items:
                sample = word_items[:3]
                for i, item in enumerate(sample):
                    # Truncate long values for logging
                    item_str = str(item)
                    if len(item_str) > 200:
                        item_str = item_str[:200] + "..."
                    self.logger.info(f"[ForceAlign] Sample item {i}: {item_str}")
            
            # Parse aligned words
            aligned_words = parse_aligned_words(word_items, use_probabilities=self.show_probabilities)
            
            # Normalize and merge contractions
            if aligned_words:
                from .lyrics_text_normalize import normalize_and_merge_contractions
                aligned_words = normalize_and_merge_contractions(aligned_words)
            
            # If no words extracted, try retry with original audio (full mix)
            if not aligned_words and self.original_audio_path and self.original_audio_path.exists():
                self.logger.warning(f"[ForceAlign] 0 aligned words from vocals; retrying with original audio (full mix)")
                self.signals.stage_progress.emit("force_align", "Retrying with original audio...", 40)
                
                # Retry alignment with original audio
                success_retry, alignment_data_retry, pred_id_retry, metadata_retry = self.client.run_force_align_wordstamps(
                    self.original_audio_path,
                    full_transcript,
                    show_probabilities=self.show_probabilities
                )
                
                if success_retry:
                    # Save retry raw output
                    alignment_retry_file = self.project.get_transcript_dir() / "alignment_raw_retry_fullmix.json"
                    with open(alignment_retry_file, 'w', encoding='utf-8') as f:
                        json.dump(alignment_data_retry, f, indent=2, ensure_ascii=False)
                    self.logger.info(f"[ForceAlign] Saved retry raw alignment to {alignment_retry_file.name}")
                    
                    # Log retry diagnostics
                    self.logger.info(f"[ForceAlign] Retry output type: {type(alignment_data_retry).__name__}")
                    if isinstance(alignment_data_retry, dict):
                        self.logger.info(f"[ForceAlign] Retry output keys: {list(alignment_data_retry.keys())}")
                    
                    # Extract and parse retry results
                    word_items_retry = extract_aligned_word_items(alignment_data_retry)
                    self.logger.info(f"[ForceAlign] Retry extracted {len(word_items_retry)} word items")
                    aligned_words = parse_aligned_words(word_items_retry, use_probabilities=self.show_probabilities)
                    
                    # Normalize and merge contractions (retry)
                    if aligned_words:
                        from .lyrics_text_normalize import normalize_and_merge_contractions
                        aligned_words = normalize_and_merge_contractions(aligned_words)
                    
                    # Use retry prediction ID if successful
                    if aligned_words:
                        pred_id = pred_id_retry
                else:
                    self.logger.warning(f"[ForceAlign] Retry failed: {metadata_retry.get('error', 'Unknown error')}")
            
            # Final check: if still no words, fail
            if not aligned_words:
                error_msg = "No aligned words found in output (tried vocals and original audio)"
                self.logger.error(f"[ForceAlign] {error_msg}")
                self.signals.stage_failed.emit("force_align", error_msg)
                return
            
            self.logger.info(f"[ForceAlign] Parsed {len(aligned_words)} aligned words")
            
            self.signals.stage_progress.emit("force_align", "Building word tokens and phrases...", 80)
            
            # Build WordTokens and Phrases from guidance + alignment
            words, phrases = build_phrases_from_guidance_lines(guidance_lines, aligned_words)
            
            if not words:
                error_msg = "No words generated from alignment"
                self.logger.error(f"[ForceAlign] {error_msg}")
                self.signals.stage_failed.emit("force_align", error_msg)
                return
            
            self.logger.info(f"[ForceAlign] Generated {len(words)} word tokens, {len(phrases)} phrases")
            
            # Save canonical words.json
            save_words_json(
                self.project.get_transcript_dir() / "words.json",
                words,
                metadata={
                    'source': 'forced_alignment',
                    'language': 'guidance',
                    'model': 'cureau/force-align-wordstamps',
                    'guidance_lines': len(guidance_lines)
                }
            )
            self.project.words_json = self.project.get_transcript_dir() / "words.json"
            
            # Save canonical phrases.json
            phrases_data = {
                "phrases": [p.to_dict() for p in phrases],
                "source": "guidance_lines",
                "guidance_lines": len(guidance_lines)
            }
            phrases_json_path = self.project.get_transcript_dir() / "phrases.json"
            with open(phrases_json_path, 'w', encoding='utf-8') as f:
                json.dump(phrases_data, f, indent=2, ensure_ascii=False)
            self.project.phrases_json = phrases_json_path
            
            self.signals.stage_progress.emit("force_align", "Complete", 100)
            self.signals.stage_completed.emit("force_align", {
                "words": words,
                "phrases": phrases,
                "prediction_id": pred_id,
                "model": "cureau/force-align-wordstamps",
                "guidance_lines": len(guidance_lines)
            })
            
        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            self.logger.error(f"[ForceAlign] {error_msg}")
            import traceback
            self.logger.error(traceback.format_exc())
            self.signals.stage_failed.emit("force_align", error_msg)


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
            self.logger.info(f"[Render] Loading words/phrases from: {self.project.get_transcript_dir()}")
            words = self.project.load_words()
            phrases = self.project.load_phrases()
            self.logger.info(f"[Render] Loaded {len(words)} words, {len(phrases)} phrases")
            self.logger.info(f"[Render] First 3 words: {[w.text for w in words[:3]] if len(words) >= 3 else [w.text for w in words]}")
            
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
            
            subtitles_dir = self.project.get_subtitles_dir()
            self.logger.info(f"[Render] Generating ASS with {len(words)} words")
            self.logger.info(f"[Render] Sample words going into ASS: {[w.text for w in words[:5]]}")
            
            # For dual render, generate both ASS files; otherwise generate one
            if self.render_type == "dual":
                # Generate white background ASS
                ass_white_path = subtitles_dir / "lyrics_white.ass"
                primary_color_white = "&H000000"    # Black text (revealed)
                secondary_color_white = "&H00FFFFFF"  # White text (unrevealed)
                back_color_white = "&HFFFFFF"       # White background
                
                ass_white_success = generate_ass_file(
                    ass_white_path,
                    words, phrases, layout,
                    font_name=self.font_name,
                    scale_x=self.scale_x,
                    blur=self.blur,
                    primary_color=primary_color_white,
                    secondary_color=secondary_color_white,
                    back_color=back_color_white,
                    alignment=self.alignment,
                    target_w=self.width,
                    target_h=self.height
                )
                
                if not ass_white_success:
                    error_msg = "Failed to generate white ASS file"
                    self.logger.error(f"[Render] {error_msg}")
                    self.signals.stage_failed.emit("render", error_msg)
                    return
                
                self.logger.info(f"[Render] White ASS file generated: {ass_white_path.name}")
                
                # Generate transparent background ASS
                ass_alpha_path = subtitles_dir / "lyrics_alpha.ass"
                primary_color_alpha = "&H000000"    # Black text (revealed)
                secondary_color_alpha = "&HFF000000"  # Fully transparent (unrevealed)
                back_color_alpha = "&H00000000"     # Transparent background
                
                ass_alpha_success = generate_ass_file(
                    ass_alpha_path,
                    words, phrases, layout,
                    font_name=self.font_name,
                    scale_x=self.scale_x,
                    blur=self.blur,
                    primary_color=primary_color_alpha,
                    secondary_color=secondary_color_alpha,
                    back_color=back_color_alpha,
                    alignment=self.alignment,
                    target_w=self.width,
                    target_h=self.height
                )
                
                if not ass_alpha_success:
                    error_msg = "Failed to generate alpha ASS file"
                    self.logger.error(f"[Render] {error_msg}")
                    self.signals.stage_failed.emit("render", error_msg)
                    return
                
                self.logger.info(f"[Render] Alpha ASS file generated: {ass_alpha_path.name}")
                
                # Store both paths for rendering
                ass_path = ass_white_path  # Primary for white render
                self.project.ass_file = ass_white_path
                
            else:
                # Single ASS generation (legacy mode)
                ass_path = subtitles_dir / "lyrics.ass"
                
                # Determine colors based on background mode
                if self.background_mode == "transparent":
                    primary_color = "&H000000"    # Black text (revealed)
                    secondary_color = "&HFF000000"  # Fully transparent (unrevealed)
                    back_color = "&H00000000"     # Transparent background
                else:
                    primary_color = "&H000000"    # Black text (revealed)
                    secondary_color = "&H00FFFFFF"  # White text (unrevealed)
                    back_color = "&HFFFFFF"       # White background
                
                ass_success = generate_ass_file(
                    ass_path,
                    words, phrases, layout,
                    font_name=self.font_name,
                    scale_x=self.scale_x,
                    blur=self.blur,
                    primary_color=primary_color,
                    secondary_color=secondary_color,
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
            
            if self.render_type == "dual":
                # Dual render mode: always render BOTH white MP4 + alpha MOV
                self.logger.info("[Render] Dual render mode: generating both white MP4 and alpha MOV")
                
                success, error = render_lyrics_video(
                    ass_file=ass_path,
                    audio_file=self.audio_source_path,
                    output_path=renders_dir,  # Pass directory for dual mode
                    width=self.width,
                    height=self.height,
                    fps=self.fps,
                    render_type="dual",
                    background_video=None
                )
                
                if not success:
                    self.logger.error(f"[Render] Dual render failed: {error}")
                    self.signals.stage_failed.emit("render", error or "Unknown error")
                    return
                
                # Register both outputs
                white_path = renders_dir / f"white_{resolution_str}.mp4"
                alpha_path = renders_dir / f"alpha_{resolution_str}.mov"
                
                if white_path.exists():
                    self.project.rendered_videos.append(white_path)
                    self.logger.info(f"[Render] White MP4: {white_path.name}")
                
                if alpha_path.exists():
                    self.project.rendered_videos.append(alpha_path)
                    self.logger.info(f"[Render] Alpha MOV: {alpha_path.name}")
                
                self.signals.stage_progress.emit("render", "Complete", 100)
                self.signals.stage_completed.emit("render", {
                    "output_path": white_path if white_path.exists() else alpha_path,
                    "white_path": str(white_path) if white_path.exists() else None,
                    "alpha_path": str(alpha_path) if alpha_path.exists() else None,
                    "render_type": "dual",
                    "resolution": resolution_str
                })
                
            else:
                # Single render mode (legacy support for other modes if needed)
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
                
                # Render single video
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
    """Controller for Lyrics mode - 2-Step Guidance Workflow."""
    
    # Signals
    stage_started = Signal(str)
    stage_progress = Signal(str, str, int)
    stage_completed = Signal(str, dict)
    stage_failed = Signal(str, str)
    log = Signal(str)
    all_stages_completed = Signal()
    
    # New signals for 2-step workflow
    draft_ready = Signal(str)  # Emits draft guidance text for UI textbox
    project_created = Signal(str)  # Emits project folder name for UI display
    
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
        """Run complete pipeline: vocals → transcribe/force_align → render."""
        self.log.emit("[Controller] run_all called")
        
        if not self.current_project or not self.current_audio:
            self.log.emit("Error: No project or audio set")
            return
        
        self.run_all_mode = True
        self.cached_settings = settings
        
        self.log.emit(f"[Controller] Project: {self.current_project.project_dir.name}")
        self.log.emit(f"[Controller] Audio: {self.current_audio.name}")
        
        # Check if guidance mode is enabled
        guidance_enabled = settings.get('guidance_enabled', False)
        guidance_text = settings.get('guidance_text', '').strip()
        
        if guidance_enabled and guidance_text:
            self.log.emit("[Controller] GUIDANCE MODE: Using forced alignment")
        else:
            self.log.emit("[Controller] STANDARD MODE: Using Whisper transcription")
        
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
            
            # Check workflow mode
            is_draft_generation = settings.get('is_draft_generation', False)
            
            if is_draft_generation:
                # STEP 1: Generate draft lyrics from Whisper (text only)
                self.log.emit("[Controller] Proceeding to draft transcription (text only)")
                self.run_draft_transcribe(
                    language=settings.get('language', 'auto')
                )
            else:
                # STEP 2: User has guidance text, use forced alignment
                guidance_text = settings.get('guidance_text', '').strip()
                self.log.emit("[Controller] Proceeding with forced alignment")
                self.run_force_align(
                    guidance_text=guidance_text,
                    show_probabilities=settings.get('guidance_show_probabilities', False),
                    pause_gap=settings.get('pause_gap_threshold', 0.6),
                    max_words=settings.get('max_words_per_phrase', 7),
                    punctuation_breaks=settings.get('punctuation_phrase_breaks', True)
                )
    
    def run_draft_transcribe(
        self,
        language: Optional[str] = None
    ):
        """
        Run draft transcription (Step 1).
        Uses Whisper to get transcript TEXT only (no word timestamps or phrases).
        """
        self.log.emit("[Controller] Running draft transcription...")
        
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
        
        worker = DraftTranscribeWorker(
            self.current_project.vocals_wav,
            self.current_project,
            self.client,
            self.logger,
            language=language
        )
        
        worker.signals.stage_started.connect(self.stage_started)
        worker.signals.stage_progress.connect(self.stage_progress)
        worker.signals.stage_completed.connect(self._on_draft_transcribe_completed)
        worker.signals.stage_failed.connect(self._on_stage_failed)
        worker.signals.log.connect(self.log)
        
        self.threadpool.start(worker)
    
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
    def _on_draft_transcribe_completed(self, stage: str, outputs: dict):
        """
        Handler for draft transcription completion (Step 1).
        Flow: Draft Whisper Text → Force Align → Silence Detection → Guidance Text
        """
        self.is_running = False
        self.stage_completed.emit(stage, outputs)
        
        # Save prediction ID
        if 'prediction_id' in outputs:
            self.prediction_ids['transcribe'] = outputs['prediction_id']
        
        self._update_manifest()
        
        # Extract transcript text
        transcript_text = outputs.get('transcript_text', '')
        if not transcript_text:
            self.log.emit("ERROR: No transcript text from Whisper")
            self.run_all_mode = False
            return
        
        self.log.emit(f"[Draft] Transcript chars: {len(transcript_text)}")
        
        # Step 1b: Run forced alignment on draft transcript
        try:
            import json
            from .lyrics_guidance import extract_aligned_word_items, parse_aligned_words
            from .lyrics_text_normalize import normalize_and_merge_contractions
            from .lyrics_silence import create_phrases_from_audio, build_guidance_text
            
            self.log.emit("[Draft] Running force alignment on draft transcript")
            
            vocals_path = self.current_project.vocals_wav
            if not vocals_path or not vocals_path.exists():
                self.log.emit("ERROR: vocals.wav not found")
                self.run_all_mode = False
                return
            
            # Force align draft transcript
            success, align_data, pred_id, metadata = self.client.run_force_align_wordstamps(
                vocals_path,
                transcript_text,
                show_probabilities=False
            )
            
            if not success:
                self.log.emit(f"ERROR: Forced alignment failed: {metadata.get('error', 'Unknown error')}")
                self.run_all_mode = False
                return
            
            # Save raw alignment
            draft_align_file = self.current_project.get_transcript_dir() / "draft_aligned_raw.json"
            with open(draft_align_file, 'w', encoding='utf-8') as f:
                json.dump(align_data, f, indent=2)
            
            # Extract and parse aligned words
            word_items = extract_aligned_word_items(align_data)
            if not word_items:
                self.log.emit("ERROR: No aligned words found")
                self.run_all_mode = False
                return
            
            aligned_words_objs = parse_aligned_words(word_items, use_probabilities=False)
            
            # Merge contractions (can't, don't, I'm, etc.)
            aligned_words_objs = normalize_and_merge_contractions(aligned_words_objs)
            
            # Convert to dict format for silence module
            aligned_words_dicts = [
                {'word': w.text, 'start': w.start, 'end': w.end}
                for w in aligned_words_objs
            ]
            
            self.log.emit(f"[Draft] Aligned {len(aligned_words_dicts)} words")
            
            # Save canonical words.json (draft version)
            from .lyrics_models import WordToken
            word_tokens = [
                WordToken(
                    id=i,
                    text=w.text,
                    start=w.start,
                    end=w.end,
                    confidence=getattr(w, 'probability', None)
                )
                for i, w in enumerate(aligned_words_objs)
            ]
            save_words_json(
                self.current_project.get_transcript_dir() / "words.json",
                word_tokens,
                metadata={'source': 'force_align_draft', 'language': 'auto'}
            )
            
            # Step 1c: Run FFmpeg silence detection + phrase breaking
            phrase_breaks, draft_text, silence_gaps, silence_stats = create_phrases_from_audio(
                aligned_words_dicts,
                vocals_path,
                macro_noise_db=-30.0,
                macro_min_silence=0.40,
                micro_noise_db=-35.0,
                micro_min_silence=0.15,
                merge_threshold=0.10,
                soft_max_chars=120,
                use_fallback_on_failure=True
            )
            
            # Log silence detection results with two-pass stats
            if silence_gaps and silence_stats:
                macro = silence_stats.get('macro_count', 0)
                micro = silence_stats.get('micro_count', 0)
                merged = silence_stats.get('merged_count', 0)
                self.log.emit(f"[Draft] Silences: macro={macro} micro={micro} merged={merged} (macro:-30/0.40, micro:-35/0.15). Built {len(phrase_breaks)} phrases.")
                
                # Save silence gaps with stats
                silence_file = self.current_project.get_transcript_dir() / "silence_gaps.json"
                with open(silence_file, 'w', encoding='utf-8') as f:
                    json.dump({
                        'gaps': [(float(s), float(e)) for s, e in silence_gaps],
                        'stats': silence_stats
                    }, f, indent=2)
            else:
                self.log.emit(f"[Draft] Using fallback phrasing (no silences detected). Built {len(phrase_breaks)} phrases.")
            
            # Save phrase breaks
            breaks_file = self.current_project.get_transcript_dir() / "phrase_breaks.json"
            with open(breaks_file, 'w', encoding='utf-8') as f:
                json.dump({
                    'phrase_breaks': phrase_breaks,
                    'num_words': len(aligned_words_dicts)
                }, f, indent=2)
            
            if not draft_text:
                self.log.emit("ERROR: Failed to generate draft text")
                self.run_all_mode = False
                return
            
            # Save draft guidance text
            draft_file = self.current_project.get_transcript_dir() / "draft_guidance.txt"
            with open(draft_file, 'w', encoding='utf-8') as f:
                f.write(draft_text)
            
            self.log.emit(f"✓ Step 1 Complete: Draft lyrics ready for editing")
            self.log.emit(f"[Draft] {len(phrase_breaks)} phrases, {len(aligned_words_dicts)} words")
            
            # Emit draft_ready signal for UI
            self.draft_ready.emit(draft_text)
            
        except Exception as e:
            self.logger.error(f"[Draft] Unexpected error: {e}")
            import traceback
            self.logger.error(traceback.format_exc())
            self.log.emit(f"ERROR: Draft generation failed: {e}")
        
        # End workflow here - wait for user to approve
        self.run_all_mode = False
    
    @Slot(str, dict)
    def _on_transcribe_completed(self, stage: str, outputs: dict):
        self.is_running = False
        self.stage_completed.emit(stage, outputs)
        
        # Save prediction ID
        if 'prediction_id' in outputs:
            self.prediction_ids['transcribe'] = outputs['prediction_id']
        
        self._update_manifest()
        
        # Check if this was draft generation
        settings = self.cached_settings or {}
        is_draft_generation = settings.get('is_draft_generation', False)
        
        if is_draft_generation:
            # Generate draft guidance text using FFmpeg silence detection
            self.log.emit("[Controller] Generating draft with FFmpeg silence-based phrasing")
            
            try:
                # Import here to avoid dependency issues
                from .lyrics_silence import create_phrases_from_audio
                import json
                
                # Get transcript text from whisper outputs
                transcript_text = ""
                if 'phrases' in outputs and 'words' in outputs:
                    # Extract text from phrases
                    words = outputs['words']
                    transcript_text = ' '.join(w.text for w in words if hasattr(w, 'text'))
                
                if not transcript_text:
                    # Fallback: parse raw whisper file
                    transcript_text = self._extract_transcript_from_whisper()
                
                if not transcript_text:
                    self.log.emit("ERROR: Failed to extract transcript text from Whisper")
                    self.run_all_mode = False
                    return
                
                # Now run forced alignment to get precise word timings
                self.log.emit(f"[Draft] Running forced alignment on transcript ({len(transcript_text)} chars)")
                
                # Use vocals.wav for alignment
                vocals_path = self.current_project.vocals_wav
                if not vocals_path or not vocals_path.exists():
                    self.log.emit("ERROR: vocals.wav not found")
                    self.run_all_mode = False
                    return
                
                # Call force align
                success, align_data, pred_id, metadata = self.client.run_force_align_wordstamps(
                    vocals_path,
                    transcript_text,
                    show_probabilities=False
                )
                
                if not success:
                    self.log.emit(f"ERROR: Forced alignment failed: {metadata.get('error', 'Unknown error')}")
                    self.run_all_mode = False
                    return
                
                # Save raw alignment
                draft_align_file = self.current_project.get_transcript_dir() / "draft_aligned_raw.json"
                with open(draft_align_file, 'w', encoding='utf-8') as f:
                    json.dump(align_data, f, indent=2)
                
                # Extract aligned words
                from .lyrics_guidance import extract_aligned_word_items, parse_aligned_words
                
                word_items = extract_aligned_word_items(align_data)
                if not word_items:
                    self.log.emit("ERROR: No aligned words found")
                    self.run_all_mode = False
                    return
                
                aligned_words_objs = parse_aligned_words(word_items, use_probabilities=False)
                
                # Normalize and merge contractions
                from .lyrics_text_normalize import normalize_and_merge_contractions
                aligned_words_objs = normalize_and_merge_contractions(aligned_words_objs)
                
                # Convert to dict format for silence module
                aligned_words_dicts = [
                    {'word': w.text, 'start': w.start, 'end': w.end}
                    for w in aligned_words_objs
                ]
                
                self.log.emit(f"[Draft] Aligned {len(aligned_words_dicts)} words")
                
                # Run two-pass FFmpeg silence detection + phrase breaking
                phrase_breaks, draft_text, silence_gaps, silence_stats = create_phrases_from_audio(
                    aligned_words_dicts,
                    vocals_path,
                    macro_noise_db=-30.0,
                    macro_min_silence=0.40,
                    micro_noise_db=-35.0,
                    micro_min_silence=0.15,
                    merge_threshold=0.10,
                    soft_max_chars=120,
                    use_fallback_on_failure=True
                )
                
                # Log silence detection results with two-pass stats
                if silence_gaps and silence_stats:
                    macro = silence_stats.get('macro_count', 0)
                    micro = silence_stats.get('micro_count', 0)
                    merged = silence_stats.get('merged_count', 0)
                    self.log.emit(f"[Draft] Silences: macro={macro} micro={micro} merged={merged} (macro:-30/0.40, micro:-35/0.15). Built {len(phrase_breaks)} phrases.")
                    
                    # Save silence gaps with stats
                    silence_file = self.current_project.get_transcript_dir() / "silence_gaps.json"
                    with open(silence_file, 'w', encoding='utf-8') as f:
                        json.dump({
                            'gaps': [(float(s), float(e)) for s, e in silence_gaps],
                            'stats': silence_stats
                        }, f, indent=2)
                else:
                    self.log.emit(f"[Draft] Using fallback phrasing (no silences detected). Built {len(phrase_breaks)} phrases.")
                
                # Save phrase breaks
                breaks_file = self.current_project.get_transcript_dir() / "phrase_breaks.json"
                with open(breaks_file, 'w', encoding='utf-8') as f:
                    json.dump({
                        'phrase_breaks': phrase_breaks,
                        'num_words': len(aligned_words_dicts)
                    }, f, indent=2)
                
                if draft_text:
                    # Save draft guidance text
                    draft_file = self.current_project.get_transcript_dir() / "draft_guidance.txt"
                    with open(draft_file, 'w', encoding='utf-8') as f:
                        f.write(draft_text)
                    self.log.emit(f"[Controller] Draft guidance saved: {len(draft_text)} chars, {len(phrase_breaks)} phrases")
                    
                    # Emit draft_ready signal for UI
                    self.draft_ready.emit(draft_text)
                    self.log.emit("✓ Step 1 Complete: Draft lyrics ready for editing")
                else:
                    self.log.emit("ERROR: Failed to generate draft text")
                
            except Exception as e:
                self.logger.error(f"[Draft] Unexpected error: {e}")
                import traceback
                self.logger.error(traceback.format_exc())
                self.log.emit(f"ERROR: Draft generation failed: {e}")
            
            # End workflow here - wait for user to approve
            self.run_all_mode = False
        elif self.run_all_mode:
            # Old path: continue to render
            self.run_render()
    
    def run_force_align(
        self,
        guidance_text: str,
        show_probabilities: bool = False,
        pause_gap: float = 0.6,
        max_words: int = 7,
        punctuation_breaks: bool = True
    ):
        """Run forced alignment with guidance lyrics."""
        self.log.emit("[Controller] run_force_align called")
        
        if not self.current_project:
            self.log.emit("Error: No project set")
            return
        
        if not guidance_text.strip():
            self.log.emit("Error: Guidance text is empty")
            return
        
        # Use vocals if available, otherwise use input audio
        audio_path = None
        original_audio = None
        
        if self.current_project.vocals_wav and self.current_project.vocals_wav.exists():
            audio_path = self.current_project.vocals_wav
            self.log.emit("[ForceAlign] Using vocals.wav for alignment")
            # Keep reference to original audio for retry if needed
            if self.current_project.input_audio and self.current_project.input_audio.exists():
                original_audio = self.current_project.input_audio
        elif self.current_project.input_audio and self.current_project.input_audio.exists():
            audio_path = self.current_project.input_audio
            self.log.emit("[ForceAlign] WARNING: Using input audio (vocals not extracted; alignment may be less accurate)")
        else:
            self.log.emit("Error: No audio file found for alignment")
            return
        
        if self.is_running:
            self.log.emit("Error: A task is already running")
            return
        
        self.is_running = True
        
        worker = ForceAlignWorker(
            audio_path,
            self.current_project,
            self.client,
            self.logger,
            guidance_text=guidance_text,
            show_probabilities=show_probabilities,
            pause_gap_threshold=pause_gap,
            max_words_per_phrase=max_words,
            punctuation_breaks=punctuation_breaks,
            original_audio_path=original_audio  # For retry if vocals alignment fails
        )
        
        worker.signals.stage_started.connect(self.stage_started)
        worker.signals.stage_progress.connect(self.stage_progress)
        worker.signals.stage_completed.connect(self._on_force_align_completed)
        worker.signals.stage_failed.connect(self._on_force_align_failed)
        worker.signals.log.connect(self.log)
        
        self.threadpool.start(worker)
    
    @Slot(str, dict)
    def _on_force_align_completed(self, stage: str, outputs: dict):
        self.is_running = False
        self.stage_completed.emit(stage, outputs)
        
        # Save prediction ID
        if 'prediction_id' in outputs:
            self.prediction_ids['force_align'] = outputs['prediction_id']
        
        self._update_manifest()
        
        if self.run_all_mode:
            self.run_render()
    
    @Slot(str, str)
    def _on_force_align_failed(self, stage: str, error: str):
        """Handle force align failure with optional fallback to Whisper."""
        self.is_running = False
        self.stage_failed.emit(stage, error)
        self.log.emit(f"ERROR: {stage} failed - {error}")
        
        # Check if we should fallback to Whisper
        settings = self.cached_settings or {}
        fallback_enabled = True  # Could be made configurable
        
        if self.run_all_mode and fallback_enabled:
            self.log.emit("[Controller] Falling back to Whisper transcription...")
            self.run_transcribe(
                transcription_model=settings.get('transcription_model', 'openai_whisper'),
                language=settings.get('language', 'auto'),
                pause_gap=settings.get('pause_gap_threshold', 0.6),
                max_words=settings.get('max_words_per_phrase', 7),
                punctuation_breaks=settings.get('punctuation_phrase_breaks', True)
            )
        else:
            self.run_all_mode = False
    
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
    
    # ============================================================================
    # NEW 2-STEP WORKFLOW METHODS
    # ============================================================================
    
    def run_generate_draft(self, settings: dict):
        """
        STEP 1: Generate draft lyrics from audio.
        Runs: Demucs → Whisper → Draft Text
        Emits: draft_ready(text) when complete
        """
        self.log.emit("[Controller] Step 1: Generate Draft Lyrics")
        
        if not self.current_project or not self.current_audio:
            self.log.emit("Error: No project or audio set")
            return
        
        if self.is_running:
            self.log.emit("Error: A task is already running")
            return
        
        self.run_all_mode = True  # Chain through to whisper
        
        # Mark as draft generation mode
        settings = settings.copy()
        settings['is_draft_generation'] = True
        self.cached_settings = settings
        
        self.log.emit(f"[Controller] Project: {self.current_project.project_dir.name}")
        self.log.emit(f"[Controller] Audio: {self.current_audio.name}")
        self.log.emit("[Controller] Running Demucs vocal separation...")
        
        # Start with vocals separation (run_vocals will set is_running)
        self.run_vocals(settings.get('separator_model', 'demucs'))
    
    def run_align_and_render(self, guidance_text: str, settings: dict):
        """
        STEP 2: Force align guidance text and render video.
        Runs: ForceAlign → Render
        """
        self.log.emit("[Controller] Step 2: Approve Lyrics & Render")
        
        if not self.current_project:
            self.log.emit("Error: No project set")
            return
        
        if not guidance_text.strip():
            self.log.emit("Error: Guidance text is empty")
            return
        
        if self.is_running:
            self.log.emit("Error: A task is already running")
            return
        
        # Save final guidance text to project
        final_guidance_file = self.current_project.get_transcript_dir() / "final_guidance.txt"
        with open(final_guidance_file, 'w', encoding='utf-8') as f:
            f.write(guidance_text)
        self.log.emit(f"[Controller] Saved final guidance text ({len(guidance_text)} chars)")
        
        self.run_all_mode = True  # Chain through to render
        self.cached_settings = settings
        
        # Run forced alignment (run_force_align will set is_running)
        self.run_force_align(
            guidance_text=guidance_text,
            show_probabilities=settings.get('guidance_show_probabilities', False),
            pause_gap=settings.get('pause_gap_threshold', 0.6),
            max_words=settings.get('max_words_per_phrase', 7),
            punctuation_breaks=settings.get('punctuation_phrase_breaks', True)
        )
    
    def _extract_transcript_from_whisper(self) -> str:
        """Extract transcript text from Whisper raw output file."""
        try:
            transcript_dir = self.current_project.get_transcript_dir()
            
            # Try multiple possible filenames
            for filename in ["raw_openai_whisper.json", "raw_whisper.json", "raw_whisper_timestamped.json"]:
                raw_file = transcript_dir / filename
                if raw_file.exists():
                    import json
                    with open(raw_file, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    
                    # Extract text from segments
                    if isinstance(data, dict) and 'segments' in data:
                        segments = data['segments']
                        texts = [seg.get('text', '').strip() for seg in segments if isinstance(seg, dict)]
                        return ' '.join(texts)
                    elif isinstance(data, dict) and 'text' in data:
                        return data['text']
                    
            return ""
        except Exception as e:
            self.logger.error(f"[Draft] Failed to extract transcript: {e}")
            return ""
    
    def _generate_draft_from_phrases(self, phrases: list, words: list) -> str:
        """
        Generate draft guidance text from phrases and words.
        Each phrase becomes one line.
        """
        try:
            # Create word lookup by ID for fast access
            word_lookup = {w.id: w for w in words}
            
            lines = []
            for phrase in phrases:
                # Get words for this phrase
                phrase_words = [word_lookup[wid].text for wid in phrase.word_ids if wid in word_lookup]
                
                if phrase_words:
                    # Merge apostrophe-separated contractions
                    phrase_words = self._merge_contractions(phrase_words)
                    line = ' '.join(phrase_words)
                    lines.append(line)
            
            draft_text = '\n'.join(lines)
            self.logger.info(f"[Draft] Generated {len(lines)} lines from {len(phrases)} phrases")
            
            return draft_text
            
        except Exception as e:
            self.logger.error(f"[Draft] Failed to generate from phrases: {e}")
            import traceback
            self.logger.error(traceback.format_exc())
            return ""
    
    def _merge_contractions(self, words: list) -> list:
        """
        Merge apostrophe-separated words back into contractions.
        Examples: ["can'", "t"] → ["can't"], ["I'", "m"] → ["I'm"]
        """
        if not words:
            return words
        
        merged = []
        i = 0
        while i < len(words):
            current = words[i]
            
            # Check if current word ends with apostrophe and next word exists
            if i + 1 < len(words) and current.endswith("'"):
                next_word = words[i + 1]
                # If next word is a single letter or short suffix, merge them
                if len(next_word) <= 3 and next_word[0].isalpha():
                    merged.append(current + next_word)
                    i += 2  # Skip both words
                    continue
            
            merged.append(current)
            i += 1
        
        return merged
    
    def _generate_draft_from_whisper(self) -> str:
        """
        Convert Whisper transcription output to draft guidance text.
        Each Whisper segment becomes one line (one phrase).
        """
        try:
            # Load raw whisper output - try multiple possible filenames
            transcript_dir = self.current_project.get_transcript_dir()
            raw_whisper_file = None
            
            for filename in ["raw_openai_whisper.json", "raw_whisper.json", "raw_whisper_timestamped.json"]:
                candidate = transcript_dir / filename
                if candidate.exists():
                    raw_whisper_file = candidate
                    self.logger.info(f"[Draft] Found whisper output: {filename}")
                    break
            
            if not raw_whisper_file:
                self.logger.error("[Draft] Raw Whisper file not found")
                self.logger.error(f"[Draft] Looked in: {transcript_dir}")
                return ""
            
            with open(raw_whisper_file, 'r', encoding='utf-8') as f:
                whisper_data = json.load(f)
            
            # Extract segments
            segments = []
            if isinstance(whisper_data, dict):
                segments = whisper_data.get('segments', whisper_data.get('text', []))
            elif isinstance(whisper_data, list):
                segments = whisper_data
            
            # Convert each segment to a line
            lines = []
            for segment in segments:
                if isinstance(segment, dict):
                    text = segment.get('text', '').strip()
                elif isinstance(segment, str):
                    text = segment.strip()
                else:
                    continue
                
                if text:
                    lines.append(text)
            
            # Join with newlines
            draft_text = '\n'.join(lines)
            self.logger.info(f"[Draft] Generated {len(lines)} lines from {len(segments)} segments")
            
            return draft_text
            
        except Exception as e:
            self.logger.error(f"[Draft] Failed to generate: {e}")
            import traceback
            self.logger.error(traceback.format_exc())
            return ""

