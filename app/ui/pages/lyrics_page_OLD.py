"""
Lyrics Page - Interactive lyrics video generation with word-level editor.
Workflow: Audio → Demucs (vocals) → Whisper (transcribe) → Edit → Render
"""
from pathlib import Path
from typing import Optional, List, Callable
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QPushButton,
    QLabel, QComboBox, QSpinBox, QDoubleSpinBox, QTableWidget,
    QTableWidgetItem, QTextEdit, QProgressBar, QFileDialog,
    QMessageBox, QHeaderView, QAbstractItemView, QScrollArea, QCheckBox
)
from PySide6.QtCore import Qt, Slot
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtCore import QUrl

from ...core.replicate_client import ReplicateClient
from ...core.lyrics_controller import LyricsController
from ...core.lyrics_models import LyricsProject, WordToken, Phrase
from ...core.settings_store import SettingsStore, LyricsSettings
from ..widgets import DropZone, FolderSelector, CollapsibleSection
from ..widgets.media_preview import VideoPlayerWidget
import subprocess


class LyricsPage(QWidget):
    """Page for Lyrics mode - word-level timestamped lyrics videos."""
    
    def __init__(self, token_provider: Callable[[], str], parent=None):
        super().__init__(parent)
        self.token_provider = token_provider
        self.settings_store = SettingsStore()
        
        # State
        self.current_audio: Optional[Path] = None
        self.current_project: Optional[LyricsProject] = None
        self.current_bg_video: Optional[Path] = None
        self.words: List[WordToken] = []
        self.phrases: List[Phrase] = []
        
        # Controller (initialized when needed)
        self.controller: Optional[LyricsController] = None
        
        # Audio player for word timing
        self.audio_player = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.audio_player.setAudioOutput(self.audio_output)
        self.audio_player.positionChanged.connect(self._on_audio_position_changed)
        
        # Track if edits need re-render
        self.has_pending_edits = False
        
        self._init_ui()
        self._load_settings()
    
    def _init_ui(self):
        """Initialize the user interface."""
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(5)
        main_layout.setContentsMargins(5, 5, 5, 5)
        
        # Title
        title = QLabel("Lyrics Video Generator")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        main_layout.addWidget(title)
        
        # Create scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setSpacing(8)
        scroll_layout.setContentsMargins(5, 5, 5, 5)
        
        # === INPUT SECTION ===
        input_section = CollapsibleSection("Input")
        input_layout = QVBoxLayout()
        input_layout.setSpacing(8)
        
        # Audio drop zone
        audio_label = QLabel("Audio File:")
        audio_label.setStyleSheet("font-size: 11px;")
        input_layout.addWidget(audio_label)
        self.audio_drop_zone = DropZone(
            "Drop audio here or click",
            "Audio Files (*.mp3 *.wav *.m4a *.aac *.flac *.ogg)"
        )
        self.audio_drop_zone.setMinimumHeight(60)
        self.audio_drop_zone.setMaximumHeight(80)
        self.audio_drop_zone.file_dropped.connect(self._on_audio_selected)
        input_layout.addWidget(self.audio_drop_zone)
        
        # Optional background video
        bg_video_label = QLabel("Background Video (optional):")
        bg_video_label.setStyleSheet("font-size: 11px;")
        input_layout.addWidget(bg_video_label)
        bg_video_row = QHBoxLayout()
        bg_video_row.setSpacing(5)
        self.bg_video_label = QLabel("None")
        self.bg_video_label.setStyleSheet("font-size: 11px;")
        self.bg_video_btn = QPushButton("Select...")
        self.bg_video_btn.setMaximumWidth(80)
        self.bg_video_btn.clicked.connect(self._select_bg_video)
        self.bg_video_clear_btn = QPushButton("Clear")
        self.bg_video_clear_btn.setMaximumWidth(60)
        self.bg_video_clear_btn.clicked.connect(self._clear_bg_video)
        bg_video_row.addWidget(self.bg_video_label, 1)
        bg_video_row.addWidget(self.bg_video_btn)
        bg_video_row.addWidget(self.bg_video_clear_btn)
        input_layout.addLayout(bg_video_row)
        
        # Output folder
        self.output_folder_selector = FolderSelector("Output:")
        input_layout.addWidget(self.output_folder_selector)
        self.output_folder_selector.set_folder(Path.home() / "Movies" / "BatchVideoBuilder" / "Lyrics")
        
        input_section.add_layout(input_layout)
        input_section.toggle_btn.setChecked(True)  # Start expanded
        input_section._toggle(True)
        scroll_layout.addWidget(input_section)
        
        # === FORMAT CONTROLS ===
        format_section = CollapsibleSection("Format & Settings")
        format_layout = QVBoxLayout()
        format_layout.setSpacing(5)
        
        # Row 1: Aspect + Resolution + Language
        format_row1 = QHBoxLayout()
        format_row1.setSpacing(5)
        
        lbl1 = QLabel("Aspect:")
        lbl1.setStyleSheet("font-size: 11px;")
        format_row1.addWidget(lbl1)
        self.aspect_combo = QComboBox()
        self.aspect_combo.addItem("9:16", "9:16")
        self.aspect_combo.addItem("1:1", "1:1")
        self.aspect_combo.currentIndexChanged.connect(self._on_aspect_changed)
        format_row1.addWidget(self.aspect_combo)
        
        lbl2 = QLabel("Resolution:")
        lbl2.setStyleSheet("font-size: 11px;")
        format_row1.addWidget(lbl2)
        self.resolution_combo = QComboBox()
        # Initialize with default 9:16 resolutions
        self.resolution_combo.addItem("1080x1920")
        self.resolution_combo.addItem("720x1280")
        format_row1.addWidget(self.resolution_combo)
        
        lbl3 = QLabel("Lang:")
        lbl3.setStyleSheet("font-size: 11px;")
        format_row1.addWidget(lbl3)
        self.language_combo = QComboBox()
        self.language_combo.addItem("Auto", "auto")
        self.language_combo.addItem("English", "en")
        self.language_combo.addItem("Spanish", "es")
        self.language_combo.addItem("French", "fr")
        self.language_combo.addItem("German", "de")
        self.language_combo.addItem("Italian", "it")
        self.language_combo.addItem("Portuguese", "pt")
        format_row1.addWidget(self.language_combo)
        format_row1.addStretch()
        format_layout.addLayout(format_row1)
        
        # Row 2: Render type + Background
        format_row2 = QHBoxLayout()
        format_row2.setSpacing(5)
        
        lbl4 = QLabel("Render:")
        lbl4.setStyleSheet("font-size: 11px;")
        format_row2.addWidget(lbl4)
        self.render_type_combo = QComboBox()
        self.render_type_combo.addItem("Standalone", "standalone")
        self.render_type_combo.addItem("Burn on Video", "burn")
        self.render_type_combo.addItem("Alpha Overlay", "alpha_overlay")
        format_row2.addWidget(self.render_type_combo)
        
        lbl5 = QLabel("BG:")
        lbl5.setStyleSheet("font-size: 11px;")
        format_row2.addWidget(lbl5)
        self.background_combo = QComboBox()
        self.background_combo.addItem("White", "white")
        self.background_combo.addItem("Transparent", "transparent")
        format_row2.addWidget(self.background_combo)
        format_row2.addStretch()
        format_layout.addLayout(format_row2)
        
        format_section.add_layout(format_layout)
        format_section.toggle_btn.setChecked(True)  # Start expanded
        format_section._toggle(True)
        scroll_layout.addWidget(format_section)
        
        # === GUIDANCE LYRICS (OPTIONAL) ===
        guidance_section = CollapsibleSection("Guidance Lyrics (Optional)")
        guidance_layout = QVBoxLayout()
        guidance_layout.setSpacing(8)
        
        # Guidance toggle checkbox
        self.guidance_enabled_cb = QCheckBox("Use Guidance Lyrics (Forced Alignment)")
        self.guidance_enabled_cb.setToolTip(
            "When enabled, skip Whisper and align your exact lyrics to vocals for word-level timestamps"
        )
        self.guidance_enabled_cb.stateChanged.connect(self._on_guidance_enabled_changed)
        guidance_layout.addWidget(self.guidance_enabled_cb)
        
        # Guidance text input
        guidance_text_label = QLabel("Lyrics Text (use NEW LINES to separate phrases):")
        guidance_text_label.setStyleSheet("font-size: 11px;")
        guidance_layout.addWidget(guidance_text_label)
        
        self.guidance_text_edit = QTextEdit()
        self.guidance_text_edit.setPlaceholderText(
            "Paste or type exact lyrics here.\n"
            "Use NEW LINES to separate phrases.\n"
            "Empty lines are ignored.\n\n"
            "Example:\n"
            "Never gonna give you up\n"
            "Never gonna let you down\n"
            "Never gonna run around and desert you"
        )
        self.guidance_text_edit.setMinimumHeight(100)
        self.guidance_text_edit.setMaximumHeight(150)
        self.guidance_text_edit.setEnabled(False)  # Disabled until checkbox is checked
        guidance_layout.addWidget(self.guidance_text_edit)
        
        # Probabilities checkbox
        self.guidance_probabilities_cb = QCheckBox("Include probabilities (confidence)")
        self.guidance_probabilities_cb.setToolTip("Include confidence scores in alignment output")
        self.guidance_probabilities_cb.setEnabled(False)
        guidance_layout.addWidget(self.guidance_probabilities_cb)
        
        # Helper label
        helper_label = QLabel(
            "ℹ️ When enabled, we skip Whisper and align your exact lyrics to vocals for surgical word-level timestamps."
        )
        helper_label.setStyleSheet("font-size: 10px; color: #666;")
        helper_label.setWordWrap(True)
        guidance_layout.addWidget(helper_label)
        
        guidance_section.add_layout(guidance_layout)
        scroll_layout.addWidget(guidance_section)
        
        # === PIPELINE BUTTONS ===
        pipeline_group = QGroupBox("Pipeline")
        pipeline_layout = QVBoxLayout()
        pipeline_layout.setSpacing(5)
        
        btn_row1 = QHBoxLayout()
        btn_row1.setSpacing(5)
        self.run_all_btn = QPushButton("▶ Run All")
        self.run_all_btn.clicked.connect(self._run_all)
        self.run_all_btn.setStyleSheet("font-weight: bold; padding: 5px;")
        btn_row1.addWidget(self.run_all_btn)
        pipeline_layout.addLayout(btn_row1)
        
        btn_row2 = QHBoxLayout()
        btn_row2.setSpacing(5)
        self.step1_btn = QPushButton("1. Vocals")
        self.step1_btn.clicked.connect(self._run_demucs)
        self.step2_btn = QPushButton("2. Transcribe")
        self.step2_btn.clicked.connect(self._run_transcribe)
        self.step3_btn = QPushButton("3. Render Video")
        self.step3_btn.clicked.connect(self._run_render)
        btn_row2.addWidget(self.step1_btn)
        btn_row2.addWidget(self.step2_btn)
        btn_row2.addWidget(self.step3_btn)
        pipeline_layout.addLayout(btn_row2)
        
        # Edits indicator
        self.edits_indicator_label = QLabel("")
        self.edits_indicator_label.setStyleSheet("font-size: 11px; color: #FF6B35; font-weight: bold;")
        self.edits_indicator_label.setVisible(False)
        pipeline_layout.addWidget(self.edits_indicator_label)
        
        # Progress
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setMaximumHeight(20)
        pipeline_layout.addWidget(self.progress_bar)
        
        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet("font-size: 11px;")
        pipeline_layout.addWidget(self.status_label)
        
        pipeline_group.setLayout(pipeline_layout)
        scroll_layout.addWidget(pipeline_group)
        
        # === EDITOR ===
        editor_section = CollapsibleSection("Word Editor")
        editor_layout = QVBoxLayout()
        editor_layout.setSpacing(5)
        
        # Audio player controls
        player_row = QHBoxLayout()
        player_row.setSpacing(5)
        self.play_btn = QPushButton("▶")
        self.play_btn.setMaximumWidth(40)
        self.play_btn.clicked.connect(self._toggle_play)
        self.play_btn.setEnabled(False)
        player_row.addWidget(self.play_btn)
        
        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setStyleSheet("font-size: 11px;")
        player_row.addWidget(self.time_label)
        player_row.addStretch()
        editor_layout.addLayout(player_row)
        
        # Word table
        self.word_table = QTableWidget()
        self.word_table.setColumnCount(7)
        self.word_table.setHorizontalHeaderLabels(
            ["#", "Ph", "Word", "Start", "End", "Dur", "Conf"]
        )
        self.word_table.setStyleSheet("font-size: 11px;")
        self.word_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        # Allow cell-level selection and editing
        self.word_table.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.word_table.setSelectionMode(QAbstractItemView.SingleSelection)
        # Enable editing on double-click or single click
        self.word_table.setEditTriggers(
            QAbstractItemView.DoubleClicked | 
            QAbstractItemView.SelectedClicked |
            QAbstractItemView.AnyKeyPressed
        )
        self.word_table.setMaximumHeight(200)
        self.word_table.itemSelectionChanged.connect(self._on_word_selected)
        self.word_table.itemChanged.connect(self._on_word_edited)
        self.word_table.itemClicked.connect(self._on_word_clicked)
        editor_layout.addWidget(self.word_table)
        
        # Edit tools
        edit_tools_row = QHBoxLayout()
        edit_tools_row.setSpacing(3)
        
        lbl = QLabel("Timing:")
        lbl.setStyleSheet("font-size: 11px;")
        edit_tools_row.addWidget(lbl)
        self.start_minus_btn = QPushButton("S-")
        self.start_minus_btn.setMaximumWidth(40)
        self.start_minus_btn.clicked.connect(lambda: self._nudge_timing("start", -0.05))
        edit_tools_row.addWidget(self.start_minus_btn)
        
        self.start_plus_btn = QPushButton("S+")
        self.start_plus_btn.setMaximumWidth(40)
        self.start_plus_btn.clicked.connect(lambda: self._nudge_timing("start", 0.05))
        edit_tools_row.addWidget(self.start_plus_btn)
        
        self.end_minus_btn = QPushButton("E-")
        self.end_minus_btn.setMaximumWidth(40)
        self.end_minus_btn.clicked.connect(lambda: self._nudge_timing("end", -0.05))
        edit_tools_row.addWidget(self.end_minus_btn)
        
        self.end_plus_btn = QPushButton("E+")
        self.end_plus_btn.setMaximumWidth(40)
        self.end_plus_btn.clicked.connect(lambda: self._nudge_timing("end", 0.05))
        edit_tools_row.addWidget(self.end_plus_btn)
        
        # Add separator
        edit_tools_row.addSpacing(10)
        
        # Merge button
        lbl_edit = QLabel("Edit:")
        lbl_edit.setStyleSheet("font-size: 11px;")
        edit_tools_row.addWidget(lbl_edit)
        self.merge_btn = QPushButton("Merge ↑")
        self.merge_btn.setMaximumWidth(70)
        self.merge_btn.clicked.connect(self._merge_with_previous)
        self.merge_btn.setToolTip("Merge selected word with the word above it")
        edit_tools_row.addWidget(self.merge_btn)
        
        edit_tools_row.addStretch()
        editor_layout.addLayout(edit_tools_row)
        
        # Phrase tools
        phrase_tools_row = QHBoxLayout()
        phrase_tools_row.setSpacing(5)
        lbl2 = QLabel("Phrases:")
        lbl2.setStyleSheet("font-size: 11px;")
        phrase_tools_row.addWidget(lbl2)
        self.auto_phrase_btn = QPushButton("Auto")
        self.auto_phrase_btn.clicked.connect(self._auto_phrase)
        phrase_tools_row.addWidget(self.auto_phrase_btn)
        
        self.split_phrase_btn = QPushButton("Split Here")
        self.split_phrase_btn.clicked.connect(self._split_phrase)
        phrase_tools_row.addWidget(self.split_phrase_btn)
        
        phrase_tools_row.addStretch()
        editor_layout.addLayout(phrase_tools_row)
        
        editor_section.add_layout(editor_layout)
        # Keep collapsed initially
        scroll_layout.addWidget(editor_section)
        
        # === VIDEO PREVIEW ===
        preview_section = CollapsibleSection("Video Preview")
        preview_layout = QVBoxLayout()
        preview_layout.setSpacing(5)
        
        # Render output selector
        selector_row = QHBoxLayout()
        selector_row.setSpacing(5)
        lbl_preview = QLabel("Preview:")
        lbl_preview.setStyleSheet("font-size: 11px;")
        selector_row.addWidget(lbl_preview)
        
        self.preview_selector_combo = QComboBox()
        self.preview_selector_combo.currentIndexChanged.connect(self._on_preview_selection_changed)
        selector_row.addWidget(self.preview_selector_combo)
        selector_row.addStretch()
        preview_layout.addLayout(selector_row)
        
        # Video player widget
        self.video_preview = VideoPlayerWidget()
        # Make it a bit smaller for the lyrics page
        self.video_preview.video_widget.setMinimumSize(400, 300)
        self.video_preview.video_widget.setMaximumSize(640, 640)
        preview_layout.addWidget(self.video_preview)
        
        preview_section.add_layout(preview_layout)
        scroll_layout.addWidget(preview_section)
        
        # === EXPORT ===
        export_group = QGroupBox("Export")
        export_layout = QHBoxLayout()
        export_layout.setSpacing(5)
        
        self.open_folder_btn = QPushButton("Open Folder")
        self.open_folder_btn.clicked.connect(self._open_project_folder)
        export_layout.addWidget(self.open_folder_btn)
        
        self.export_video_btn = QPushButton("Export Video...")
        self.export_video_btn.clicked.connect(self._export_video)
        self.export_video_btn.setToolTip("Save the rendered video to a custom location (does not re-render)")
        export_layout.addWidget(self.export_video_btn)
        
        export_layout.addStretch()
        export_group.setLayout(export_layout)
        scroll_layout.addWidget(export_group)
        
        # === LOG ===
        log_section = CollapsibleSection("Log")
        log_layout = QVBoxLayout()
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(120)
        self.log_text.setStyleSheet("font-size: 10px;")
        log_layout.addWidget(self.log_text)
        log_section.add_layout(log_layout)
        # Keep collapsed initially
        scroll_layout.addWidget(log_section)
        
        scroll_layout.addStretch()
        
        # Set scroll content
        scroll.setWidget(scroll_content)
        main_layout.addWidget(scroll)
        
        self.setLayout(main_layout)
        
        # Initial aspect setup
        self._on_aspect_changed(0)
    
    def _load_settings(self):
        """Load persisted settings."""
        settings = self.settings_store.get_lyrics_settings()
        
        if settings.output_folder:
            self.output_folder_selector.set_folder(Path(settings.output_folder))
        
        # Set aspect and trigger resolution update
        for i in range(self.aspect_combo.count()):
            if self.aspect_combo.itemData(i) == settings.aspect_ratio:
                self.aspect_combo.setCurrentIndex(i)
                self._on_aspect_changed(i)  # Manually trigger to ensure resolution combo updates
                break
        
        # Set resolution if saved
        if settings.resolution:
            for i in range(self.resolution_combo.count()):
                if self.resolution_combo.itemText(i) == settings.resolution:
                    self.resolution_combo.setCurrentIndex(i)
                    break
        
        # Set language
        for i in range(self.language_combo.count()):
            if self.language_combo.itemData(i) == settings.language:
                self.language_combo.setCurrentIndex(i)
                break
        
        # Load guidance settings
        self.guidance_enabled_cb.setChecked(settings.guidance_enabled)
        self.guidance_text_edit.setPlainText(settings.guidance_text)
        self.guidance_probabilities_cb.setChecked(settings.guidance_show_probabilities)
        self._on_guidance_enabled_changed()  # Update UI enabled states
    
    def _save_settings(self):
        """Save current settings."""
        settings = LyricsSettings(
            output_folder=str(self.output_folder_selector.get_folder()),
            aspect_ratio=self.aspect_combo.currentData(),
            resolution=self.resolution_combo.currentText(),
            language=self.language_combo.currentData(),
            render_type=self.render_type_combo.currentData(),
            background_mode=self.background_combo.currentData()
        )
        self.settings_store.save_lyrics_settings(settings)
    
    @Slot(int)
    def _on_aspect_changed(self, index):
        """Update resolution options based on aspect ratio."""
        aspect = self.aspect_combo.currentData()
        self.resolution_combo.clear()
        
        if aspect == "9:16":
            self.resolution_combo.addItem("1080x1920")
            self.resolution_combo.addItem("720x1280")
        elif aspect == "1:1":
            self.resolution_combo.addItem("1080x1080")
            self.resolution_combo.addItem("2048x2048")
    
    @Slot()
    def _on_guidance_enabled_changed(self):
        """Handle guidance mode toggle."""
        enabled = self.guidance_enabled_cb.isChecked()
        self.guidance_text_edit.setEnabled(enabled)
        self.guidance_probabilities_cb.setEnabled(enabled)
        
        if enabled:
            self._log("Guidance mode enabled - will use forced alignment instead of Whisper")
        else:
            self._log("Guidance mode disabled - will use standard Whisper transcription")
    
    @Slot(Path)
    def _on_audio_selected(self, audio_path: Path):
        """Handle audio file selection."""
        self.current_audio = audio_path
        self._log(f"Audio selected: {audio_path.name}")
        
        # Load audio for playback
        self.audio_player.setSource(QUrl.fromLocalFile(str(audio_path)))
        self.play_btn.setEnabled(True)
    
    def _select_bg_video(self):
        """Select background video."""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Background Video", str(Path.home()),
            "Video Files (*.mp4 *.mov)"
        )
        if file_path:
            self.current_bg_video = Path(file_path)
            self.bg_video_label.setText(self.current_bg_video.name)
            self._log(f"Background video selected: {self.current_bg_video.name}")
    
    def _clear_bg_video(self):
        """Clear background video selection."""
        self.current_bg_video = None
        self.bg_video_label.setText("No background video")
        self._log("Background video cleared")
    
    def _toggle_play(self):
        """Toggle audio playback."""
        if self.audio_player.playbackState() == QMediaPlayer.PlayingState:
            self.audio_player.pause()
            self.play_btn.setText("▶ Play")
        else:
            self.audio_player.play()
            self.play_btn.setText("⏸ Pause")
    
    @Slot(int)
    def _on_audio_position_changed(self, position_ms: int):
        """Update time label and highlight current word."""
        position_s = position_ms / 1000.0
        duration_ms = self.audio_player.duration()
        duration_s = duration_ms / 1000.0 if duration_ms > 0 else 0
        
        self.time_label.setText(
            f"{position_s:.2f}s / {duration_s:.2f}s"
        )
        
        # Highlight current word in table
        for i, word in enumerate(self.words):
            if word.start <= position_s <= word.end:
                self.word_table.selectRow(i)
                break
    
    def _on_word_clicked(self, item: QTableWidgetItem):
        """Handle clicking on a word cell to ensure row is properly selected."""
        if item:
            row = item.row()
            self.word_table.setCurrentCell(row, item.column())
            self._log(f"Word row {row} clicked ('{self.words[row].text if row < len(self.words) else '?'}')")
    
    def _on_word_selected(self):
        """Seek audio to selected word."""
        selected_rows = self.word_table.selectedIndexes()
        if not selected_rows:
            return
        
        row = selected_rows[0].row()
        if 0 <= row < len(self.words):
            word = self.words[row]
            self.audio_player.setPosition(int(word.start * 1000))
    
    def _on_word_edited(self, item: QTableWidgetItem):
        """Handle word text or phrase number editing."""
        row = item.row()
        col = item.column()
        
        if col == 1:  # Phrase # column - regroup words
            try:
                new_phrase_id = int(item.text())
                if 0 <= row < len(self.words):
                    # Rebuild phrases based on manual grouping
                    self._rebuild_phrases_from_table()
                    self._log(f"Word {row} moved to phrase {new_phrase_id}")
                    self._mark_dirty()
            except ValueError:
                # Invalid number, revert
                self._update_word_table()
                
        elif col == 2:  # Word text column
            if 0 <= row < len(self.words):
                self.words[row].text = item.text()
                self._log(f"Word {row} edited: {item.text()}")
                self._mark_dirty()
    
    def _nudge_timing(self, field: str, delta: float):
        """Nudge timing of selected word."""
        selected_rows = self.word_table.selectedIndexes()
        if not selected_rows:
            return
        
        row = selected_rows[0].row()
        if 0 <= row < len(self.words):
            word = self.words[row]
            if field == "start":
                word.start = max(0, word.start + delta)
            elif field == "end":
                word.end = max(word.start + 0.1, word.end + delta)
            
            self._update_word_table()
            self._mark_dirty()
            self._log(f"Word {row} timing adjusted: {field} {delta:+.2f}s")
    
    def _auto_phrase(self):
        """Auto-generate phrase boundaries."""
        if not self.words:
            return
        
        try:
            from ...core.lyrics_phrase import auto_phrase_words
            self.phrases = auto_phrase_words(self.words, pause_gap_threshold=0.6, max_words_per_phrase=7)
            self._update_word_table()
            self._mark_dirty()
            self._log(f"Auto-phrasing complete: {len(self.phrases)} phrases")
        except Exception as e:
            self._log(f"ERROR in auto_phrase: {e}")
            import traceback
            self._log(traceback.format_exc())
    
    def _split_phrase(self):
        """Split phrase at selected word."""
        selected_rows = self.word_table.selectedIndexes()
        if not selected_rows:
            return
        
        row = selected_rows[0].row()
        if 0 <= row < len(self.words):
            # Re-compute phrases with split
            # For simplicity, just re-run auto-phrase
            self._auto_phrase()
    
    def _merge_with_previous(self):
        """Merge selected word with the word above it."""
        try:
            # Use currentRow() which is more reliable for getting the active row
            row = self.word_table.currentRow()
            
            self._log(f"Merge button pressed. Current row: {row}, Total words: {len(self.words)}")
            
            if row < 0:
                QMessageBox.information(self, "No Selection", "Please select a word to merge.")
                return
            
            # Can't merge first word
            if row == 0:
                QMessageBox.information(self, "Can't Merge", "Cannot merge the first word (nothing above it).")
                return
            
            if row >= len(self.words):
                QMessageBox.warning(self, "Invalid Selection", f"Row {row} is out of range.")
                return
            
            # Get the two words to merge
            prev_word = self.words[row - 1]
            current_word = self.words[row]
            
            self._log(f"Merging '{prev_word.text}' (row {row-1}) + '{current_word.text}' (row {row})")
            
            # Merge: combine text, use start from first, end from second
            merged_text = prev_word.text + current_word.text
            
            # Update previous word with merged data
            prev_word.text = merged_text
            prev_word.end = current_word.end  # Use end time from second word
            
            # Remove current word
            self._log(f"Removing word at row {row}, new total will be {len(self.words)-1}")
            self.words.pop(row)
            
            # Renumber word IDs to keep them sequential
            self._log(f"Renumbering {len(self.words)} words")
            for i, word in enumerate(self.words):
                word.id = i
            
            self._log(f"Calling auto_phrase with {len(self.words)} words...")
            # Re-compute phrases since word count changed
            self._auto_phrase()
            
            self._log(f"Calling _update_word_table...")
            # Force a fresh table update
            self._update_word_table()
            
            self._log(f"Marking dirty...")
            self._mark_dirty()
            
            self._log(f"✓ Merge complete: '{merged_text}'")
            
        except Exception as e:
            self._log(f"ERROR in merge: {e}")
            import traceback
            self._log(traceback.format_exc())
    
    def _update_word_table(self):
        """Update the word table display."""
        self._log(f"_update_word_table called: {len(self.words)} words, {len(self.phrases)} phrases")
        self.word_table.blockSignals(True)
        self.word_table.clearContents()  # Clear existing content first
        self.word_table.setRowCount(len(self.words))
        
        # Build phrase lookup
        phrase_lookup = {}
        for phrase in self.phrases:
            for word_id in phrase.word_ids:
                phrase_lookup[word_id] = phrase.id
        
        for i, word in enumerate(self.words):
            # Column 0: ID (read-only)
            id_item = QTableWidgetItem(str(i))
            id_item.setFlags(id_item.flags() & ~Qt.ItemIsEditable)
            self.word_table.setItem(i, 0, id_item)
            
            # Column 1: Phrase # (EDITABLE - allows manual regrouping)
            phrase_id = phrase_lookup.get(word.id, -1)
            ph_item = QTableWidgetItem(str(phrase_id))
            ph_item.setFlags(ph_item.flags() | Qt.ItemIsEditable)
            self.word_table.setItem(i, 1, ph_item)
            
            # Column 2: Word text (EDITABLE)
            word_item = QTableWidgetItem(word.text)
            word_item.setFlags(word_item.flags() | Qt.ItemIsEditable)
            self.word_table.setItem(i, 2, word_item)
            
            # Column 3: Start time (read-only for now)
            start_item = QTableWidgetItem(f"{word.start:.2f}")
            start_item.setFlags(start_item.flags() & ~Qt.ItemIsEditable)
            self.word_table.setItem(i, 3, start_item)
            
            # Column 4: End time (read-only for now)
            end_item = QTableWidgetItem(f"{word.end:.2f}")
            end_item.setFlags(end_item.flags() & ~Qt.ItemIsEditable)
            self.word_table.setItem(i, 4, end_item)
            
            # Column 5: Duration (read-only)
            dur_item = QTableWidgetItem(f"{word.duration():.2f}")
            dur_item.setFlags(dur_item.flags() & ~Qt.ItemIsEditable)
            self.word_table.setItem(i, 5, dur_item)
            
            # Column 6: Confidence (read-only)
            conf_str = f"{word.confidence:.2f}" if word.confidence else "N/A"
            conf_item = QTableWidgetItem(conf_str)
            conf_item.setFlags(conf_item.flags() & ~Qt.ItemIsEditable)
            self.word_table.setItem(i, 6, conf_item)
        
        self.word_table.blockSignals(False)
        self._log(f"_update_word_table completed successfully")
    
    def _rebuild_phrases_from_table(self):
        """Rebuild phrases based on phrase numbers in table."""
        # Read phrase assignments from table
        phrase_groups = {}  # phrase_id -> [word_ids]
        
        for row in range(self.word_table.rowCount()):
            try:
                phrase_id = int(self.word_table.item(row, 1).text())
                word_id = self.words[row].id
                
                if phrase_id not in phrase_groups:
                    phrase_groups[phrase_id] = []
                phrase_groups[phrase_id].append(word_id)
            except (ValueError, AttributeError, IndexError):
                continue
        
        # Create new phrases list
        new_phrases = []
        for phrase_id in sorted(phrase_groups.keys()):
            word_ids = phrase_groups[phrase_id]
            if not word_ids:
                continue
            
            # Get start/end from first/last word
            first_word = next((w for w in self.words if w.id == word_ids[0]), None)
            last_word = next((w for w in self.words if w.id == word_ids[-1]), None)
            
            if first_word and last_word:
                new_phrases.append(Phrase(
                    id=phrase_id,
                    word_ids=word_ids,
                    start=first_word.start,
                    end=last_word.end
                ))
        
        # Update phrases list
        self.phrases = new_phrases
        
        # Refresh table to show any renumbering
        self._update_word_table()
    
    def _mark_dirty(self):
        """Mark project as dirty (needs re-render)."""
        if self.current_project:
            # Save updated words/phrases
            self._log(f"💾 Saving edits to disk: {len(self.words)} words, {len(self.phrases)} phrases")
            self._log(f"   First 3 words: {[w.text for w in self.words[:3]]}")
            self.current_project.save_words(self.words)
            self.current_project.save_phrases(self.phrases)
            self._log(f"   Saved to: {self.current_project.get_transcript_dir() / 'words.json'}")
            
            # Set flag and show indicator
            self.has_pending_edits = True
            self.edits_indicator_label.setText("⚠️ Edits made - Click '3. Render Video' to update")
            self.edits_indicator_label.setVisible(True)
            self.step3_btn.setStyleSheet("background-color: #FF6B35; color: white; font-weight: bold; padding: 5px;")
    
    def _run_all(self):
        """Run all stages."""
        if not self._validate_for_demucs():
            return
        
        self._save_settings()
        self._init_controller()
        
        # Gather settings for render
        settings = self._gather_render_settings()
        self.controller.cached_render_settings = settings
        
        self.controller.run_all(settings)
        self._disable_controls()
    
    def _run_demucs(self):
        """Run Demucs stage."""
        if not self._validate_for_demucs():
            return
        
        self._save_settings()
        self._init_controller()
        self.controller.run_demucs()
        self._disable_controls()
    
    def _run_transcribe(self):
        """Run transcription stage."""
        if not self.current_project or not self.current_project.vocals_wav:
            QMessageBox.warning(self, "No Vocals", "Please run vocal extraction first.")
            return
        
        self._save_settings()
        
        language = self.language_combo.currentData()
        language = None if language == "auto" else language
        
        self.controller.run_transcribe(language=language, pause_gap=0.6, max_words=7)
        self._disable_controls()
    
    def _run_render(self):
        """Run render stage."""
        if not self.current_project or not self.words:
            QMessageBox.warning(self, "No Transcript", "Please run transcription first.")
            return
        
        # Ensure controller is initialized
        if not self.controller:
            self._log("⚠️ Controller not initialized, initializing now...")
            self._init_controller()
        
        self._save_settings()
        
        # Reload words/phrases from disk to ensure we have latest edits
        try:
            self.words = self.current_project.load_words()
            self.phrases = self.current_project.load_phrases()
            self._log(f"📂 Loaded latest edits from disk: {len(self.words)} words, {len(self.phrases)} phrases")
            self._log(f"   First 3 words after reload: {[w.text for w in self.words[:3]]}")
            self._log(f"   Loaded from: {self.current_project.get_transcript_dir() / 'words.json'}")
        except Exception as e:
            self._log(f"Warning: Could not reload words/phrases: {e}")
        
        settings = self._gather_render_settings()
        self._log(f"🎬 Calling controller.run_render with settings: {settings.get('resolution', 'unknown')}")
        
        # IMPORTANT: Update cached settings in controller before calling run_render
        self.controller.cached_settings = settings
        self.controller.run_render()  # Note: run_render() takes no parameters, uses cached_settings
        self._disable_controls()
    
    def _validate_for_demucs(self) -> bool:
        """Validate inputs for starting pipeline."""
        if not self.current_audio:
            QMessageBox.warning(self, "No Audio", "Please select an audio file.")
            return False
        
        token = self.token_provider()
        if not token:
            QMessageBox.warning(self, "No Token", "Please enter a Replicate API token.")
            return False
        
        output_folder = self.output_folder_selector.get_folder()
        if not output_folder:
            QMessageBox.warning(self, "No Output", "Please select an output folder.")
            return False
        
        return True
    
    def _init_controller(self):
        """Initialize controller if needed."""
        if not self.controller:
            token = self.token_provider()
            client = ReplicateClient(token)
            config_dir = Path.home() / ".batch_video_builder"
            self.controller = LyricsController(client, config_dir)
            
            # Connect signals
            self.controller.stage_started.connect(self._on_stage_started)
            self.controller.stage_progress.connect(self._on_stage_progress)
            self.controller.stage_completed.connect(self._on_stage_completed)
            self.controller.stage_failed.connect(self._on_stage_failed)
            self.controller.log.connect(self._log)
            self.controller.all_stages_completed.connect(self._on_all_completed)
        
        # Create project if needed
        if not self.current_project:
            output_folder = self.output_folder_selector.get_folder()
            self.current_project = self.controller.create_project(self.current_audio, output_folder)
            self.controller.set_project(self.current_project, self.current_audio)
            self._log(f"Project created: {self.current_project.project_dir.name}")
    
    def _gather_render_settings(self) -> dict:
        """Gather all render settings."""
        width, height = map(int, self.resolution_combo.currentText().split('x'))
        
        return {
            'resolution': self.resolution_combo.currentText(),
            'width': width,
            'height': height,
            'fps': 30,
            'render_type': self.render_type_combo.currentData(),
            'background_mode': self.background_combo.currentData(),
            'background_video': self.current_bg_video,
            'font_name': 'Arial Narrow',
            'scale_x': 90,
            'blur': 0.9,
            'margin_l': 120,
            'margin_t': 180,
            'margin_r': 120,
            'margin_b': 180,
            'ass_alignment': 5,  # 5 = middle-center (vertically and horizontally centered)
            'language': self.language_combo.currentData(),
            'pause_gap_threshold': 0.6,
            'max_words_per_phrase': 7,
            'punctuation_phrase_breaks': True,
            'separator_model': 'demucs',
            'transcription_model': 'openai_whisper',
            # Guidance fields
            'guidance_enabled': self.guidance_enabled_cb.isChecked(),
            'guidance_text': self.guidance_text_edit.toPlainText(),
            'guidance_show_probabilities': self.guidance_probabilities_cb.isChecked()
        }
    
    def _disable_controls(self):
        """Disable controls during processing."""
        self.run_all_btn.setEnabled(False)
        self.step1_btn.setEnabled(False)
        self.step2_btn.setEnabled(False)
        self.step3_btn.setEnabled(False)
    
    def _enable_controls(self):
        """Re-enable controls after processing."""
        self.run_all_btn.setEnabled(True)
        self.step1_btn.setEnabled(True)
        self.step2_btn.setEnabled(True)
        self.step3_btn.setEnabled(True)
    
    @Slot(str)
    def _on_stage_started(self, stage: str):
        """Handle stage started."""
        self.status_label.setText(f"Running: {stage}...")
        self._log(f"Stage started: {stage}")
    
    @Slot(str, str, int)
    def _on_stage_progress(self, stage: str, message: str, percent: int):
        """Handle stage progress update."""
        self.status_label.setText(f"{stage}: {message}")
        self.progress_bar.setValue(percent)
    
    @Slot(str, dict)
    def _on_stage_completed(self, stage: str, outputs: dict):
        """Handle stage completion."""
        self.status_label.setText(f"Stage complete: {stage}")
        self._log(f"Stage completed: {stage}")
        self._enable_controls()
        
        if stage == "transcribe" or stage == "force_align":
            # Load words and phrases for editing
            self.words = outputs.get('words', [])
            self.phrases = outputs.get('phrases', [])
            self._update_word_table()
            stage_name = "Forced alignment" if stage == "force_align" else "Transcript"
            self._log(f"{stage_name} ready: {len(self.words)} words, {len(self.phrases)} phrases")
        
        elif stage == "render":
            # Clear edits indicator after successful render
            self.has_pending_edits = False
            self.edits_indicator_label.setVisible(False)
            self.step3_btn.setStyleSheet("")  # Reset to default style
            
            # Update video preview with new render
            output_path = outputs.get('output_path')
            if output_path:
                self._update_preview_selector()
                # Add small delay to ensure file is fully written and any old handles are released
                from PySide6.QtCore import QTimer
                QTimer.singleShot(500, lambda: self._load_preview(Path(output_path)))
    
    @Slot(str, str)
    def _on_stage_failed(self, stage: str, error: str):
        """Handle stage failure."""
        self.status_label.setText(f"Stage failed: {stage}")
        self._log(f"ERROR: {stage} failed - {error}")
        self._enable_controls()
        QMessageBox.critical(self, "Stage Failed", f"{stage} failed:\n{error}")
    
    @Slot()
    def _on_all_completed(self):
        """Handle all stages completion."""
        self.progress_bar.setValue(100)
        self.status_label.setText("All stages complete!")
        self._log("All stages completed successfully!")
        QMessageBox.information(self, "Complete", "Lyrics video generation complete!")
    
    def _open_project_folder(self):
        """Open project folder in Finder."""
        if not self.current_project:
            QMessageBox.information(self, "No Project", "No project created yet.")
            return
        
        try:
            subprocess.run(['open', str(self.current_project.project_dir)])
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not open folder: {e}")
    
    def _export_video(self):
        """Export rendered video to custom location."""
        if not self.current_project or not self.current_project.rendered_videos:
            QMessageBox.information(self, "No Video", "No rendered video available.")
            return
        
        source_video = self.current_project.rendered_videos[0]
        
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Export Video", str(Path.home()), "Video Files (*.mp4 *.mov)"
        )
        
        if file_path:
            import shutil
            shutil.copy2(source_video, file_path)
            QMessageBox.information(self, "Export Complete", f"Video exported to:\n{file_path}")
    
    def _update_preview_selector(self):
        """Update the preview selector with available rendered videos."""
        self.preview_selector_combo.clear()
        
        if not self.current_project:
            return
        
        # Find all rendered videos in the renders folder
        renders_dir = self.current_project.project_dir / "renders"
        if not renders_dir.exists():
            return
        
        video_files = sorted(renders_dir.glob("*.mp4")) + sorted(renders_dir.glob("*.mov"))
        
        for video_file in video_files:
            # Create friendly display name
            display_name = video_file.stem
            if "white" in video_file.name.lower():
                display_name = f"White Background - {display_name}"
            elif "alpha" in video_file.name.lower():
                display_name = f"Alpha Overlay - {display_name}"
            elif "burned" in video_file.name.lower():
                display_name = f"Burned on BG - {display_name}"
            
            self.preview_selector_combo.addItem(display_name, str(video_file))
    
    def _load_preview(self, video_path: Path):
        """Load a video into the preview player."""
        if video_path and video_path.exists():
            self.video_preview.set_final_video(video_path)
            self._log(f"Preview loaded: {video_path.name}")
    
    @Slot()
    def _on_preview_selection_changed(self):
        """Handle preview selector change."""
        current_index = self.preview_selector_combo.currentIndex()
        if current_index >= 0:
            video_path_str = self.preview_selector_combo.itemData(current_index)
            if video_path_str:
                self._load_preview(Path(video_path_str))
    
    def _log(self, message: str):
        """Add message to log."""
        self.log_text.append(message)

