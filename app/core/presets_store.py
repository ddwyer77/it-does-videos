"""Prompt presets storage and management."""

import json
from pathlib import Path
from typing import List, Dict, Optional
from datetime import datetime


class PresetsStore:
    """Manages global prompt presets stored in JSON file."""
    
    def __init__(self):
        self.config_dir = Path.home() / ".batch_video_builder"
        self.presets_file = self.config_dir / "prompts.json"
        self._ensure_config_dir()
    
    def _ensure_config_dir(self):
        """Ensure config directory exists with proper permissions."""
        if not self.config_dir.exists():
            self.config_dir.mkdir(parents=True, exist_ok=True)
            self.config_dir.chmod(0o700)
    
    def load_presets(self) -> List[Dict[str, str]]:
        """
        Load presets from JSON file.
        
        Returns:
            List of preset dicts with 'name', 'text', 'updated_at'
        """
        if not self.presets_file.exists():
            return []
        
        try:
            with open(self.presets_file, 'r') as f:
                data = json.load(f)
                return data.get('presets', [])
        except Exception as e:
            print(f"Error loading presets: {e}")
            return []
    
    def save_presets(self, presets: List[Dict[str, str]]) -> bool:
        """
        Save presets to JSON file atomically.
        
        Args:
            presets: List of preset dicts
            
        Returns:
            True if successful
        """
        try:
            data = {'presets': presets}
            
            # Write to temp file first
            temp_file = self.presets_file.with_suffix('.tmp')
            with open(temp_file, 'w') as f:
                json.dump(data, f, indent=2)
            
            # Atomic replace
            temp_file.replace(self.presets_file)
            self.presets_file.chmod(0o600)
            
            return True
        except Exception as e:
            print(f"Error saving presets: {e}")
            return False
    
    def add_preset(self, name: str, text: str) -> bool:
        """Add or update a preset."""
        presets = self.load_presets()
        
        # Check if preset with this name exists
        existing_index = next((i for i, p in enumerate(presets) if p['name'] == name), None)
        
        preset_data = {
            'name': name,
            'text': text,
            'updated_at': datetime.now().isoformat()
        }
        
        if existing_index is not None:
            presets[existing_index] = preset_data
        else:
            presets.append(preset_data)
        
        return self.save_presets(presets)
    
    def delete_preset(self, name: str) -> bool:
        """Delete a preset by name."""
        presets = self.load_presets()
        presets = [p for p in presets if p['name'] != name]
        return self.save_presets(presets)
    
    def rename_preset(self, old_name: str, new_name: str) -> bool:
        """Rename a preset."""
        presets = self.load_presets()
        
        # Check if new name already exists
        if any(p['name'] == new_name for p in presets):
            return False
        
        for preset in presets:
            if preset['name'] == old_name:
                preset['name'] = new_name
                preset['updated_at'] = datetime.now().isoformat()
                break
        
        return self.save_presets(presets)
    
    def get_preset(self, name: str) -> Optional[str]:
        """Get preset text by name."""
        presets = self.load_presets()
        for preset in presets:
            if preset['name'] == name:
                return preset['text']
        return None



