"""Custom UI widgets for the application."""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QTextEdit, QSlider, QCheckBox, QRadioButton,
    QGroupBox, QFileDialog, QComboBox, QDoubleSpinBox
)
from PySide6.QtCore import Qt, Signal
from pathlib import Path
from typing import Optional


class FolderSelector(QWidget):
    """Widget for selecting a folder with browse button."""
    
    folder_changed = Signal(object)  # Emits Path or None
    
    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self.folder_path: Optional[Path] = None
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        # Label
        self.label = QLabel(label)
        self.label.setMinimumWidth(100)
        layout.addWidget(self.label)
        
        # Path display
        self.path_edit = QLineEdit()
        self.path_edit.setReadOnly(True)
        self.path_edit.setPlaceholderText("No folder selected")
        layout.addWidget(self.path_edit, 1)
        
        # Browse button
        self.browse_btn = QPushButton("Browse...")
        self.browse_btn.clicked.connect(self._browse)
        layout.addWidget(self.browse_btn)
    
    def _browse(self):
        """Open folder browser dialog."""
        folder = QFileDialog.getExistingDirectory(
            self,
            f"Select {self.label.text()}",
            str(self.folder_path) if self.folder_path else ""
        )
        
        if folder:
            self.set_folder(Path(folder))
    
    def set_folder(self, path: Optional[Path]):
        """Set the folder path programmatically."""
        self.folder_path = path
        if path:
            self.path_edit.setText(str(path))
        else:
            self.path_edit.clear()
        self.folder_changed.emit(path)
    
    def get_folder(self) -> Optional[Path]:
        """Get the current folder path."""
        return self.folder_path


class FileSelector(QWidget):
    """Widget for selecting a single file with browse button."""
    
    file_changed = Signal(object)  # Emits Path or None
    
    def __init__(self, label: str, file_filter: str = "All Files (*)", parent=None):
        super().__init__(parent)
        self.file_path: Optional[Path] = None
        self.file_filter = file_filter
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        # Label
        self.label = QLabel(label)
        self.label.setMinimumWidth(100)
        layout.addWidget(self.label)
        
        # Path display
        self.path_edit = QLineEdit()
        self.path_edit.setReadOnly(True)
        self.path_edit.setPlaceholderText("No file selected")
        layout.addWidget(self.path_edit, 1)
        
        # Browse button
        self.browse_btn = QPushButton("Browse...")
        self.browse_btn.clicked.connect(self._browse)
        layout.addWidget(self.browse_btn)
    
    def _browse(self):
        """Open file browser dialog."""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            f"Select {self.label.text()}",
            str(self.file_path.parent) if self.file_path else "",
            self.file_filter
        )
        
        if file_path:
            self.set_file(Path(file_path))
    
    def set_file(self, path: Optional[Path]):
        """Set the file path programmatically."""
        self.file_path = path
        if path:
            self.path_edit.setText(str(path))
        else:
            self.path_edit.clear()
        self.file_changed.emit(path)
    
    def get_file(self) -> Optional[Path]:
        """Get the current file path."""
        return self.file_path


class CollapsibleSection(QWidget):
    """A collapsible section widget."""
    
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        
        # Main layout
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        
        # Toggle button
        self.toggle_btn = QPushButton(f"{title} ▾")
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setChecked(False)
        self.toggle_btn.clicked.connect(self._toggle)
        main_layout.addWidget(self.toggle_btn)
        
        # Content widget (initially hidden)
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_widget.setVisible(False)
        main_layout.addWidget(self.content_widget)
        
        self.title = title
    
    def _toggle(self, checked: bool):
        """Toggle visibility of content."""
        self.content_widget.setVisible(checked)
        arrow = "▴" if checked else "▾"
        self.toggle_btn.setText(f"{self.title} {arrow}")
    
    def add_widget(self, widget: QWidget):
        """Add a widget to the collapsible content."""
        self.content_layout.addWidget(widget)
    
    def add_layout(self, layout):
        """Add a layout to the collapsible content."""
        self.content_layout.addLayout(layout)


class LabeledSlider(QWidget):
    """Slider with label and value display."""
    
    value_changed = Signal(int)
    
    def __init__(self, label: str, min_val: int, max_val: int, default: int, parent=None):
        super().__init__(parent)
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        # Label
        self.label = QLabel(label)
        self.label.setMinimumWidth(150)
        layout.addWidget(self.label)
        
        # Slider
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setMinimum(min_val)
        self.slider.setMaximum(max_val)
        self.slider.setValue(default)
        self.slider.valueChanged.connect(self._on_value_changed)
        layout.addWidget(self.slider, 1)
        
        # Value label
        self.value_label = QLabel(str(default))
        self.value_label.setMinimumWidth(30)
        layout.addWidget(self.value_label)
    
    def _on_value_changed(self, value: int):
        """Update value label and emit signal."""
        self.value_label.setText(str(value))
        self.value_changed.emit(value)
    
    def value(self) -> int:
        """Get current value."""
        return self.slider.value()
    
    def set_value(self, value: int):
        """Set value programmatically."""
        self.slider.setValue(value)

