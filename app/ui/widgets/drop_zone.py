"""Drag-and-drop file widget."""

from pathlib import Path
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QFileDialog
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent


class DropZone(QWidget):
    """Widget for drag-and-drop file selection with click-to-browse fallback."""
    
    file_dropped = Signal(Path)  # Emitted when a file is selected
    
    def __init__(self, label_text: str = "Drop file here", file_filter: str = "All Files (*)"):
        super().__init__()
        self.file_filter = file_filter
        self.current_file = None
        
        # Enable drag and drop
        self.setAcceptDrops(True)
        
        # Setup UI
        layout = QVBoxLayout()
        
        self.label = QLabel(label_text)
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setWordWrap(True)
        self.label.setStyleSheet("""
            QLabel {
                border: 2px dashed #888;
                border-radius: 8px;
                padding: 20px;
                background-color: #f8f8f8;
                font-size: 12px;
                color: #666;
            }
        """)
        
        layout.addWidget(self.label)
        self.setLayout(layout)
        
        # Make clickable
        self.label.mousePressEvent = self._on_click
    
    def dragEnterEvent(self, event: QDragEnterEvent):
        """Handle drag enter - accept if files are dragged."""
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.label.setStyleSheet("""
                QLabel {
                    border: 2px dashed #4CAF50;
                    border-radius: 8px;
                    padding: 20px;
                    background-color: #e8f5e9;
                    font-size: 12px;
                    color: #2e7d32;
                }
            """)
    
    def dragLeaveEvent(self, event):
        """Handle drag leave."""
        self._reset_style()
    
    def dropEvent(self, event: QDropEvent):
        """Handle drop - extract file path and emit signal."""
        urls = event.mimeData().urls()
        if urls:
            file_path = Path(urls[0].toLocalFile())
            self.set_file(file_path)
            event.acceptProposedAction()
        self._reset_style()
    
    def _on_click(self, event):
        """Handle click - open file dialog."""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select File",
            str(Path.home()),
            self.file_filter
        )
        
        if file_path:
            self.set_file(Path(file_path))
    
    def set_file(self, file_path: Path):
        """Set the current file and update UI."""
        self.current_file = file_path
        self.label.setText(f"📄 {file_path.name}")
        self.file_dropped.emit(file_path)
    
    def clear(self):
        """Clear the current file."""
        self.current_file = None
        self.label.setText("Drop file here\nor click to browse")
        self._reset_style()
    
    def _reset_style(self):
        """Reset to default style."""
        self.label.setStyleSheet("""
            QLabel {
                border: 2px dashed #888;
                border-radius: 8px;
                padding: 20px;
                background-color: #f8f8f8;
                font-size: 12px;
                color: #666;
            }
        """)
    
    def get_file(self) -> Path:
        """Get the current file path."""
        return self.current_file



