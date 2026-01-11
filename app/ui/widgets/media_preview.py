"""Media preview widgets for images and videos."""

from pathlib import Path
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSlider, QTabWidget, QGroupBox, QSizePolicy
)
from PySide6.QtCore import Qt, QUrl, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget


class ImagePreviewWidget(QWidget):
    """Widget for displaying image previews with tabs for original and expanded."""
    
    def __init__(self):
        super().__init__()
        
        layout = QVBoxLayout()
        
        # Tab widget for original vs expanded
        self.tabs = QTabWidget()
        
        # Original image tab
        self.original_label = QLabel("No image loaded")
        self.original_label.setAlignment(Qt.AlignCenter)
        self.original_label.setMinimumSize(400, 300)
        self.original_label.setStyleSheet("QLabel { border: 1px solid #ccc; background-color: #f0f0f0; }")
        self.original_label.setScaledContents(False)
        self.tabs.addTab(self.original_label, "Original")
        
        # Expanded image tab
        self.expanded_label = QLabel("No expanded image yet")
        self.expanded_label.setAlignment(Qt.AlignCenter)
        self.expanded_label.setMinimumSize(400, 300)
        self.expanded_label.setStyleSheet("QLabel { border: 1px solid #ccc; background-color: #f0f0f0; }")
        self.expanded_label.setScaledContents(False)
        self.tabs.addTab(self.expanded_label, "Expanded")
        
        layout.addWidget(self.tabs)
        self.setLayout(layout)
    
    def set_original_image(self, image_path: Path):
        """Load and display the original image."""
        pixmap = QPixmap(str(image_path))
        if not pixmap.isNull():
            scaled_pixmap = pixmap.scaled(
                self.original_label.size(),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation
            )
            self.original_label.setPixmap(scaled_pixmap)
        else:
            self.original_label.setText(f"Failed to load:\n{image_path.name}")
    
    def set_expanded_image(self, image_path: Path):
        """Load and display the expanded image."""
        pixmap = QPixmap(str(image_path))
        if not pixmap.isNull():
            scaled_pixmap = pixmap.scaled(
                self.expanded_label.size(),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation
            )
            self.expanded_label.setPixmap(scaled_pixmap)
            self.tabs.setCurrentIndex(1)  # Switch to expanded tab
        else:
            self.expanded_label.setText(f"Failed to load:\n{image_path.name}")
    
    def clear(self):
        """Clear both previews."""
        self.original_label.setText("No image loaded")
        self.original_label.setPixmap(QPixmap())
        self.expanded_label.setText("No expanded image yet")
        self.expanded_label.setPixmap(QPixmap())
        self.tabs.setCurrentIndex(0)


class VideoPlayerWidget(QWidget):
    """Widget for playing videos with controls."""
    
    def __init__(self, aspect_ratio: str = "16:9", show_source_buttons: bool = True):
        super().__init__()
        
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        
        # Video display with aspect ratio - use a container for sizing
        self.video_widget = QVideoWidget()
        
        # Set size based on aspect ratio with strict constraints
        if aspect_ratio == "9:16":
            # Vertical video (9:16) - good size for lyrics preview
            preview_width = 360
            preview_height = int(preview_width * 16 / 9)  # 640
            # Use BOTH min and max to prevent expansion
            self.video_widget.setMinimumSize(preview_width, preview_height)
            self.video_widget.setMaximumSize(preview_width, preview_height)
            # Prevent widget from expanding
            self.video_widget.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        else:
            # Default horizontal (16:9)
            self.video_widget.setMinimumSize(640, 360)
            self.video_widget.setMaximumSize(640, 360)
            self.video_widget.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        
        self.video_widget.setStyleSheet("QVideoWidget { background-color: black; }")
        layout.addWidget(self.video_widget, alignment=Qt.AlignCenter)
        
        # Media player setup
        self.media_player = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.media_player.setAudioOutput(self.audio_output)
        self.media_player.setVideoOutput(self.video_widget)
        
        # Connect signals
        self.media_player.positionChanged.connect(self._on_position_changed)
        self.media_player.durationChanged.connect(self._on_duration_changed)
        
        # Controls
        controls_layout = QHBoxLayout()
        
        self.play_button = QPushButton("▶ Play")
        self.play_button.clicked.connect(self._toggle_play)
        self.play_button.setEnabled(False)
        controls_layout.addWidget(self.play_button)
        
        self.position_label = QLabel("00:00")
        controls_layout.addWidget(self.position_label)
        
        self.position_slider = QSlider(Qt.Horizontal)
        self.position_slider.setRange(0, 0)
        self.position_slider.sliderMoved.connect(self._set_position)
        controls_layout.addWidget(self.position_slider)
        
        self.duration_label = QLabel("00:00")
        controls_layout.addWidget(self.duration_label)
        
        layout.addLayout(controls_layout)
        
        # Video source selection (optional)
        if show_source_buttons:
            source_layout = QHBoxLayout()
            source_layout.addWidget(QLabel("Source:"))
            
            self.raw_button = QPushButton("Raw")
            self.raw_button.setCheckable(True)
            self.raw_button.setEnabled(False)
            self.raw_button.clicked.connect(lambda: self._switch_video("raw"))
            source_layout.addWidget(self.raw_button)
            
            self.final_button = QPushButton("Final")
            self.final_button.setCheckable(True)
            self.final_button.setEnabled(False)
            self.final_button.clicked.connect(lambda: self._switch_video("final"))
            source_layout.addWidget(self.final_button)
            
            source_layout.addStretch()
            layout.addLayout(source_layout)
        else:
            # Initialize buttons as None if not shown
            self.raw_button = None
            self.final_button = None
        
        self.setLayout(layout)
        
        # Store video paths
        self.raw_video_path = None
        self.final_video_path = None
        self.current_source = None
    
    def set_raw_video(self, video_path: Path):
        """Set the raw video path."""
        self.raw_video_path = video_path
        if self.raw_button:
            self.raw_button.setEnabled(True)
            if not self.current_source:
                self.raw_button.setChecked(True)
                self._load_video(video_path)
        elif not self.current_source:
            self._load_video(video_path)
    
    def set_final_video(self, video_path: Path):
        """Set the final video path."""
        self.final_video_path = video_path
        if self.final_button:
            self.final_button.setEnabled(True)
            self.final_button.setChecked(True)
        self._load_video(video_path)
    
    def load_video(self, video_path: Path):
        """Load a video directly (public method for simple loading)."""
        self._load_video(video_path)
    
    def _load_video(self, video_path: Path):
        """Load a video file into the player."""
        # Stop and clear any currently playing video first
        self.media_player.stop()
        self.media_player.setSource(QUrl())  # Clear old source
        
        # Small delay to ensure file is released (important when file was just overwritten)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(100, lambda: self._actually_load_video(video_path))
    
    def _actually_load_video(self, video_path: Path):
        """Actually load the video after clearing."""
        self.media_player.setSource(QUrl.fromLocalFile(str(video_path)))
        self.play_button.setEnabled(True)
        self.current_source = video_path
    
    def _switch_video(self, source: str):
        """Switch between raw and final video."""
        if not self.raw_button or not self.final_button:
            return  # Source buttons not available
        
        if source == "raw" and self.raw_video_path:
            self.raw_button.setChecked(True)
            self.final_button.setChecked(False)
            self._load_video(self.raw_video_path)
        elif source == "final" and self.final_video_path:
            self.final_button.setChecked(True)
            self.raw_button.setChecked(False)
            self._load_video(self.final_video_path)
    
    def _toggle_play(self):
        """Toggle play/pause."""
        if self.media_player.playbackState() == QMediaPlayer.PlayingState:
            self.media_player.pause()
            self.play_button.setText("▶ Play")
        else:
            self.media_player.play()
            self.play_button.setText("⏸ Pause")
    
    @Slot(int)
    def _on_position_changed(self, position):
        """Update position slider and label."""
        self.position_slider.setValue(position)
        self.position_label.setText(self._format_time(position))
    
    @Slot(int)
    def _on_duration_changed(self, duration):
        """Update duration slider range and label."""
        self.position_slider.setRange(0, duration)
        self.duration_label.setText(self._format_time(duration))
    
    @Slot(int)
    def _set_position(self, position):
        """Seek to position."""
        self.media_player.setPosition(position)
    
    def _format_time(self, ms: int) -> str:
        """Format milliseconds as MM:SS."""
        seconds = ms // 1000
        minutes = seconds // 60
        seconds = seconds % 60
        return f"{minutes:02d}:{seconds:02d}"
    
    def clear(self):
        """Clear the player."""
        self.media_player.stop()
        self.media_player.setSource(QUrl())
        self.play_button.setEnabled(False)
        self.play_button.setText("▶ Play")
        
        if self.raw_button:
            self.raw_button.setEnabled(False)
            self.raw_button.setChecked(False)
        if self.final_button:
            self.final_button.setEnabled(False)
            self.final_button.setChecked(False)
        
        self.raw_video_path = None
        self.final_video_path = None
        self.current_source = None
        self.position_slider.setValue(0)
        self.position_label.setText("00:00")
        self.duration_label.setText("00:00")


