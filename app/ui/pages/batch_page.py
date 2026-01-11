"""Batch processing page (converted from original main_window)."""

import json
from pathlib import Path
from datetime import datetime
from typing import Optional, List

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTextEdit, QTableWidget, QTableWidgetItem,
    QProgressBar, QGroupBox, QRadioButton, QButtonGroup,
    QComboBox, QDoubleSpinBox, QMessageBox, QLineEdit, QScrollArea, QCheckBox,
    QFileDialog
)
from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QColor

from ...core.models import (
    JobItem, JobConfig, JobStatus, AudioMode, AudioLengthBehavior, LongAudioMode,
    EXPAND_MODEL, VIDEO_MODEL
)
from ...core.file_utils import (
    scan_images, scan_audios, assign_audios_random,
    get_output_paths, ensure_dir
)
from ...core.scheduler import BatchScheduler
from ...core.logger import DualLogger
from ...core.cost import format_cost_estimate
from ...core.ffmpeg_mux import check_ffmpeg_installed
from ...core.settings_store import SettingsStore, BatchSettings
from ..widgets import FolderSelector, FileSelector, CollapsibleSection, LabeledSlider
from ..widgets.prompt_presets import PromptPresetsWidget


class BatchPage(QWidget):
    """Batch processing page."""
    
    def __init__(self, token_provider=None):
        super().__init__()
        
        # Token provider callback (function that returns token string)
        self.token_provider = token_provider or (lambda: "")
        
        # State
        self.images: List[Path] = []
        self.audios: List[Path] = []
        self.job_items: List[JobItem] = []
        self.scheduler: Optional[BatchScheduler] = None
        self.logger: Optional[DualLogger] = None
        self.output_paths: Optional[dict] = None
        self.config: Optional[JobConfig] = None
        self.zoom_level: float = 1.0
        
        # Settings store
        self.settings_store = SettingsStore()
        
        # Setup UI
        self._setup_ui()
        
        # Load saved settings
        self._load_settings()
    
    def _setup_ui(self):
        """Setup the user interface."""
        # Use a scroll area for the main content
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        
        central = QWidget()
        scroll_area.setWidget(central)
        
        # Main layout of BatchPage is just the scroll area
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.addWidget(scroll_area)
        
        main_layout = QVBoxLayout(central)
        main_layout.setSpacing(5)
        main_layout.setContentsMargins(10, 10, 10, 10)
        
        # === Zoom Controls ===
        zoom_layout = QHBoxLayout()
        zoom_layout.addWidget(QLabel("Zoom:"))
        
        self.zoom_out_btn = QPushButton("−")
        self.zoom_out_btn.setMaximumWidth(30)
        self.zoom_out_btn.setToolTip("Zoom out (smaller)")
        self.zoom_out_btn.clicked.connect(self._zoom_out)
        zoom_layout.addWidget(self.zoom_out_btn)
        
        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(50)
        self.zoom_label.setAlignment(Qt.AlignCenter)
        zoom_layout.addWidget(self.zoom_label)
        
        self.zoom_in_btn = QPushButton("+")
        self.zoom_in_btn.setMaximumWidth(30)
        self.zoom_in_btn.setToolTip("Zoom in (larger)")
        self.zoom_in_btn.clicked.connect(self._zoom_in)
        zoom_layout.addWidget(self.zoom_in_btn)
        
        self.zoom_reset_btn = QPushButton("Reset")
        self.zoom_reset_btn.setMaximumWidth(60)
        self.zoom_reset_btn.setToolTip("Reset to 100%")
        self.zoom_reset_btn.clicked.connect(self._zoom_reset)
        zoom_layout.addWidget(self.zoom_reset_btn)
        
        zoom_layout.addStretch()
        main_layout.addLayout(zoom_layout)
        
        # === Input Folders Section ===
        folders_group = QGroupBox("Input/Output Folders")
        folders_layout = QVBoxLayout()
        folders_layout.setSpacing(5)
        
        self.images_folder = FolderSelector("Images Folder:")
        self.images_folder.folder_changed.connect(self._on_images_folder_changed)
        folders_layout.addWidget(self.images_folder)
        
        self.audios_folder = FolderSelector("Audios Folder:")
        self.audios_folder.folder_changed.connect(self._on_audios_folder_changed)
        folders_layout.addWidget(self.audios_folder)
        
        self.output_folder = FolderSelector("Output Folder:")
        self.output_folder.folder_changed.connect(self._on_output_folder_changed)
        folders_layout.addWidget(self.output_folder)
        
        # Folder status
        self.folder_status_label = QLabel("Select folders to begin")
        folders_layout.addWidget(self.folder_status_label)
        
        folders_group.setLayout(folders_layout)
        main_layout.addWidget(folders_group)
        
        # === Prompt Section ===
        prompt_group = QGroupBox("Prompt")
        prompt_layout = QVBoxLayout()
        
        self.prompt_edit = QTextEdit()
        self.prompt_edit.setPlaceholderText("Enter video prompt (e.g., 'A serene landscape with gentle movement')")
        self.prompt_edit.setMinimumHeight(50)
        self.prompt_edit.setMaximumHeight(80)
        self.prompt_edit.textChanged.connect(self._update_run_button_state)
        prompt_layout.addWidget(self.prompt_edit)
        
        # Prompt presets widget
        self.prompt_presets = PromptPresetsWidget()
        self.prompt_presets.preset_selected.connect(self._on_preset_selected)
        # Connect save button to prompt text
        self.prompt_presets.save_button.clicked.disconnect()  # Disconnect default
        self.prompt_presets.save_button.clicked.connect(self._save_current_prompt_as_preset)
        prompt_layout.addWidget(self.prompt_presets)
        
        prompt_group.setLayout(prompt_layout)
        main_layout.addWidget(prompt_group)
        
        # === Settings Section ===
        settings_group = QGroupBox("Settings")
        settings_layout = QVBoxLayout()
        settings_layout.setSpacing(5)
        
        # Fixed settings (always visible)
        fixed_layout = QHBoxLayout()
        fixed_layout.addWidget(QLabel("Target aspect: 9:16 (fixed)"))
        fixed_layout.addSpacing(20)
        fixed_layout.addWidget(QLabel("Video length: 10s (fixed)"))
        fixed_layout.addStretch()
        settings_layout.addLayout(fixed_layout)
        
        # Basic audio settings (always visible)
        basic_audio_layout = QHBoxLayout()
        self.audio_random_radio = QRadioButton("Random audio assignment")
        self.audio_random_radio.setChecked(True)
        basic_audio_layout.addWidget(self.audio_random_radio)
        basic_audio_layout.addStretch()
        settings_layout.addLayout(basic_audio_layout)
        
        # Collapsible: Audio Settings
        audio_settings_section = CollapsibleSection("Audio Settings ▾")
        
        audio_mode_group_widget = QWidget()
        audio_mode_group_layout = QVBoxLayout(audio_mode_group_widget)
        audio_mode_group_layout.setContentsMargins(20, 5, 5, 5)
        
        self.audio_mode_group = QButtonGroup()
        self.audio_mode_group.addButton(self.audio_random_radio, 0)
        
        # Audio length behavior
        audio_behavior_layout = QHBoxLayout()
        audio_behavior_layout.addWidget(QLabel("If audio shorter than video:"))
        self.audio_behavior_combo = QComboBox()
        self.audio_behavior_combo.addItem("Loop audio", AudioLengthBehavior.LOOP_AUDIO)
        self.audio_behavior_combo.addItem("Trim video to audio", AudioLengthBehavior.TRIM_VIDEO)
        audio_behavior_layout.addWidget(self.audio_behavior_combo)
        audio_behavior_layout.addStretch()
        audio_mode_group_layout.addLayout(audio_behavior_layout)
        
        # Single audio option
        single_audio_layout = QHBoxLayout()
        self.audio_single_radio = QRadioButton("Single audio for all:")
        self.audio_mode_group.addButton(self.audio_single_radio, 1)
        single_audio_layout.addWidget(self.audio_single_radio)
        
        self.single_audio_selector = FileSelector(
            "",
            "Audio Files (*.mp3 *.wav *.m4a *.aac *.flac)"
        )
        self.single_audio_selector.setEnabled(False)
        single_audio_layout.addWidget(self.single_audio_selector, 1)
        audio_mode_group_layout.addLayout(single_audio_layout)
        
        self.audio_single_radio.toggled.connect(
            lambda checked: self.single_audio_selector.setEnabled(checked)
        )
        
        # Loop video for long audio
        self.loop_video_checkbox = QCheckBox("Enable long audio handling (audio > 10s)")
        self.loop_video_checkbox.setToolTip(
            "Enable special handling for audio longer than 10 seconds"
        )
        self.loop_video_checkbox.toggled.connect(self._on_long_audio_toggled)
        audio_mode_group_layout.addWidget(self.loop_video_checkbox)
        
        # Long audio mode selection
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
        audio_mode_group_layout.addLayout(long_audio_mode_layout)
        
        audio_settings_section.add_widget(audio_mode_group_widget)
        settings_layout.addWidget(audio_settings_section)
        
        # Collapsible: Output Settings
        output_settings_section = CollapsibleSection("Output Settings ▾")
        
        output_group_widget = QWidget()
        output_group_layout = QVBoxLayout(output_group_widget)
        output_group_layout.setContentsMargins(20, 5, 5, 5)
        
        self.simple_output_checkbox = QCheckBox("Simple output (final videos only)")
        self.simple_output_checkbox.setToolTip(
            "Output final videos directly to output folder without subfolders"
        )
        output_group_layout.addWidget(self.simple_output_checkbox)
        
        output_settings_section.add_widget(output_group_widget)
        settings_layout.addWidget(output_settings_section)
        
        settings_group.setLayout(settings_layout)
        main_layout.addWidget(settings_group)
        
        # === Cost Estimation ===
        cost_group = QGroupBox("Cost Estimate")
        cost_layout = QVBoxLayout()
        
        self.cost_label = QLabel("Select images to see estimate")
        self.cost_label.setWordWrap(True)
        cost_layout.addWidget(self.cost_label)
        
        cost_group.setLayout(cost_layout)
        main_layout.addWidget(cost_group)
        
        # === Advanced Section (Collapsible) ===
        self.advanced_section = CollapsibleSection("Advanced")
        
        # Concurrency controls
        concurrency_group = QGroupBox("Concurrency")
        concurrency_layout = QVBoxLayout()
        
        self.expand_concurrency = LabeledSlider("Expand concurrency:", 1, 5, 2)
        concurrency_layout.addWidget(self.expand_concurrency)
        
        self.video_concurrency = LabeledSlider("Video concurrency:", 1, 3, 1)
        concurrency_layout.addWidget(self.video_concurrency)
        
        self.mux_concurrency = LabeledSlider("Mux concurrency:", 1, 5, 2)
        concurrency_layout.addWidget(self.mux_concurrency)
        
        concurrency_group.setLayout(concurrency_layout)
        self.advanced_section.add_widget(concurrency_group)
        
        # Cost override
        cost_override_group = QGroupBox("Video Cost Override")
        cost_override_layout = QHBoxLayout()
        cost_override_layout.addWidget(QLabel("Assume $ per video (Hailuo):"))
        
        self.video_cost_override = QDoubleSpinBox()
        self.video_cost_override.setRange(0, 100)
        self.video_cost_override.setDecimals(4)
        self.video_cost_override.setSingleStep(0.01)
        self.video_cost_override.setValue(0)
        self.video_cost_override.setSpecialValueText("(unknown)")
        self.video_cost_override.valueChanged.connect(self._update_cost_estimate)
        cost_override_layout.addWidget(self.video_cost_override)
        cost_override_layout.addStretch()
        
        cost_override_group.setLayout(cost_override_layout)
        self.advanced_section.add_widget(cost_override_group)
        
        # Model selection (disabled for MVP)
        models_group = QGroupBox("Model Selection (MVP: locked)")
        models_layout = QVBoxLayout()
        
        expand_model_layout = QHBoxLayout()
        expand_model_layout.addWidget(QLabel("Image expand model:"))
        self.expand_model_combo = QComboBox()
        self.expand_model_combo.addItem(EXPAND_MODEL.name, EXPAND_MODEL.slug)
        self.expand_model_combo.setEnabled(False)
        expand_model_layout.addWidget(self.expand_model_combo)
        expand_model_layout.addStretch()
        models_layout.addLayout(expand_model_layout)
        
        video_model_layout = QHBoxLayout()
        video_model_layout.addWidget(QLabel("Video model:"))
        self.video_model_combo = QComboBox()
        self.video_model_combo.addItem(VIDEO_MODEL.name, VIDEO_MODEL.slug)
        self.video_model_combo.setEnabled(False)
        video_model_layout.addWidget(self.video_model_combo)
        video_model_layout.addStretch()
        models_layout.addLayout(video_model_layout)
        
        models_group.setLayout(models_layout)
        self.advanced_section.add_widget(models_group)
        
        main_layout.addWidget(self.advanced_section)
        
        # === Run Controls ===
        controls_layout = QHBoxLayout()
        
        self.run_btn = QPushButton("Run Batch")
        self.run_btn.clicked.connect(self._run_batch)
        self.run_btn.setEnabled(False)
        controls_layout.addWidget(self.run_btn)
        
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self._cancel_batch)
        self.cancel_btn.setEnabled(False)
        controls_layout.addWidget(self.cancel_btn)
        
        self.retry_btn = QPushButton("Retry Failed")
        self.retry_btn.clicked.connect(self._retry_failed)
        self.retry_btn.setEnabled(False)
        controls_layout.addWidget(self.retry_btn)
        
        self.open_output_btn = QPushButton("Open Output Folder")
        self.open_output_btn.clicked.connect(self._open_output_folder)
        self.open_output_btn.setEnabled(False)
        controls_layout.addWidget(self.open_output_btn)
        
        controls_layout.addStretch()
        
        # Project save/load buttons
        self.save_project_btn = QPushButton("Save Project")
        self.save_project_btn.clicked.connect(self._save_project)
        controls_layout.addWidget(self.save_project_btn)
        
        self.load_project_btn = QPushButton("Load Project")
        self.load_project_btn.clicked.connect(self._load_project)
        controls_layout.addWidget(self.load_project_btn)
        
        main_layout.addLayout(controls_layout)
        
        # === Progress Section ===
        progress_group = QGroupBox("Progress")
        progress_layout = QVBoxLayout()
        
        # Overall progress
        self.overall_progress = QProgressBar()
        progress_layout.addWidget(self.overall_progress)
        
        # Stage progress
        stage_layout = QHBoxLayout()
        
        self.expand_progress_label = QLabel("Expand: 0/0")
        stage_layout.addWidget(self.expand_progress_label)
        
        self.video_progress_label = QLabel("Video: 0/0")
        stage_layout.addWidget(self.video_progress_label)
        
        self.mux_progress_label = QLabel("Mux: 0/0")
        stage_layout.addWidget(self.mux_progress_label)
        
        stage_layout.addStretch()
        progress_layout.addLayout(stage_layout)
        
        progress_group.setLayout(progress_layout)
        main_layout.addWidget(progress_group)
        
        # === Items Table ===
        table_group = QGroupBox("Items")
        table_layout = QVBoxLayout()
        
        self.items_table = QTableWidget()
        self.items_table.setColumnCount(5)
        self.items_table.setHorizontalHeaderLabels([
            "Filename", "Expand", "Video", "Mux", "Notes"
        ])
        self.items_table.setAlternatingRowColors(True)
        self.items_table.setMinimumHeight(120)
        table_layout.addWidget(self.items_table)
        
        table_group.setLayout(table_layout)
        main_layout.addWidget(table_group)
        
        # === Log Panel ===
        log_group = QGroupBox("Log")
        log_layout = QVBoxLayout()
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMinimumHeight(80)
        self.log_text.setMaximumHeight(120)
        log_layout.addWidget(self.log_text)
        
        log_group.setLayout(log_layout)
        main_layout.addWidget(log_group)
    
    def _save_current_prompt_as_preset(self):
        """Save current prompt as a preset."""
        prompt_text = self.prompt_edit.toPlainText().strip()
        preset_name = self.prompt_presets.get_pending_preset_name()
        
        if not preset_name:
            # Trigger the input dialog
            self.prompt_presets._on_save_preset()
            preset_name = self.prompt_presets.get_pending_preset_name()
        
        if preset_name:
            self.prompt_presets.save_preset_with_text(preset_name, prompt_text)
    
    @Slot(str)
    def _on_preset_selected(self, preset_text: str):
        """Handle preset selection."""
        self.prompt_edit.setPlainText(preset_text)
    
    @Slot(object)
    def _on_images_folder_changed(self, folder: Optional[Path]):
        """Handle images folder selection."""
        if folder:
            self.images = scan_images(folder)
            self._log(f"Found {len(self.images)} images in {folder}")
        else:
            self.images = []
        
        self._update_folder_status()
        self._update_cost_estimate()
        self._update_run_button_state()
    
    @Slot(object)
    def _on_audios_folder_changed(self, folder: Optional[Path]):
        """Handle audios folder selection."""
        if folder:
            self.audios = scan_audios(folder)
            self._log(f"Found {len(self.audios)} audios in {folder}")
        else:
            self.audios = []
        
        self._update_folder_status()
        self._update_run_button_state()
    
    @Slot(object)
    def _on_output_folder_changed(self, folder: Optional[Path]):
        """Handle output folder selection."""
        self._update_run_button_state()
        if folder:
            self.open_output_btn.setEnabled(True)
    
    def _update_folder_status(self):
        """Update the folder status label."""
        parts = []
        
        if self.images:
            parts.append(f"{len(self.images)} images")
        else:
            parts.append("0 images")
        
        if self.audios:
            parts.append(f"{len(self.audios)} audios")
        else:
            parts.append("0 audios")
        
        self.folder_status_label.setText(" | ".join(parts))
    
    def _update_cost_estimate(self):
        """Update the cost estimation display."""
        num_images = len(self.images)
        
        if num_images == 0:
            self.cost_label.setText("Select images to see cost estimate")
            return
        
        video_cost_override = self.video_cost_override.value()
        if video_cost_override == 0:
            video_cost_override = None
        
        estimate = format_cost_estimate(num_images, num_images, video_cost_override)
        self.cost_label.setText(estimate)
    
    def _update_run_button_state(self):
        """Update whether the Run button should be enabled."""
        has_images = len(self.images) > 0
        has_output = self.output_folder.get_folder() is not None
        has_token = len(self.token_provider()) > 0
        has_prompt = len(self.prompt_edit.toPlainText().strip()) > 0
        
        is_ready = has_images and has_output and has_token and has_prompt
        self.run_btn.setEnabled(is_ready and self.scheduler is None)
    
    def _run_batch(self):
        """Start batch processing."""
        # Validate inputs
        if not self.images:
            QMessageBox.warning(self, "No Images", "Please select an images folder first.")
            return
        
        output_folder = self.output_folder.get_folder()
        if not output_folder:
            QMessageBox.warning(self, "No Output", "Please select an output folder.")
            return
        
        token = self.token_provider()
        if not token:
            QMessageBox.warning(self, "No Token", "Please enter a Replicate API token.")
            return
        
        prompt = self.prompt_edit.toPlainText().strip()
        if not prompt:
            QMessageBox.warning(self, "No Prompt", "Please enter a video generation prompt.")
            return
        
        # Warn if no audios
        if not self.audios and self.audio_random_radio.isChecked():
            reply = QMessageBox.question(
                self,
                "No Audio Files",
                "No audio files found. Videos will be generated without audio.\n\nContinue?",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply != QMessageBox.Yes:
                return
        
        # Build config
        audio_mode = AudioMode.RANDOM_ONE_TO_ONE if self.audio_random_radio.isChecked() else AudioMode.SINGLE_FOR_ALL
        audio_behavior = self.audio_behavior_combo.currentData()
        
        single_audio = None
        if audio_mode == AudioMode.SINGLE_FOR_ALL:
            single_audio = self.single_audio_selector.get_file()
            if not single_audio:
                QMessageBox.warning(self, "No Single Audio", "Please select a single audio file.")
                return
        
        video_cost_override = self.video_cost_override.value() if self.video_cost_override.value() > 0 else None
        
        self.config = JobConfig(
            images_folder=self.images_folder.get_folder(),
            audios_folder=self.audios_folder.get_folder(),
            output_folder=output_folder,
            replicate_token=token,
            prompt=prompt,
            audio_mode=audio_mode,
            single_audio_path=single_audio,
            audio_length_behavior=audio_behavior,
            loop_video_for_long_audio=self.loop_video_checkbox.isChecked(),
            long_audio_mode=self.long_audio_combo.currentData(),
            simple_output=self.simple_output_checkbox.isChecked(),
            expand_concurrency=self.expand_concurrency.value(),
            video_concurrency=self.video_concurrency.value(),
            mux_concurrency=self.mux_concurrency.value(),
            video_cost_override=video_cost_override
        )
        
        # Setup output paths
        self.output_paths = get_output_paths(
            output_folder, 
            self.config.job_id,
            self.config.simple_output
        )
        for path in self.output_paths.values():
            ensure_dir(path)
        
        # Setup logger
        log_file = self.output_paths['run_logs'] / f"run_{self.config.job_id}.log"
        self.logger = DualLogger(log_file, self._log)
        
        # Assign audios to images
        if audio_mode == AudioMode.RANDOM_ONE_TO_ONE:
            audio_assignments = assign_audios_random(len(self.images), self.audios, None)
        else:
            audio_assignments = [single_audio] * len(self.images)
        
        # Create job items
        self.job_items = []
        for img_path, audio_path in zip(self.images, audio_assignments):
            item = JobItem(image_path=img_path, assigned_audio_path=audio_path)
            self.job_items.append(item)
        
        # Populate table
        self._populate_items_table()
        
        # Create scheduler
        self.scheduler = BatchScheduler(
            self.job_items,
            self.config,
            self.logger,
            self.output_paths
        )
        
        # Connect signals
        self.scheduler.job_started.connect(self._on_job_started)
        self.scheduler.job_completed.connect(self._on_job_completed)
        self.scheduler.item_updated.connect(self._on_item_updated)
        self.scheduler.stage_progress_updated.connect(self._on_stage_progress)
        
        # Start
        self.scheduler.start()
        
        # Update UI state
        self.run_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.retry_btn.setEnabled(False)
        
        # Save settings
        self._save_settings()
    
    def _populate_items_table(self):
        """Populate the items table with job items."""
        self.items_table.setRowCount(len(self.job_items))
        
        for i, item in enumerate(self.job_items):
            # Filename
            self.items_table.setItem(i, 0, QTableWidgetItem(item.get_base_name()))
            
            # Status columns (will be updated)
            self.items_table.setItem(i, 1, QTableWidgetItem("Queued"))
            self.items_table.setItem(i, 2, QTableWidgetItem("Queued"))
            self.items_table.setItem(i, 3, QTableWidgetItem("Queued"))
            
            # Notes
            audio_note = f"Audio: {item.assigned_audio_path.name}" if item.assigned_audio_path else "No audio"
            self.items_table.setItem(i, 4, QTableWidgetItem(audio_note))
        
        self.items_table.resizeColumnsToContents()
    
    @Slot()
    def _on_job_started(self):
        """Handle job started."""
        self._log("=== Batch job started ===")
    
    @Slot()
    def _on_job_completed(self):
        """Handle job completed."""
        self._log("=== Batch job completed ===")
        
        # Count results
        succeeded = sum(1 for item in self.job_items if item.is_complete() and not item.has_failed())
        failed = sum(1 for item in self.job_items if item.has_failed())
        
        self._log(f"Results: {succeeded} succeeded, {failed} failed")
        
        # Save job manifest
        self._save_job_manifest()
        
        # Update UI
        self.run_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.retry_btn.setEnabled(failed > 0)
        
        # Show completion message
        QMessageBox.information(
            self,
            "Job Complete",
            f"Batch processing complete!\n\nSucceeded: {succeeded}\nFailed: {failed}"
        )
    
    @Slot(int)
    def _on_item_updated(self, item_index: int):
        """Handle item status update."""
        if item_index >= len(self.job_items):
            return
        
        item = self.job_items[item_index]
        
        # Update table cells
        self._update_table_cell(item_index, 1, item.expand_status, item.expand_error)
        self._update_table_cell(item_index, 2, item.video_status, item.video_error)
        self._update_table_cell(item_index, 3, item.mux_status, item.mux_error)
        
        # Update overall progress
        self._update_overall_progress()
    
    def _update_table_cell(self, row: int, col: int, status: JobStatus, error: Optional[str]):
        """Update a table cell with status."""
        cell = self.items_table.item(row, col)
        if not cell:
            return
        
        cell.setText(status.value.capitalize())
        
        # Color code by status
        if status == JobStatus.DONE:
            cell.setBackground(QColor(200, 255, 200))  # Light green
        elif status == JobStatus.FAILED:
            cell.setBackground(QColor(255, 200, 200))  # Light red
            if error:
                cell.setToolTip(error)
        elif status == JobStatus.RUNNING:
            cell.setBackground(QColor(255, 255, 200))  # Light yellow
        elif status == JobStatus.SKIPPED:
            cell.setBackground(QColor(220, 220, 220))  # Light gray
        else:
            cell.setBackground(QColor(255, 255, 255))  # White
    
    @Slot(str, int, int)
    def _on_stage_progress(self, stage: str, done: int, total: int):
        """Handle stage progress update."""
        label_map = {
            "expand": self.expand_progress_label,
            "video": self.video_progress_label,
            "mux": self.mux_progress_label
        }
        
        label = label_map.get(stage)
        if label:
            label.setText(f"{stage.capitalize()}: {done}/{total}")
        
        self._update_overall_progress()
    
    def _update_overall_progress(self):
        """Update overall progress bar."""
        if not self.job_items:
            self.overall_progress.setValue(0)
            return
        
        total_stages = len(self.job_items) * 3  # 3 stages per item
        completed_stages = 0
        
        for item in self.job_items:
            if item.expand_status in [JobStatus.DONE, JobStatus.FAILED, JobStatus.SKIPPED]:
                completed_stages += 1
            if item.video_status in [JobStatus.DONE, JobStatus.FAILED, JobStatus.SKIPPED]:
                completed_stages += 1
            if item.mux_status in [JobStatus.DONE, JobStatus.FAILED, JobStatus.SKIPPED]:
                completed_stages += 1
        
        percentage = int((completed_stages / total_stages) * 100) if total_stages > 0 else 0
        self.overall_progress.setValue(percentage)
    
    def _cancel_batch(self):
        """Cancel the current batch."""
        if self.scheduler:
            self.scheduler.cancel()
            self._log("Cancelling job...")
            self.cancel_btn.setEnabled(False)
    
    def _retry_failed(self):
        """Retry failed items."""
        if self.scheduler:
            self.scheduler.retry_failed()
            self.cancel_btn.setEnabled(True)
            self.retry_btn.setEnabled(False)
    
    def _open_output_folder(self):
        """Open the output folder in Finder."""
        output_folder = self.output_folder.get_folder()
        if output_folder and output_folder.exists():
            import subprocess
            subprocess.run(["open", str(output_folder)])
    
    def _save_job_manifest(self):
        """Save job manifest to JSON."""
        if not self.output_paths or not self.config:
            return
        
        try:
            manifest_path = self.output_paths['run_logs'] / f"run_{self.config.job_id}.json"
            
            manifest = {
                'config': self.config.to_dict(),
                'items': [item.to_dict() for item in self.job_items],
                'completed_at': datetime.now().isoformat()
            }
            
            with open(manifest_path, 'w') as f:
                json.dump(manifest, f, indent=2)
            
            self._log(f"Job manifest saved: {manifest_path.name}")
            
        except Exception as e:
            self._log(f"Warning: Could not save manifest: {e}")
    
    def _log(self, message: str):
        """Add a message to the log panel."""
        self.log_text.append(message)
        # Auto-scroll to bottom
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )
    
    def _zoom_in(self):
        """Zoom in (increase UI size)."""
        self.zoom_level = min(1.5, self.zoom_level + 0.1)
        self._apply_zoom()
    
    def _zoom_out(self):
        """Zoom out (decrease UI size)."""
        self.zoom_level = max(0.6, self.zoom_level - 0.1)
        self._apply_zoom()
    
    def _zoom_reset(self):
        """Reset zoom to 100%."""
        self.zoom_level = 1.0
        self._apply_zoom()
    
    def _on_long_audio_toggled(self, checked: bool):
        """Handle long audio checkbox toggle."""
        self.long_audio_combo.setEnabled(checked)
    
    def _apply_zoom(self):
        """Apply the current zoom level to the UI."""
        self.zoom_label.setText(f"{int(self.zoom_level * 100)}%")
        font = self.font()
        base_size = 12
        font.setPointSize(int(base_size * self.zoom_level))
        self.setFont(font)
    
    def _save_project(self):
        """Save current project settings to a .bvb file."""
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Project",
            "",
            "Batch Video Builder Project (*.bvb);;All Files (*)"
        )
        
        if not file_path:
            return
        
        if not file_path.endswith('.bvb'):
            file_path += '.bvb'
        
        try:
            project_data = {
                'version': '1.0',
                'folders': {
                    'images': str(self.images_folder.get_folder()) if self.images_folder.get_folder() else None,
                    'audios': str(self.audios_folder.get_folder()) if self.audios_folder.get_folder() else None,
                    'output': str(self.output_folder.get_folder()) if self.output_folder.get_folder() else None,
                },
                'prompt': self.prompt_edit.toPlainText(),
                'settings': {
                    'audio_mode': 'random' if self.audio_random_radio.isChecked() else 'single',
                    'single_audio_path': str(self.single_audio_selector.get_file()) if self.single_audio_selector.get_file() else None,
                    'audio_behavior': self.audio_behavior_combo.currentData().value,
                    'loop_video_for_long_audio': self.loop_video_checkbox.isChecked(),
                    'long_audio_mode': self.long_audio_combo.currentData().value,
                    'simple_output': self.simple_output_checkbox.isChecked(),
                    'expand_concurrency': self.expand_concurrency.value(),
                    'video_concurrency': self.video_concurrency.value(),
                    'mux_concurrency': self.mux_concurrency.value(),
                    'video_cost_override': self.video_cost_override.value() if self.video_cost_override.value() > 0 else None,
                },
            }
            
            with open(file_path, 'w') as f:
                json.dump(project_data, f, indent=2)
            
            QMessageBox.information(
                self,
                "Project Saved",
                f"Project saved successfully!\n\n{Path(file_path).name}"
            )
            self._log(f"Project saved: {Path(file_path).name}")
            
        except Exception as e:
            QMessageBox.critical(
                self,
                "Save Failed",
                f"Failed to save project:\n{str(e)}"
            )
    
    def _load_project(self):
        """Load project settings from a .bvb file."""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Load Project",
            "",
            "Batch Video Builder Project (*.bvb);;All Files (*)"
        )
        
        if not file_path:
            return
        
        try:
            with open(file_path, 'r') as f:
                project_data = json.load(f)
            
            # Load folders
            folders = project_data.get('folders', {})
            if folders.get('images'):
                self.images_folder.set_folder(Path(folders['images']))
            if folders.get('audios'):
                self.audios_folder.set_folder(Path(folders['audios']))
            if folders.get('output'):
                self.output_folder.set_folder(Path(folders['output']))
            
            # Load prompt
            self.prompt_edit.setPlainText(project_data.get('prompt', ''))
            
            # Load settings
            settings = project_data.get('settings', {})
            
            if settings.get('audio_mode') == 'random':
                self.audio_random_radio.setChecked(True)
            else:
                self.audio_single_radio.setChecked(True)
                if settings.get('single_audio_path'):
                    self.single_audio_selector.set_file(Path(settings['single_audio_path']))
            
            # Audio behavior
            audio_behavior = settings.get('audio_behavior', 'loop_audio')
            for i in range(self.audio_behavior_combo.count()):
                if self.audio_behavior_combo.itemData(i).value == audio_behavior:
                    self.audio_behavior_combo.setCurrentIndex(i)
                    break
            
            # Checkboxes
            self.loop_video_checkbox.setChecked(settings.get('loop_video_for_long_audio', False))
            self.simple_output_checkbox.setChecked(settings.get('simple_output', False))
            
            # Long audio mode
            long_audio_mode = settings.get('long_audio_mode', 'duplicate_reverse')
            for i in range(self.long_audio_combo.count()):
                if self.long_audio_combo.itemData(i).value == long_audio_mode:
                    self.long_audio_combo.setCurrentIndex(i)
                    break
            
            # Concurrency
            if 'expand_concurrency' in settings:
                self.expand_concurrency.set_value(settings['expand_concurrency'])
            if 'video_concurrency' in settings:
                self.video_concurrency.set_value(settings['video_concurrency'])
            if 'mux_concurrency' in settings:
                self.mux_concurrency.set_value(settings['mux_concurrency'])
            
            # Cost override
            if settings.get('video_cost_override'):
                self.video_cost_override.setValue(settings['video_cost_override'])
            
            QMessageBox.information(
                self,
                "Project Loaded",
                f"Project loaded successfully!\n\n{Path(file_path).name}"
            )
            self._log(f"Project loaded: {Path(file_path).name}")
            
        except Exception as e:
            QMessageBox.critical(
                self,
                "Load Failed",
                f"Failed to load project:\n{str(e)}"
            )
    
    def _load_settings(self):
        """Load saved settings from settings store."""
        settings = self.settings_store.get_batch_settings()
        
        # Apply settings to UI
        if settings.images_folder:
            self.images_folder.set_folder(Path(settings.images_folder))
        if settings.audios_folder:
            self.audios_folder.set_folder(Path(settings.audios_folder))
        if settings.output_folder:
            self.output_folder.set_folder(Path(settings.output_folder))
        
        self.prompt_edit.setPlainText(settings.prompt)
        
        # Audio mode
        if settings.audio_mode == "random_1to1":
            self.audio_random_radio.setChecked(True)
        else:
            self.audio_single_radio.setChecked(True)
        
        # Audio behavior
        for i in range(self.audio_behavior_combo.count()):
            if self.audio_behavior_combo.itemData(i).value == settings.audio_length_behavior:
                self.audio_behavior_combo.setCurrentIndex(i)
                break
        
        # Checkboxes
        self.loop_video_checkbox.setChecked(settings.loop_video_for_long_audio)
        self.simple_output_checkbox.setChecked(settings.simple_output)
        
        # Long audio mode
        for i in range(self.long_audio_combo.count()):
            if self.long_audio_combo.itemData(i).value == settings.long_audio_mode:
                self.long_audio_combo.setCurrentIndex(i)
                break
        
        # Concurrency
        self.expand_concurrency.set_value(settings.expand_concurrency)
        self.video_concurrency.set_value(settings.video_concurrency)
        self.mux_concurrency.set_value(settings.mux_concurrency)
        
        # Cost override
        if settings.video_cost_override:
            self.video_cost_override.setValue(settings.video_cost_override)
    
    def _save_settings(self):
        """Save current settings to settings store."""
        settings = BatchSettings(
            prompt=self.prompt_edit.toPlainText(),
            audio_mode="random_1to1" if self.audio_random_radio.isChecked() else "single_for_all",
            audio_length_behavior=self.audio_behavior_combo.currentData().value,
            loop_video_for_long_audio=self.loop_video_checkbox.isChecked(),
            long_audio_mode=self.long_audio_combo.currentData().value,
            simple_output=self.simple_output_checkbox.isChecked(),
            expand_concurrency=self.expand_concurrency.value(),
            video_concurrency=self.video_concurrency.value(),
            mux_concurrency=self.mux_concurrency.value(),
            video_cost_override=self.video_cost_override.value() if self.video_cost_override.value() > 0 else None,
            images_folder=str(self.images_folder.get_folder()) if self.images_folder.get_folder() else "",
            audios_folder=str(self.audios_folder.get_folder()) if self.audios_folder.get_folder() else "",
            output_folder=str(self.output_folder.get_folder()) if self.output_folder.get_folder() else "",
        )
        
        self.settings_store.save_batch_settings(settings)
    
    def apply_settings_from_single(self, single_settings):
        """Apply settings from Single mode to Batch mode."""
        # Apply common settings
        self.prompt_edit.setPlainText(single_settings.prompt)
        
        # Audio behavior
        for i in range(self.audio_behavior_combo.count()):
            if self.audio_behavior_combo.itemData(i).value == single_settings.audio_length_behavior:
                self.audio_behavior_combo.setCurrentIndex(i)
                break
        
        # Long audio settings
        self.loop_video_checkbox.setChecked(single_settings.loop_video_for_long_audio)
        for i in range(self.long_audio_combo.count()):
            if self.long_audio_combo.itemData(i).value == single_settings.long_audio_mode:
                self.long_audio_combo.setCurrentIndex(i)
                break
        
        # Cost override
        if single_settings.video_cost_override:
            self.video_cost_override.setValue(single_settings.video_cost_override)
        
        QMessageBox.information(
            self,
            "Settings Applied",
            "Single mode settings have been applied to Batch mode."
        )



