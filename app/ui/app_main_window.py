"""Main application window shell with sidebar navigation."""

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QListWidget, QStackedWidget, QLabel, QLineEdit,
    QPushButton, QGroupBox, QMessageBox, QListWidgetItem
)
from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QIcon

from ..core.settings_store import SettingsStore
from ..core.ffmpeg_mux import check_ffmpeg_installed
from .pages.batch_page import BatchPage
from .pages.single_page import SinglePage
from .pages.lyrics_page import LyricsPage


class AppMainWindow(QMainWindow):
    """Main application window with sidebar navigation."""
    
    def __init__(self):
        super().__init__()
        
        self.setWindowTitle("Dan's Video Thing")
        self.setMinimumSize(1000, 750)
        self.resize(1100, 850)
        
        # Settings store
        self.settings_store = SettingsStore()
        
        # Setup UI
        self._setup_ui()
        
        # Check ffmpeg
        self._check_ffmpeg()
        
        # Restore last mode
        last_mode = self.settings_store.get_last_mode()
        if last_mode == "batch":
            self.sidebar.setCurrentRow(1)
        elif last_mode == "lyrics":
            self.sidebar.setCurrentRow(2)
        else:
            self.sidebar.setCurrentRow(0)  # Default to single
    
    def _setup_ui(self):
        """Setup the user interface."""
        central = QWidget()
        self.setCentralWidget(central)
        
        main_layout = QVBoxLayout(central)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # === Header with API Token ===
        header = QGroupBox("Replicate API Token")
        header_layout = QHBoxLayout()
        
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.Password)
        self.token_edit.setPlaceholderText("Enter your Replicate API token")
        
        # Load saved token
        saved_token = self.settings_store.get_token()
        self.token_edit.setText(saved_token)
        
        self.token_edit.textChanged.connect(self._on_token_changed)
        header_layout.addWidget(self.token_edit, 1)
        
        self.test_token_btn = QPushButton("Test Token")
        self.test_token_btn.clicked.connect(self._test_token)
        header_layout.addWidget(self.test_token_btn)
        
        header.setLayout(header_layout)
        main_layout.addWidget(header)
        
        # === Content Area (Sidebar + Pages) ===
        content_layout = QHBoxLayout()
        content_layout.setSpacing(0)
        
        # Sidebar
        self.sidebar = QListWidget()
        self.sidebar.setMaximumWidth(150)
        self.sidebar.setMinimumWidth(120)
        
        # Add sidebar items
        single_item = QListWidgetItem("Single")
        single_item.setTextAlignment(Qt.AlignCenter)
        self.sidebar.addItem(single_item)
        
        batch_item = QListWidgetItem("Batch")
        batch_item.setTextAlignment(Qt.AlignCenter)
        self.sidebar.addItem(batch_item)
        
        lyrics_item = QListWidgetItem("Lyrics")
        lyrics_item.setTextAlignment(Qt.AlignCenter)
        self.sidebar.addItem(lyrics_item)
        
        self.sidebar.setCurrentRow(0)
        self.sidebar.currentRowChanged.connect(self._on_mode_changed)
        
        content_layout.addWidget(self.sidebar)
        
        # Stacked widget for pages
        self.pages = QStackedWidget()
        
        # Create pages (passing token provider)
        self.single_page = SinglePage(token_provider=self._get_token)
        self.batch_page = BatchPage(token_provider=self._get_token)
        self.lyrics_page = LyricsPage(token_provider=self._get_token)
        
        self.pages.addWidget(self.single_page)  # Index 0
        self.pages.addWidget(self.batch_page)   # Index 1
        self.pages.addWidget(self.lyrics_page)  # Index 2
        
        content_layout.addWidget(self.pages, 1)
        
        main_layout.addLayout(content_layout)
        
        # Make batch_page accessible for Single page's "Apply to Batch" button
        self.single_page.parent = lambda: self
    
    def _get_token(self) -> str:
        """Get the current API token."""
        token = self.token_edit.text().strip()
        # Remove any potential hidden characters
        token = ''.join(c for c in token if c.isprintable())
        return token
    
    @Slot(int)
    def _on_mode_changed(self, index: int):
        """Handle sidebar selection change."""
        self.pages.setCurrentIndex(index)
        
        # Save last mode
        if index == 0:
            mode = "single"
        elif index == 1:
            mode = "batch"
        elif index == 2:
            mode = "lyrics"
        else:
            mode = "single"
        
        self.settings_store.save_last_mode(mode)
    
    @Slot()
    def _on_token_changed(self):
        """Handle token text change."""
        # Auto-save token with sanitization
        token = self.token_edit.text().strip()
        # Remove any potential hidden characters  
        token = ''.join(c for c in token if c.isprintable())
        if token:
            self.settings_store.save_token(token)
    
    def _test_token(self):
        """Test the Replicate API token."""
        token = self.token_edit.text().strip()
        if not token:
            QMessageBox.warning(self, "No Token", "Please enter an API token first.")
            return
        
        self.test_token_btn.setEnabled(False)
        self.test_token_btn.setText("Testing...")
        
        from ..core.replicate_client import ReplicateClient
        
        try:
            client = ReplicateClient(token)
            success, error = client.test_connection()
            
            if success:
                QMessageBox.information(
                    self,
                    "Token Valid",
                    "API token is valid and working!"
                )
                self.settings_store.save_token(token)
            else:
                QMessageBox.warning(
                    self,
                    "Token Invalid",
                    f"Token validation failed:\n{error}"
                )
        except Exception as e:
            QMessageBox.critical(
                self,
                "Test Failed",
                f"Unexpected error:\n{str(e)}"
            )
        finally:
            self.test_token_btn.setEnabled(True)
            self.test_token_btn.setText("Test Token")
    
    def _check_ffmpeg(self):
        """Check if ffmpeg is installed."""
        is_installed, message = check_ffmpeg_installed()
        if not is_installed:
            # Log to all pages
            if hasattr(self.single_page, '_log'):
                self.single_page._log(f"WARNING: {message}")
            if hasattr(self.batch_page, '_log'):
                self.batch_page._log(f"WARNING: {message}")
            if hasattr(self.lyrics_page, '_log'):
                self.lyrics_page._log(f"WARNING: {message}")
            
            QMessageBox.warning(
                self,
                "FFmpeg Not Found",
                f"{message}\n\nVideo rendering will not work until ffmpeg is installed.\n\n"
                "Install with: brew install ffmpeg"
            )
        else:
            # Log success to all pages
            if hasattr(self.single_page, '_log'):
                self.single_page._log(f"FFmpeg found: {message}")
            if hasattr(self.batch_page, '_log'):
                self.batch_page._log(f"FFmpeg found: {message}")
            if hasattr(self.lyrics_page, '_log'):
                self.lyrics_page._log(f"FFmpeg found: {message}")

