"""Single video processing page with drag-drop and previews."""

import shutil
from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTextEdit, QProgressBar, QGroupBox,
    QComboBox, QDoubleSpinBox, QMessageBox, QCheckBox,
    QFileDialog, QScrollArea
)
from PySide6.QtCore import Qt, Slot

from ...core.models import AudioLengthBehavior, LongAudioMode
from ...core.settings_store import SettingsStore, SingleSettings, BatchSettings
from ...core.single_controller import SingleController
from ...core.replicate_client import ReplicateClient
from ...core.ffmpeg_mux import get_media_duration
from ..widgets import FolderSelector
from ..widgets.drop_zone import DropZone
from ..widgets.media_preview import ImagePreviewWidget, VideoPlayerWidget
from ..widgets.prompt_presets import PromptPresetsWidget


class SinglePage(QWidget):
    """Single video processing page."""
    
    def __init__(self, token_provider=None):
        super().__init__()
        
        # Token provider callback
        self.token_provider = token_provider or (lambda: "")
        
        # Settings store
        self.settings_store = SettingsStore()
        
        # State
        self.controller: Optional[SingleController] = None
        self.current_image: Optional[Path] = None
        self.current_audio: Optional[Path] = None
        
        # Default output folder
        self.default_output = Path.home() / "Movies" / "BatchVideoBuilder" / "Single"
        self.default_output.mkdir(parents=True, exist_ok=True)
        
        # Setup UI
        self._setup_ui()
        
        # Load saved settings
        self._load_settings()
    
    def _setup_ui(self):
        """Setup the user interface."""
        # Main layout with scroll area
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        
        central = QWidget()
        scroll_area.setWidget(central)
        
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.addWidget(scroll_area)
        
        main_layout = QVBoxLayout(central)
        main_layout.setSpacing(8)
        main_layout.setContentsMargins(10, 10, 10, 10)
        
        # === Title ===
        title_label = QLabel("Single Video Generation")
        title_font = title_label.font()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title_label.setFont(title_font)
        main_layout.addWidget(title_label)
        
        # === Input Drop Zones ===
        inputs_group = QGroupBox("Inputs")
        inputs_layout = QHBoxLayout()
        
        # Image drop zone
        image_zone_layout = QVBoxLayout()
        image_zone_layout.addWidget(QLabel("Image:"))
        self.image_drop_zone = DropZone(
            "Drop Image Here\nor click to browse",
            "Image Files (*.jpg *.jpeg *.png *.webp *.heic *.heif)"
        )
        self.image_drop_zone.file_dropped.connect(self._on_image_selected)
        image_zone_layout.addWidget(self.image_drop_zone)
        inputs_layout.addLayout(image_zone_layout)
        
        # Audio drop zone
        audio_zone_layout = QVBoxLayout()
        audio_zone_layout.addWidget(QLabel("Audio (optional):"))
        self.audio_drop_zone = DropZone(
            "Drop Audio Here\nor click to browse",
            "Audio Files (*.mp3 *.wav *.m4a *.aac *.flac)"
        )
        self.audio_drop_zone.file_dropped.connect(self._on_audio_selected)
        audio_zone_layout.addWidget(self.audio_drop_zone)
        inputs_layout.addLayout(audio_zone_layout)
        
        inputs_group.setLayout(inputs_layout)
        main_layout.addWidget(inputs_group)
        
        # === Output ===
        output_group = QGroupBox("Output")
        output_layout = QVBoxLayout()
        
        folder_layout = QHBoxLayout()
        self.output_folder_selector = FolderSelector("Output Folder:")
        self.output_folder_selector.set_folder(self.default_output)
        folder_layout.addWidget(self.output_folder_selector)
        output_layout.addLayout(folder_layout)
        
        buttons_layout = QHBoxLayout()
        self.open_output_btn = QPushButton("Open Output Folder")
        self.open_output_btn.clicked.connect(self._open_output_folder)
        buttons_layout.addWidget(self.open_output_btn)
        
        self.export_btn = QPushButton("Export/Save As...")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self._export_final_video)
        self.export_btn.setToolTip("Export final video to a custom location")
        buttons_layout.addWidget(self.export_btn)
        
        buttons_layout.addStretch()
        output_layout.addLayout(buttons_layout)
        
        output_group.setLayout(output_layout)
        main_layout.addWidget(output_group)
        
        # === Prompt ===
        prompt_group = QGroupBox("Prompt")
        prompt_layout = QVBoxLayout()
        
        self.prompt_edit = QTextEdit()
        self.prompt_edit.setPlaceholderText("Enter video prompt (e.g., 'A serene landscape with gentle movement')")
        self.prompt_edit.setMinimumHeight(50)
        self.prompt_edit.setMaximumHeight(80)
        prompt_layout.addWidget(self.prompt_edit)
        
        # Prompt presets
        self.prompt_presets = PromptPresetsWidget()
        self.prompt_presets.preset_selected.connect(self._on_preset_selected)
        self.prompt_presets.save_button.clicked.disconnect()
        self.prompt_presets.save_button.clicked.connect(self._save_current_prompt_as_preset)
        prompt_layout.addWidget(self.prompt_presets)
        
        prompt_group.setLayout(prompt_layout)
        main_layout.addWidget(prompt_group)
        
        # === Settings ===
        settings_group = QGroupBox("Settings")
        settings_layout = QVBoxLayout()
        
        # Audio length behavior
        audio_behavior_layout = QHBoxLayout()
        audio_behavior_layout.addWidget(QLabel("If audio shorter than video:"))
        self.audio_behavior_combo = QComboBox()
        self.audio_behavior_combo.addItem("Loop audio", AudioLengthBehavior.LOOP_AUDIO)
        self.audio_behavior_combo.addItem("Trim video to audio", AudioLengthBehavior.TRIM_VIDEO)
        audio_behavior_layout.addWidget(self.audio_behavior_combo)
        audio_behavior_layout.addStretch()
        settings_layout.addLayout(audio_behavior_layout)
        
        # Long audio handling
        self.loop_video_checkbox = QCheckBox("Handle long audio (> 10s)")
        self.loop_video_checkbox.setToolTip("Enable special handling for audio longer than video")
        self.loop_video_checkbox.toggled.connect(self._on_long_audio_toggled)
        settings_layout.addWidget(self.loop_video_checkbox)
        
        # Long audio mode
        long_audio_mode_layout = QHBoxLayout()
        long_audio_mode_layout.addSpacing(20)
        long_audio_mode_layout.addWidget(QLabel("Mode:"))
        
        self.long_audio_combo = QComboBox()
        self.long_audio_combo.addItem("Duplicate + Reverse", LongAudioMode.DUPLICATE_REVERSE)
        self.long_audio_combo.addItem("Double Generation", LongAudioMode.DOUBLE_GENERATION)
        self.long_audio_combo.setEnabled(False)
        self.long_audio_combo.setToolTip(
            "Duplicate+Reverse: Loop the original video\n"
            "Double Generation: Generate 2nd video from last frame of 1st"
        )
        long_audio_mode_layout.addWidget(self.long_audio_combo)
        long_audio_mode_layout.addStretch()
        settings_layout.addLayout(long_audio_mode_layout)
        
        # Cost override
        cost_override_layout = QHBoxLayout()
        cost_override_layout.addWidget(QLabel("Video cost override ($/video):"))
        self.video_cost_override = QDoubleSpinBox()
        self.video_cost_override.setRange(0, 100)
        self.video_cost_override.setDecimals(4)
        self.video_cost_override.setSingleStep(0.01)
        self.video_cost_override.setValue(0)
        self.video_cost_override.setSpecialValueText("(unknown)")
        cost_override_layout.addWidget(self.video_cost_override)
        cost_override_layout.addStretch()
        settings_layout.addLayout(cost_override_layout)
        
        # Apply to Batch button
        apply_layout = QHBoxLayout()
        self.apply_to_batch_btn = QPushButton("Apply Settings to Batch Mode")
        self.apply_to_batch_btn.setToolTip("Copy these settings to Batch mode")
        self.apply_to_batch_btn.clicked.connect(self._apply_to_batch)
        apply_layout.addWidget(self.apply_to_batch_btn)
        apply_layout.addStretch()
        settings_layout.addLayout(apply_layout)
        
        settings_group.setLayout(settings_layout)
        main_layout.addWidget(settings_group)
        
        # === Workflow Controls ===
        workflow_group = QGroupBox("Workflow")
        workflow_layout = QVBoxLayout()
        
        # Run All
        run_all_layout = QHBoxLayout()
        self.run_all_btn = QPushButton("Run All (Expand → Video → Mux)")
        self.run_all_btn.setMinimumHeight(40)
        self.run_all_btn.clicked.connect(self._run_all)
        self.run_all_btn.setEnabled(False)
        run_all_layout.addWidget(self.run_all_btn)
        workflow_layout.addLayout(run_all_layout)
        
        # Progress
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 3)
        self.progress_bar.setValue(0)
        workflow_layout.addWidget(self.progress_bar)
        
        self.status_label = QLabel("Ready. Select image and enter prompt to begin.")
        workflow_layout.addWidget(self.status_label)
        
        # Step-by-step controls
        step_layout = QHBoxLayout()
        
        self.expand_btn = QPushButton("1. Expand Image")
        self.expand_btn.clicked.connect(self._run_expand)
        self.expand_btn.setEnabled(False)
        step_layout.addWidget(self.expand_btn)
        
        self.generate_video_btn = QPushButton("2. Generate Video")
        self.generate_video_btn.clicked.connect(self._run_video)
        self.generate_video_btn.setEnabled(False)
        step_layout.addWidget(self.generate_video_btn)
        
        self.mux_btn = QPushButton("3. Mux Audio")
        self.mux_btn.clicked.connect(self._run_mux)
        self.mux_btn.setEnabled(False)
        step_layout.addWidget(self.mux_btn)
        
        workflow_layout.addLayout(step_layout)
        
        # Additional controls
        additional_layout = QHBoxLayout()
        
        self.regenerate_btn = QPushButton("Generate Again")
        self.regenerate_btn.setToolTip("Re-run video generation with a different prompt")
        self.regenerate_btn.clicked.connect(self._run_video)
        self.regenerate_btn.setEnabled(False)
        additional_layout.addWidget(self.regenerate_btn)
        
        self.reset_btn = QPushButton("Reset Session")
        self.reset_btn.clicked.connect(self._reset_session)
        additional_layout.addWidget(self.reset_btn)
        
        additional_layout.addStretch()
        workflow_layout.addLayout(additional_layout)
        
        workflow_group.setLayout(workflow_layout)
        main_layout.addWidget(workflow_group)
        
        # === Previews ===
        preview_group = QGroupBox("Previews")
        preview_layout = QVBoxLayout()
        
        # Image preview
        self.image_preview = ImagePreviewWidget()
        preview_layout.addWidget(self.image_preview)
        
        # Video player
        self.video_player = VideoPlayerWidget()
        preview_layout.addWidget(self.video_player)
        
        preview_group.setLayout(preview_layout)
        main_layout.addWidget(preview_group)
        
        # === Log ===
        log_group = QGroupBox("Log")
        log_layout = QVBoxLayout()
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMinimumHeight(80)
        self.log_text.setMaximumHeight(120)
        log_layout.addWidget(self.log_text)
        
        log_group.setLayout(log_layout)
        main_layout.addWidget(log_group)
    
    @Slot(Path)
    def _on_image_selected(self, image_path: Path):
        """Handle image selection."""
        self.current_image = image_path
        self._log(f"Image selected: {image_path.name}")
        self.image_preview.set_original_image(image_path)
        self._update_button_states()
    
    @Slot(Path)
    def _on_audio_selected(self, audio_path: Path):
        """Handle audio selection."""
        self.current_audio = audio_path
        duration = get_media_duration(audio_path)
        duration_str = f" ({duration:.1f}s)" if duration else ""
        self._log(f"Audio selected: {audio_path.name}{duration_str}")
        self._update_button_states()
    
    @Slot(str)
    def _on_preset_selected(self, preset_text: str):
        """Handle preset selection."""
        self.prompt_edit.setPlainText(preset_text)
    
    def _save_current_prompt_as_preset(self):
        """Save current prompt as a preset."""
        prompt_text = self.prompt_edit.toPlainText().strip()
        preset_name = self.prompt_presets.get_pending_preset_name()
        
        if not preset_name:
            self.prompt_presets._on_save_preset()
            preset_name = self.prompt_presets.get_pending_preset_name()
        
        if preset_name:
            self.prompt_presets.save_preset_with_text(preset_name, prompt_text)
    
    def _on_long_audio_toggled(self, checked: bool):
        """Handle long audio checkbox toggle."""
        self.long_audio_combo.setEnabled(checked)
    
    def _update_button_states(self):
        """Update button enabled states based on current state."""
        has_image = self.current_image is not None
        has_prompt = len(self.prompt_edit.toPlainText().strip()) > 0
        has_token = len(self.token_provider()) > 0
        has_audio = self.current_audio is not None
        
        # Initialize controller if needed
        if has_token and not self.controller:
            self._initialize_controller()
        
        # Run All: needs image, prompt, and token
        self.run_all_btn.setEnabled(has_image and has_prompt and has_token)
        
        # Expand: needs image and token
        self.expand_btn.setEnabled(has_image and has_token)
        
        # Generate Video: needs expanded image, prompt, and token
        has_expanded = self.controller and self.controller.session.expanded_image_path is not None if self.controller else False
        self.generate_video_btn.setEnabled(has_expanded and has_prompt and has_token)
        self.regenerate_btn.setEnabled(has_expanded and has_prompt and has_token)
        
        # Mux: needs raw video and audio
        has_raw_video = self.controller and self.controller.session.raw_video_path is not None if self.controller else False
        self.mux_btn.setEnabled(has_raw_video and has_audio and has_token)
        
        # Export: needs final video
        has_final_video = self.controller and self.controller.session.final_video_path is not None if self.controller else False
        self.export_btn.setEnabled(has_final_video)
    
    def _initialize_controller(self):
        """Initialize the single controller."""
        if self.controller:
            return
        
        token = self.token_provider()
        if not token:
            QMessageBox.warning(self, "No Token", "Please enter a Replicate API token.")
            return
        
        output_folder = self.output_folder_selector.get_folder()
        if not output_folder:
            output_folder = self.default_output
        
        try:
            client = ReplicateClient(token)
            self.controller = SingleController(client, output_folder)
            
            # Connect signals
            self.controller.stage_started.connect(self._on_stage_started)
            self.controller.stage_completed.connect(self._on_stage_completed)
            self.controller.stage_failed.connect(self._on_stage_failed)
            self.controller.log.connect(self._log)
            self.controller.progress_update.connect(self._on_progress_update)
            
            self._log("Controller initialized")
        except Exception as e:
            QMessageBox.critical(self, "Initialization Error", f"Failed to initialize controller:\n{str(e)}")
    
    def _run_all(self):
        """Run all stages sequentially."""
        if not self._validate_inputs():
            return
        
        self._save_settings()
        self._disable_controls()
        self.progress_bar.setValue(0)
        self.status_label.setText("Starting...")
        
        # Set image and audio
        self.controller.set_image(self.current_image)
        if self.current_audio:
            self.controller.set_audio(self.current_audio)
        
        # Start with expand stage
        self._run_expand()
    
    def _run_expand(self):
        """Run expand stage."""
        if not self._validate_inputs(require_prompt=False):
            return
        
        if not self.controller:
            self._initialize_controller()
        
        self._save_settings()
        self._disable_controls()
        
        self.controller.set_image(self.current_image)
        self.controller.run_expand()
    
    def _run_video(self):
        """Run video generation stage."""
        if not self._validate_inputs():
            return
        
        self._save_settings()
        self._disable_controls()
        
        prompt = self.prompt_edit.toPlainText().strip()
        self.controller.run_video(prompt, duration=10)
    
    def _run_mux(self):
        """Run mux stage."""
        if not self.controller or not self.current_audio:
            QMessageBox.warning(self, "Missing Requirements", "Audio file required for muxing.")
            return
        
        self._save_settings()
        self._disable_controls()
        
        # Set audio on controller (in case it wasn't set before)
        self.controller.set_audio(self.current_audio)
        
        loop_audio = self.audio_behavior_combo.currentData() == AudioLengthBehavior.LOOP_AUDIO
        trim_video = self.audio_behavior_combo.currentData() == AudioLengthBehavior.TRIM_VIDEO
        loop_video_for_long_audio = self.loop_video_checkbox.isChecked()
        long_audio_mode = self.long_audio_combo.currentData().value
        prompt = self.prompt_edit.toPlainText().strip()
        
        self.controller.run_mux(
            loop_audio,
            trim_video,
            loop_video_for_long_audio,
            long_audio_mode,
            prompt
        )
    
    def _reset_session(self):
        """Reset the session."""
        reply = QMessageBox.question(
            self,
            "Reset Session",
            "This will clear all progress. Continue?",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            if self.controller:
                self.controller.reset_session()
            
            # Clear UI
            self.image_drop_zone.clear()
            self.audio_drop_zone.clear()
            self.image_preview.clear()
            self.video_player.clear()
            self.current_image = None
            self.current_audio = None
            self.progress_bar.setValue(0)
            self.status_label.setText("Ready. Select image and enter prompt to begin.")
            self._update_button_states()
            self._log("Session reset")
    
    def _validate_inputs(self, require_prompt=True):
        """Validate inputs before running."""
        if not self.current_image:
            QMessageBox.warning(self, "No Image", "Please select an image first.")
            return False
        
        if require_prompt and not self.prompt_edit.toPlainText().strip():
            QMessageBox.warning(self, "No Prompt", "Please enter a prompt.")
            return False
        
        token = self.token_provider()
        if not token:
            QMessageBox.warning(self, "No Token", "Please enter a Replicate API token.")
            return False
        
        return True
    
    def _disable_controls(self):
        """Disable controls during processing."""
        self.run_all_btn.setEnabled(False)
        self.expand_btn.setEnabled(False)
        self.generate_video_btn.setEnabled(False)
        self.mux_btn.setEnabled(False)
        self.regenerate_btn.setEnabled(False)
    
    @Slot(str)
    def _on_stage_started(self, stage: str):
        """Handle stage started."""
        self.status_label.setText(f"Running: {stage}...")
        self._log(f"Stage started: {stage}")
    
    @Slot(str, dict)
    def _on_stage_completed(self, stage: str, outputs: dict):
        """Handle stage completed."""
        self._log(f"Stage completed: {stage}")
        
        if stage == "expand":
            self.progress_bar.setValue(1)
            expanded_path = outputs.get('expanded_path')
            if expanded_path:
                self.image_preview.set_expanded_image(expanded_path)
            
            # Auto-continue if running all
            if self.run_all_btn.isEnabled() == False:  # Was disabled by Run All
                self._run_video()
            else:
                self.status_label.setText("Expand complete. Generate video next.")
                self._update_button_states()
        
        elif stage == "video":
            self.progress_bar.setValue(2)
            video_path = outputs.get('video_path')
            if video_path:
                self.video_player.set_raw_video(video_path)
            
            # Auto-continue if running all and have audio
            if self.run_all_btn.isEnabled() == False and self.current_audio:
                self._run_mux()
            else:
                if self.current_audio:
                    self.status_label.setText("Video complete. Mux audio next.")
                else:
                    self.status_label.setText("Video complete. Add audio to mux.")
                self._update_button_states()
        
        elif stage == "mux":
            self.progress_bar.setValue(3)
            final_path = outputs.get('final_path')
            if final_path:
                self.video_player.set_final_video(final_path)
            
            self.status_label.setText("All stages complete!")
            self._update_button_states()
            
            QMessageBox.information(
                self,
                "Success",
                f"Video generation complete!\n\nFinal video: {final_path.name}"
            )
    
    @Slot(str, str)
    def _on_stage_failed(self, stage: str, error: str):
        """Handle stage failed."""
        self._log(f"Stage failed: {stage} - {error}")
        self.status_label.setText(f"Failed: {stage}")
        self._update_button_states()
        
        QMessageBox.critical(
            self,
            "Stage Failed",
            f"Stage '{stage}' failed:\n\n{error}"
        )
    
    @Slot(str, str)
    def _on_progress_update(self, stage: str, message: str):
        """Handle progress update."""
        self.status_label.setText(f"{stage}: {message}")
    
    def _open_output_folder(self):
        """Open the output folder."""
        output_folder = self.output_folder_selector.get_folder()
        if output_folder and output_folder.exists():
            import subprocess
            subprocess.run(["open", str(output_folder)])
    
    def _export_final_video(self):
        """Export final video to custom location."""
        if not self.controller or not self.controller.session.final_video_path:
            return
        
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Video",
            str(Path.home() / "Desktop" / "video.mp4"),
            "Video Files (*.mp4)"
        )
        
        if file_path:
            try:
                shutil.copy2(self.controller.session.final_video_path, file_path)
                QMessageBox.information(
                    self,
                    "Export Complete",
                    f"Video exported successfully!\n\n{Path(file_path).name}"
                )
                self._log(f"Video exported to: {file_path}")
            except Exception as e:
                QMessageBox.critical(
                    self,
                    "Export Failed",
                    f"Failed to export video:\n{str(e)}"
                )
    
    def _apply_to_batch(self):
        """Apply current settings to Batch mode."""
        # Get parent window to access batch page
        parent = self.parent()
        while parent and not hasattr(parent, 'batch_page'):
            parent = parent.parent()
        
        if parent and hasattr(parent, 'batch_page'):
            settings = self._get_current_settings()
            parent.batch_page.apply_settings_from_single(settings)
        else:
            QMessageBox.warning(
                self,
                "Not Available",
                "Batch page not accessible."
            )
    
    def _get_current_settings(self) -> SingleSettings:
        """Get current settings as SingleSettings object."""
        return SingleSettings(
            prompt=self.prompt_edit.toPlainText(),
            audio_length_behavior=self.audio_behavior_combo.currentData().value,
            loop_video_for_long_audio=self.loop_video_checkbox.isChecked(),
            long_audio_mode=self.long_audio_combo.currentData().value,
            video_cost_override=self.video_cost_override.value() if self.video_cost_override.value() > 0 else None,
            output_folder=str(self.output_folder_selector.get_folder()) if self.output_folder_selector.get_folder() else ""
        )
    
    def _load_settings(self):
        """Load saved settings."""
        settings = self.settings_store.get_single_settings()
        
        # Apply settings
        self.prompt_edit.setPlainText(settings.prompt)
        
        # Audio behavior
        for i in range(self.audio_behavior_combo.count()):
            if self.audio_behavior_combo.itemData(i).value == settings.audio_length_behavior:
                self.audio_behavior_combo.setCurrentIndex(i)
                break
        
        # Long audio settings
        self.loop_video_checkbox.setChecked(settings.loop_video_for_long_audio)
        for i in range(self.long_audio_combo.count()):
            if self.long_audio_combo.itemData(i).value == settings.long_audio_mode:
                self.long_audio_combo.setCurrentIndex(i)
                break
        
        # Cost override
        if settings.video_cost_override:
            self.video_cost_override.setValue(settings.video_cost_override)
        
        # Output folder
        if settings.output_folder:
            self.output_folder_selector.set_folder(Path(settings.output_folder))
    
    def _save_settings(self):
        """Save current settings."""
        settings = self._get_current_settings()
        self.settings_store.save_single_settings(settings)
    
    def _log(self, message: str):
        """Add a message to the log panel."""
        self.log_text.append(message)
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )

