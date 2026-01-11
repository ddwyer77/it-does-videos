"""
Lyrics Page - Simplified 2-Step Guidance Workflow
Format: 9:16 (1080x1920), 30fps, always renders both white MP4 + alpha MOV
Step 1: Generate Draft Lyrics (Demucs + Whisper)
Step 2: Approve Lyrics & Render (Force Align + Dual Render)
"""
from pathlib import Path
from typing import Optional, Callable
import shutil
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QPushButton,
    QLabel, QTextEdit, QProgressBar, QFileDialog,
    QMessageBox, QScrollArea, QSizePolicy
)
from PySide6.QtCore import Qt, Slot, QUrl
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput

from ...core.replicate_client import ReplicateClient
from ...core.lyrics_controller import LyricsController
from ...core.lyrics_models import LyricsProject
from ...core.settings_store import SettingsStore
from ..widgets import DropZone, CollapsibleSection
from ..widgets.media_preview import VideoPlayerWidget
import subprocess


class LyricsPage(QWidget):
    """Lyrics mode - simplified 2-step guidance workflow with dual render."""
    
    def __init__(self, token_provider: Callable[[], str], parent=None):
        super().__init__(parent)
        self.token_provider = token_provider
        self.settings_store = SettingsStore()
        
        # State
        self.current_audio: Optional[Path] = None
        self.current_project: Optional[LyricsProject] = None
        self.draft_text: str = ""
        
        # Controller (initialized when needed)
        self.controller: Optional[LyricsController] = None
        
        # Audio player for input audio
        self.audio_player = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.audio_player.setAudioOutput(self.audio_output)
        
        self._init_ui()
    
    def _init_ui(self):
        """Initialize the simplified UI."""
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(5)
        main_layout.setContentsMargins(5, 5, 5, 5)
        
        # Title
        title = QLabel("Lyrics Video Generator")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        main_layout.addWidget(title)
        
        subtitle = QLabel("Format: 9:16 (1080×1920) • Outputs: White MP4 + Alpha MOV")
        subtitle.setStyleSheet("font-size: 11px; color: #666;")
        main_layout.addWidget(subtitle)
        
        # Scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setSpacing(10)
        scroll_layout.setContentsMargins(5, 5, 5, 5)
        
        # === AUDIO INPUT SECTION (not collapsible) ===
        input_header = QLabel("Audio Input")
        input_header.setAlignment(Qt.AlignCenter)
        input_header.setStyleSheet(
            "font-size: 13px; font-weight: bold; background-color: #4A90E2; "
            "color: white; padding: 8px; border-radius: 4px; text-align: center;"
        )
        scroll_layout.addWidget(input_header)
        
        input_layout = QVBoxLayout()
        input_layout.setSpacing(8)
        input_layout.setContentsMargins(10, 5, 10, 5)
        
        # Fat rectangle audio drop zone (left-aligned)
        audio_row = QHBoxLayout()
        self.audio_drop_zone = DropZone(
            "Click to upload audio\nor drag audio here",
            "Audio Files (*.mp3 *.wav *.m4a *.aac *.flac *.ogg)"
        )
        self.audio_drop_zone.setFixedSize(180, 145)  # Fat rectangle
        self.audio_drop_zone.file_dropped.connect(self._on_audio_selected)
        audio_row.addWidget(self.audio_drop_zone)
        audio_row.addStretch()
        input_layout.addLayout(audio_row)
        
        # Selected audio filename (more prominent)
        self.audio_filename_label = QLabel("No audio selected")
        self.audio_filename_label.setStyleSheet(
            "font-size: 14px; font-weight: bold; color: #0066cc; padding: 8px; "
            "background-color: #f0f8ff; border-radius: 4px;"
        )
        input_layout.addWidget(self.audio_filename_label)
        
        # Audio player controls
        player_row = QHBoxLayout()
        player_row.setSpacing(5)
        self.play_btn = QPushButton("▶ Play")
        self.play_btn.setEnabled(False)
        self.play_btn.setMaximumWidth(100)
        self.play_btn.clicked.connect(self._toggle_playback)
        player_row.addWidget(self.play_btn)
        player_row.addStretch()
        input_layout.addLayout(player_row)
        
        scroll_layout.addLayout(input_layout)
        
        # === STEP 1: GENERATE DRAFT (no header, button is self-describing) ===
        step1_layout = QVBoxLayout()
        step1_layout.setSpacing(8)
        step1_layout.setContentsMargins(10, 10, 10, 5)
        
        info_label = QLabel("Generate draft lyrics from audio using AI transcription.")
        info_label.setStyleSheet("font-size: 11px; color: #666;")
        step1_layout.addWidget(info_label)
        
        # Primary button (green, matches Step 2 styling exactly)
        self.generate_draft_btn = QPushButton("Step 1: Generate Draft Lyrics")
        self.generate_draft_btn.setEnabled(False)
        self.generate_draft_btn.setMinimumHeight(40)
        self.generate_draft_btn.setStyleSheet("font-size: 13px; font-weight: bold; background-color: #4CAF50; color: white;")
        self.generate_draft_btn.clicked.connect(self._on_generate_draft)
        step1_layout.addWidget(self.generate_draft_btn)
        
        # Regenerate Draft button (secondary action: small, left-aligned)
        regenerate_row = QHBoxLayout()
        self.regenerate_btn = QPushButton("Regenerate Draft")
        self.regenerate_btn.setEnabled(False)
        self.regenerate_btn.setMaximumWidth(260)
        self.regenerate_btn.clicked.connect(self._on_regenerate_draft)
        regenerate_row.addWidget(self.regenerate_btn, alignment=Qt.AlignLeft)
        regenerate_row.addStretch(1)
        step1_layout.addLayout(regenerate_row)
        
        scroll_layout.addLayout(step1_layout)
        
        # === GUIDANCE TEXT (collapsible, default OPEN) ===
        guidance_section = CollapsibleSection("Lyrics (edit as needed)")
        guidance_layout = QVBoxLayout()
        guidance_layout.setSpacing(8)
        
        tip_label = QLabel("Tip: Short phrases (≈ 5–7 words per line) usually look best.")
        tip_label.setStyleSheet("font-size: 11px; color: #666; font-style: italic;")
        guidance_layout.addWidget(tip_label)
        
        self.guidance_text_edit = QTextEdit()
        self.guidance_text_edit.setPlaceholderText(
            "Lyrics will appear here after Step 1, or type your own.\n\n"
            "One phrase per line.\nEmpty lines are ignored."
        )
        self.guidance_text_edit.setMinimumHeight(200)
        self.guidance_text_edit.textChanged.connect(self._update_approve_button)
        guidance_layout.addWidget(self.guidance_text_edit)
        
        guidance_section.add_layout(guidance_layout)
        guidance_section.toggle_btn.setChecked(True)  # Default OPEN
        guidance_section._toggle(True)
        scroll_layout.addWidget(guidance_section)
        
        # === STEP 2: APPROVE & RENDER (no header, button is self-describing) ===
        step2_layout = QVBoxLayout()
        step2_layout.setSpacing(8)
        step2_layout.setContentsMargins(10, 10, 10, 5)
        
        info_label2 = QLabel("Generate word-level timestamps and render both outputs.")
        info_label2.setStyleSheet("font-size: 11px; color: #666;")
        step2_layout.addWidget(info_label2)
        
        # Primary button (green, matches Step 1 styling exactly)
        self.approve_render_btn = QPushButton("Step 2: Approve Lyrics & Render")
        self.approve_render_btn.setEnabled(False)
        self.approve_render_btn.setMinimumHeight(40)
        self.approve_render_btn.setStyleSheet("font-size: 13px; font-weight: bold; background-color: #4CAF50; color: white;")
        self.approve_render_btn.clicked.connect(self._on_approve_and_render)
        step2_layout.addWidget(self.approve_render_btn)
        
        # Add vertical spacing
        step2_layout.addSpacing(4)
        
        # Retry Render button (secondary action: small, left-aligned)
        retry_row = QHBoxLayout()
        self.retry_render_btn = QPushButton("Retry Render")
        self.retry_render_btn.setEnabled(False)
        self.retry_render_btn.setMaximumWidth(260)
        self.retry_render_btn.clicked.connect(self._on_retry_render)
        retry_row.addWidget(self.retry_render_btn, alignment=Qt.AlignLeft)
        retry_row.addStretch(1)
        step2_layout.addLayout(retry_row)
        
        scroll_layout.addLayout(step2_layout)
        
        # === VIDEO PREVIEW (collapsible, default CLOSED, auto-expands on render) ===
        self.preview_section = CollapsibleSection("Video Preview (White MP4)")
        preview_layout = QVBoxLayout()
        preview_layout.setSpacing(5)
        preview_layout.setContentsMargins(10, 5, 10, 5)
        
        # 9:16 aspect ratio player (360x640) without source buttons
        # Create widget once and keep it to avoid duplication
        self.video_preview = VideoPlayerWidget(aspect_ratio="9:16", show_source_buttons=False)
        preview_layout.addWidget(self.video_preview, alignment=Qt.AlignCenter)
        
        self.preview_section.add_layout(preview_layout)
        self.preview_section.toggle_btn.setChecked(False)  # Default CLOSED
        self.preview_section._toggle(False)
        scroll_layout.addWidget(self.preview_section)
        
        # === EXPORT SECTION (not collapsible) ===
        export_header = QLabel("Export")
        export_header.setAlignment(Qt.AlignCenter)
        export_header.setStyleSheet(
            "font-size: 13px; font-weight: bold; background-color: #4A90E2; "
            "color: white; padding: 8px; border-radius: 4px; margin-top: 10px; text-align: center;"
        )
        scroll_layout.addWidget(export_header)
        
        export_layout = QVBoxLayout()
        export_layout.setSpacing(8)
        export_layout.setContentsMargins(10, 5, 10, 5)
        
        export_info = QLabel("Export already-rendered files to a location of your choice.")
        export_info.setStyleSheet("font-size: 11px; color: #666;")
        export_layout.addWidget(export_info)
        
        export_row = QHBoxLayout()
        export_row.setSpacing(5)
        
        self.export_white_btn = QPushButton("Export Video (White MP4)")
        self.export_white_btn.setEnabled(False)
        self.export_white_btn.clicked.connect(self._export_white_video)
        export_row.addWidget(self.export_white_btn)
        
        self.export_alpha_btn = QPushButton("Export Alpha (Transparent MOV)")
        self.export_alpha_btn.setEnabled(False)
        self.export_alpha_btn.clicked.connect(self._export_alpha_video)
        export_row.addWidget(self.export_alpha_btn)
        
        export_layout.addLayout(export_row)
        
        self.open_folder_btn = QPushButton("Open Project Folder")
        self.open_folder_btn.setEnabled(False)
        self.open_folder_btn.clicked.connect(self._open_project_folder)
        export_layout.addWidget(self.open_folder_btn)
        
        scroll_layout.addLayout(export_layout)
        
        # === PROGRESS & STATUS ===
        status_section = QGroupBox("Status")
        status_layout = QVBoxLayout()
        status_layout.setSpacing(5)
        
        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet("font-weight: bold;")
        status_layout.addWidget(self.status_label)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        status_layout.addWidget(self.progress_bar)
        
        status_section.setLayout(status_layout)
        scroll_layout.addWidget(status_section)
        
        # === LOG SECTION ===
        log_section = CollapsibleSection("Logs")
        log_layout = QVBoxLayout()
        log_layout.setSpacing(5)
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(200)
        self.log_text.setStyleSheet("font-family: monospace; font-size: 10px;")
        log_layout.addWidget(self.log_text)
        
        log_section.add_layout(log_layout)
        log_section.toggle_btn.setChecked(False)
        log_section._toggle(False)
        scroll_layout.addWidget(log_section)
        
        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)
        main_layout.addWidget(scroll, 1)
    
    @Slot(str)
    def _on_audio_selected(self, audio_path: str):
        """Handle audio file selection."""
        self.current_audio = Path(audio_path)
        self.audio_filename_label.setText(f"Audio selected: {self.current_audio.name}")
        self._log(f"Audio selected: {self.current_audio.name}")
        
        # Load audio for preview playback
        self.audio_player.setSource(QUrl.fromLocalFile(str(self.current_audio)))
        self.play_btn.setEnabled(True)
        
        # Enable Step 1
        self.generate_draft_btn.setEnabled(True)
        
        # Update approve button state
        self._update_approve_button()
    
    def _toggle_playback(self):
        """Toggle audio playback."""
        if self.audio_player.playbackState() == QMediaPlayer.PlayingState:
            self.audio_player.pause()
            self.play_btn.setText("▶ Play")
        else:
            self.audio_player.play()
            self.play_btn.setText("⏸ Pause")
    
    def _update_approve_button(self):
        """Enable approve button if conditions are met."""
        has_audio = self.current_audio is not None
        has_text = len(self.guidance_text_edit.toPlainText().strip()) > 0
        self.approve_render_btn.setEnabled(has_audio and has_text)
    
    def _on_generate_draft(self):
        """Generate draft lyrics (Step 1)."""
        if not self.current_audio:
            QMessageBox.warning(self, "No Audio", "Please select an audio file first.")
            return
        
        token = self.token_provider()
        if not token:
            QMessageBox.warning(self, "No API Token", "Please configure your Replicate API token in Settings.")
            return
        
        self._ensure_controller()
        
        # Gather simplified settings (format is hardcoded)
        settings = self._gather_settings()
        settings['is_draft_generation'] = True
        
        try:
            self._disable_controls()
            self._log("[Controller] Step 1: Generate Draft Lyrics")
            self.controller.run_generate_draft(settings)
        except Exception as e:
            self._log(f"ERROR: Failed to start draft generation: {e}")
            QMessageBox.critical(self, "Error", f"Failed to start draft generation:\n{e}")
            self._enable_controls()
    
    def _on_approve_and_render(self):
        """Approve lyrics and render both outputs (Step 2)."""
        if not self.current_audio:
            QMessageBox.warning(self, "No Audio", "Please select an audio file first.")
            return
        
        guidance_text = self.guidance_text_edit.toPlainText().strip()
        if not guidance_text:
            QMessageBox.warning(self, "No Lyrics", "Please enter or generate lyrics first.")
            return
        
        token = self.token_provider()
        if not token:
            QMessageBox.warning(self, "No API Token", "Please configure your Replicate API token in Settings.")
            return
        
        self._ensure_controller()
        
        # Gather simplified settings (format is hardcoded)
        settings = self._gather_settings()
        settings['is_draft_generation'] = False
        
        try:
            self._disable_controls()
            self._log("[Controller] Step 2: Approve Lyrics & Render")
            self.controller.run_align_and_render(guidance_text, settings)
        except Exception as e:
            self._log(f"ERROR: Failed to start render: {e}")
            QMessageBox.critical(self, "Error", f"Failed to start render:\n{e}")
            self._enable_controls()
    
    def _on_regenerate_draft(self):
        """Regenerate draft lyrics (re-run Step 1)."""
        # Confirm if user has edits
        current_text = self.guidance_text_edit.toPlainText().strip()
        if current_text and current_text != self.draft_text:
            reply = QMessageBox.question(
                self, "Confirm Regenerate",
                "This will overwrite your current edits. Continue?",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply != QMessageBox.Yes:
                return
        
        self._on_generate_draft()
    
    def _on_retry_render(self):
        """Retry render (re-run Step 2 with current text)."""
        self._on_approve_and_render()
    
    def _ensure_controller(self):
        """
        Ensure controller is initialized with CURRENT token.
        Always recreates the ReplicateClient to use the latest token from UI.
        """
        # Always get fresh token from UI
        token = self.token_provider()
        
        # Sanitize token: strip whitespace and remove "Bearer " prefix if present
        token = token.strip()
        if token.lower().startswith("bearer "):
            token = token.split(" ", 1)[1].strip()
        
        # Log token info for debugging (safe - no secret leakage)
        token_present = bool(token)
        token_len = len(token) if token else 0
        token_prefix = token[:3] if len(token) >= 3 else ""
        token_suffix = token[-4:] if len(token) >= 4 else ""
        
        self._log(f"[Token Check] present={token_present} len={token_len} prefix={token_prefix} suffix=...{token_suffix}")
        
        if not token:
            raise ValueError("No Replicate API token. Please paste your r8_ token in the header.")
        
        # Always create fresh client with current token (fixes 401 after token update)
        client = ReplicateClient(token)
        
        # If controller doesn't exist, create it
        if not self.controller:
            config_dir = Path.home() / ".batch_video_builder"
            self.controller = LyricsController(client, config_dir)
            
            # Connect signals (only once)
            self.controller.stage_started.connect(self._on_stage_started)
            self.controller.stage_progress.connect(self._on_stage_progress)
            self.controller.stage_completed.connect(self._on_stage_completed)
            self.controller.stage_failed.connect(self._on_stage_failed)
            self.controller.log.connect(self._log)
            self.controller.all_stages_completed.connect(self._on_all_completed)
            self.controller.draft_ready.connect(self._on_draft_ready)
            self.controller.project_created.connect(self._on_project_created)
        else:
            # Controller exists: update its client with fresh token
            self.controller.client = client
            self._log("[Controller] Updated client with fresh token")
        
        # Create project if needed
        if not self.current_project:
            # Get base output folder from settings
            settings = self.settings_store.get_lyrics_settings()
            base_folder = Path(settings.base_output_folder).expanduser()
            
            self.current_project = self.controller.create_project(self.current_audio, base_folder)
            self.controller.set_project(self.current_project, self.current_audio)
            self._log(f"Project created: {self.current_project.project_dir.name}")
            self.open_folder_btn.setEnabled(True)
    
    def _gather_settings(self) -> dict:
        """Gather hardcoded render settings (no UI controls)."""
        return {
            'resolution': '1080x1920',
            'width': 1080,
            'height': 1920,
            'fps': 30,
            'render_type': 'dual',  # Always render both white + alpha
            'background_mode': 'white',  # For white render
            'background_video': None,  # No burn-on-background
            'font_name': 'Arial Narrow',
            'scale_x': 90,
            'blur': 0.9,
            'margin_l': 120,
            'margin_t': 180,
            'margin_r': 120,
            'margin_b': 180,
            'ass_alignment': 5,
            'language': 'auto',  # Always auto-detect
            'pause_gap_threshold': 0.6,
            'max_words_per_phrase': 7,
            'punctuation_phrase_breaks': True,
            'separator_model': 'demucs',
            'transcription_model': 'openai_whisper',
            'guidance_show_probabilities': False,
            'include_audio_in_overlay': True  # Always include audio
        }
    
    def _disable_controls(self):
        """Disable controls during processing."""
        self.generate_draft_btn.setEnabled(False)
        self.approve_render_btn.setEnabled(False)
        self.regenerate_btn.setEnabled(False)
        self.retry_render_btn.setEnabled(False)
        self.export_white_btn.setEnabled(False)
        self.export_alpha_btn.setEnabled(False)
    
    def _enable_controls(self):
        """Re-enable controls after processing."""
        if self.current_audio:
            self.generate_draft_btn.setEnabled(True)
            self.regenerate_btn.setEnabled(True)
        
        self._update_approve_button()
        self.retry_render_btn.setEnabled(True)
        
        # Enable export buttons if files exist
        self._update_export_buttons()
    
    def _load_preview_and_expand(self, video_path: Path):
        """Load video into preview widget and auto-expand the preview section."""
        # Load the video
        self.video_preview.load_video(video_path)
        
        # Auto-expand the preview section so user sees the new render
        if not self.preview_section.toggle_btn.isChecked():
            self.preview_section.toggle_btn.setChecked(True)
            self.preview_section._toggle(True)
            self._log("[Preview] Auto-expanded preview section (new render ready)")
    
    def _update_export_buttons(self):
        """Enable export buttons if rendered files exist."""
        if not self.current_project:
            return
        
        renders_dir = self.current_project.get_renders_dir()
        white_path = renders_dir / "white_1080x1920.mp4"
        alpha_path = renders_dir / "alpha_1080x1920.mov"
        
        self.export_white_btn.setEnabled(white_path.exists())
        self.export_alpha_btn.setEnabled(alpha_path.exists())
    
    @Slot(str)
    def _on_stage_started(self, stage: str):
        """Handle stage start."""
        self.status_label.setText(f"Running: {stage}")
        self._log(f"Stage started: {stage}")
        self.progress_bar.setValue(0)
    
    @Slot(str, str, int)
    def _on_stage_progress(self, stage: str, message: str, percent: int):
        """Handle stage progress."""
        self.status_label.setText(f"{stage}: {message}")
        self.progress_bar.setValue(percent)
    
    @Slot(str, dict)
    def _on_stage_completed(self, stage: str, outputs: dict):
        """Handle stage completion."""
        self.status_label.setText(f"✓ {stage} complete")
        self._log(f"Stage completed: {stage}")
        self._enable_controls()
        
        if stage == "render":
            # Dual render completed - load white preview and enable exports
            if self.current_project:
                renders_dir = self.current_project.get_renders_dir()
                white_path = renders_dir / "white_1080x1920.mp4"
                
                if white_path.exists():
                    self._log(f"Loading white preview: {white_path.name}")
                    from PySide6.QtCore import QTimer
                    # Load video and auto-expand preview section
                    QTimer.singleShot(500, lambda: self._load_preview_and_expand(white_path))
                
                # Update export buttons
                self._update_export_buttons()
                
                # Show success message
                alpha_path = renders_dir / "alpha_1080x1920.mov"
                if white_path.exists() and alpha_path.exists():
                    self.status_label.setText("✓ Rendered: White MP4 + Alpha MOV")
    
    @Slot(str, str)
    def _on_stage_failed(self, stage: str, error: str):
        """Handle stage failure."""
        self.status_label.setText(f"✗ {stage} failed")
        self._log(f"ERROR: {stage} failed - {error}")
        self._enable_controls()
        QMessageBox.critical(self, "Stage Failed", f"{stage} failed:\n{error}")
    
    @Slot()
    def _on_all_completed(self):
        """Handle all stages completed."""
        self.status_label.setText("✓ All stages completed!")
        self._log("✓ All stages completed!")
        self._enable_controls()
    
    @Slot(str)
    def _on_draft_ready(self, draft_text: str):
        """Handle draft lyrics ready from Step 1."""
        self.draft_text = draft_text
        self.guidance_text_edit.setPlainText(draft_text)
        self._log(f"✓ Step 1 Complete: Draft lyrics ready for editing")
        self._update_approve_button()
        
        # Enable regenerate button
        self.regenerate_btn.setEnabled(True)
        
        QMessageBox.information(
            self, "Draft Ready",
            "Draft lyrics generated!\n\n"
            "Review and edit as needed, then click 'Approve Lyrics & Render'."
        )
    
    @Slot(str)
    def _on_project_created(self, project_name: str):
        """Handle project created."""
        self._log(f"Project created: {project_name}")
    
    def _log(self, message: str):
        """Add message to log."""
        self.log_text.append(message)
    
    def _open_project_folder(self):
        """Open the project folder in Finder."""
        if self.current_project:
            subprocess.run(["open", str(self.current_project.project_dir)])
        else:
            QMessageBox.information(self, "No Project", "No project created yet.")
    
    def _export_white_video(self):
        """Export the white MP4 (copy to user-chosen location)."""
        if not self.current_project:
            QMessageBox.information(self, "No Project", "No project created yet.")
            return
        
        renders_dir = self.current_project.get_renders_dir()
        white_path = renders_dir / "white_1080x1920.mp4"
        
        if not white_path.exists():
            QMessageBox.warning(self, "File Not Found", "White MP4 not found. Please render first.")
            return
        
        # Ask where to save
        default_name = f"{self.current_project.project_dir.name}_white.mp4"
        save_path, _ = QFileDialog.getSaveFileName(
            self, "Export White MP4",
            str(Path.home() / default_name),
            "MP4 Video (*.mp4)"
        )
        
        if save_path:
            try:
                shutil.copy2(white_path, save_path)
                self._log(f"✓ Exported white MP4: {Path(save_path).name}")
                QMessageBox.information(self, "Exported", f"White MP4 exported to:\n{save_path}")
            except Exception as e:
                self._log(f"ERROR: Export failed: {e}")
                QMessageBox.critical(self, "Export Failed", f"Failed to export:\n{e}")
    
    def _export_alpha_video(self):
        """Export the alpha MOV (copy to user-chosen location)."""
        if not self.current_project:
            QMessageBox.information(self, "No Project", "No project created yet.")
            return
        
        renders_dir = self.current_project.get_renders_dir()
        alpha_path = renders_dir / "alpha_1080x1920.mov"
        
        if not alpha_path.exists():
            QMessageBox.warning(self, "File Not Found", "Alpha MOV not found. Please render first.")
            return
        
        # Ask where to save
        default_name = f"{self.current_project.project_dir.name}_alpha.mov"
        save_path, _ = QFileDialog.getSaveFileName(
            self, "Export Alpha MOV",
            str(Path.home() / default_name),
            "MOV Video (*.mov)"
        )
        
        if save_path:
            try:
                shutil.copy2(alpha_path, save_path)
                self._log(f"✓ Exported alpha MOV: {Path(save_path).name}")
                QMessageBox.information(self, "Exported", f"Alpha MOV exported to:\n{save_path}")
            except Exception as e:
                self._log(f"ERROR: Export failed: {e}")
                QMessageBox.critical(self, "Export Failed", f"Failed to export:\n{e}")
