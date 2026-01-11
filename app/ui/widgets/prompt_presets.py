"""Prompt presets widget for saving and managing prompts."""

from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QComboBox, QPushButton, QInputDialog,
    QMessageBox
)
from PySide6.QtCore import Signal

from ...core.presets_store import PresetsStore


class PromptPresetsWidget(QWidget):
    """Widget for managing prompt presets."""
    
    preset_selected = Signal(str)  # Emitted when a preset is selected (with preset text)
    
    def __init__(self):
        super().__init__()
        
        self.presets_store = PresetsStore()
        
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        
        # Preset dropdown
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("(None)")
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        layout.addWidget(self.preset_combo)
        
        # Save button
        self.save_button = QPushButton("Save")
        self.save_button.setToolTip("Save current prompt as preset")
        self.save_button.clicked.connect(self._on_save_preset)
        layout.addWidget(self.save_button)
        
        # Rename button
        self.rename_button = QPushButton("Rename")
        self.rename_button.setToolTip("Rename selected preset")
        self.rename_button.clicked.connect(self._on_rename_preset)
        self.rename_button.setEnabled(False)
        layout.addWidget(self.rename_button)
        
        # Delete button
        self.delete_button = QPushButton("Delete")
        self.delete_button.setToolTip("Delete selected preset")
        self.delete_button.clicked.connect(self._on_delete_preset)
        self.delete_button.setEnabled(False)
        layout.addWidget(self.delete_button)
        
        layout.addStretch()
        self.setLayout(layout)
        
        # Load presets
        self.refresh_presets()
    
    def refresh_presets(self):
        """Reload presets from store and update combo box."""
        current_selection = self.preset_combo.currentText()
        
        self.preset_combo.clear()
        self.preset_combo.addItem("(None)")
        
        presets = self.presets_store.load_presets()
        for preset in presets:
            self.preset_combo.addItem(preset['name'])
        
        # Restore selection if it still exists
        index = self.preset_combo.findText(current_selection)
        if index >= 0:
            self.preset_combo.setCurrentIndex(index)
    
    def _on_preset_changed(self, index):
        """Handle preset selection change."""
        preset_name = self.preset_combo.currentText()
        
        # Enable/disable rename and delete buttons
        is_valid_preset = preset_name != "(None)"
        self.rename_button.setEnabled(is_valid_preset)
        self.delete_button.setEnabled(is_valid_preset)
        
        # Emit signal with preset text
        if is_valid_preset:
            preset_text = self.presets_store.get_preset(preset_name)
            if preset_text:
                self.preset_selected.emit(preset_text)
    
    def _on_save_preset(self):
        """Save current prompt as preset."""
        # Get current prompt text from parent (will be connected by parent)
        # For now, just ask for name
        name, ok = QInputDialog.getText(
            self,
            "Save Preset",
            "Preset name:"
        )
        
        if ok and name:
            # Check if preset exists
            existing_preset = self.presets_store.get_preset(name)
            if existing_preset:
                reply = QMessageBox.question(
                    self,
                    "Preset Exists",
                    f"Preset '{name}' already exists. Overwrite?",
                    QMessageBox.Yes | QMessageBox.No
                )
                if reply == QMessageBox.No:
                    return
            
            # Signal parent to provide the prompt text
            # Parent should call save_preset_with_text(name, text)
            self._pending_preset_name = name
            # Emit a custom signal for parent to handle
            # For now, we'll add a public method that parent calls
    
    def save_preset_with_text(self, name: str, text: str):
        """Save preset with given name and text (called by parent)."""
        if not text.strip():
            QMessageBox.warning(self, "Empty Prompt", "Cannot save empty prompt as preset.")
            return False
        
        success = self.presets_store.add_preset(name, text)
        if success:
            self.refresh_presets()
            # Select the newly saved preset
            index = self.preset_combo.findText(name)
            if index >= 0:
                self.preset_combo.setCurrentIndex(index)
            return True
        else:
            QMessageBox.critical(self, "Error", "Failed to save preset.")
            return False
    
    def _on_rename_preset(self):
        """Rename selected preset."""
        old_name = self.preset_combo.currentText()
        if old_name == "(None)":
            return
        
        new_name, ok = QInputDialog.getText(
            self,
            "Rename Preset",
            "New name:",
            text=old_name
        )
        
        if ok and new_name and new_name != old_name:
            # Check if new name already exists
            if self.presets_store.get_preset(new_name):
                QMessageBox.warning(
                    self,
                    "Name Exists",
                    f"Preset '{new_name}' already exists."
                )
                return
            
            success = self.presets_store.rename_preset(old_name, new_name)
            if success:
                self.refresh_presets()
                # Select the renamed preset
                index = self.preset_combo.findText(new_name)
                if index >= 0:
                    self.preset_combo.setCurrentIndex(index)
            else:
                QMessageBox.critical(self, "Error", "Failed to rename preset.")
    
    def _on_delete_preset(self):
        """Delete selected preset."""
        preset_name = self.preset_combo.currentText()
        if preset_name == "(None)":
            return
        
        reply = QMessageBox.question(
            self,
            "Delete Preset",
            f"Delete preset '{preset_name}'?",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            success = self.presets_store.delete_preset(preset_name)
            if success:
                self.refresh_presets()
                self.preset_combo.setCurrentIndex(0)  # Select (None)
            else:
                QMessageBox.critical(self, "Error", "Failed to delete preset.")
    
    def get_pending_preset_name(self) -> str:
        """Get the pending preset name (for save operation)."""
        return getattr(self, '_pending_preset_name', '')



