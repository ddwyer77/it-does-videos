"""Application settings storage and management."""

import json
from pathlib import Path
from typing import Dict, Any, Optional
from dataclasses import dataclass, asdict


@dataclass
class SingleSettings:
    """Settings for Single mode."""
    prompt: str = ""
    audio_length_behavior: str = "loop_audio"
    loop_video_for_long_audio: bool = False
    long_audio_mode: str = "duplicate_reverse"
    video_cost_override: Optional[float] = None
    output_folder: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'SingleSettings':
        return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})


@dataclass
class BatchSettings:
    """Settings for Batch mode (subset of JobConfig for persistence)."""
    prompt: str = ""
    audio_mode: str = "random_1to1"
    audio_length_behavior: str = "loop_audio"
    loop_video_for_long_audio: bool = False
    long_audio_mode: str = "duplicate_reverse"
    simple_output: bool = False
    expand_concurrency: int = 2
    video_concurrency: int = 1
    mux_concurrency: int = 2
    video_cost_override: Optional[float] = None
    images_folder: str = ""
    audios_folder: str = ""
    output_folder: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'BatchSettings':
        return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})


@dataclass
class LyricsSettings:
    """Settings for Lyrics mode - simplified for 2-step workflow."""
    # Base output folder for all lyrics projects (not shown in UI)
    base_output_folder: str = "~/Movies/BatchVideoBuilder/Lyrics"
    
    # Hard-coded format (not shown in UI)
    # 9:16, 1080x1920, 30fps, always render both white MP4 + alpha MOV
    
    # Phrase segmentation (internal, not exposed in UI currently)
    pause_gap_threshold: float = 0.6
    max_words_per_phrase: int = 7
    punctuation_phrase_breaks: bool = True
    
    # Typography (internal, not exposed in UI currently)
    font_name: str = "Arial Narrow"
    scale_x: int = 90
    blur: float = 0.9
    margin_l: int = 120
    margin_t: int = 180
    margin_r: int = 120
    margin_b: int = 180
    ass_alignment: int = 5  # 5 = middle-center
    
    # Deprecated/removed fields kept for backward compatibility during migration
    output_folder: str = ""  # Deprecated, use base_output_folder
    aspect_ratio: str = "9:16"  # Now hardcoded
    resolution: str = "1080x1920"  # Now hardcoded
    fps: int = 30  # Now hardcoded
    background_mode: str = "white"  # Removed
    render_type: str = "standalone"  # Removed
    language: str = "auto"  # Now always auto
    include_audio_in_overlay: bool = True  # Now always True
    separator_model: str = "demucs"  # Now hardcoded
    transcription_model: str = "openai_whisper"  # Now hardcoded
    loop_background_if_short: bool = True  # Removed (no burn-on-bg)
    audio_source: str = "input_audio"  # Now always input_audio
    guidance_enabled: bool = False  # Deprecated, always use guidance now
    guidance_text: str = ""  # User input, not persisted
    guidance_show_probabilities: bool = False  # Now always False
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LyricsSettings':
        # Backward compatibility: filter to known fields only
        valid_fields = {k: v for k, v in data.items() if k in cls.__annotations__}
        # Create instance with defaults, then update with valid fields
        instance = cls()
        for key, value in valid_fields.items():
            setattr(instance, key, value)
        return instance


class SettingsStore:
    """Manages application settings stored in JSON file."""
    
    def __init__(self):
        self.config_dir = Path.home() / ".batch_video_builder"
        self.settings_file = self.config_dir / "config.json"
        self._ensure_config_dir()
    
    def _ensure_config_dir(self):
        """Ensure config directory exists with proper permissions."""
        if not self.config_dir.exists():
            self.config_dir.mkdir(parents=True, exist_ok=True)
            self.config_dir.chmod(0o700)
    
    def load_settings(self) -> Dict[str, Any]:
        """Load all settings from JSON file."""
        if not self.settings_file.exists():
            return self._get_default_settings()
        
        try:
            with open(self.settings_file, 'r') as f:
                data = json.load(f)
                # Merge with defaults to handle new settings
                defaults = self._get_default_settings()
                defaults.update(data)
                return defaults
        except Exception as e:
            print(f"Error loading settings: {e}")
            return self._get_default_settings()
    
    def _get_default_settings(self) -> Dict[str, Any]:
        """Get default settings structure."""
        default_lyrics_output = str(Path.home() / "Movies" / "BatchVideoBuilder" / "Lyrics")
        lyrics_settings = LyricsSettings()
        lyrics_settings.output_folder = default_lyrics_output
        
        return {
            'replicate_token': '',
            'last_mode': 'single',
            'single': SingleSettings().to_dict(),
            'batch': BatchSettings().to_dict(),
            'lyrics': lyrics_settings.to_dict()
        }
    
    def save_settings(self, settings: Dict[str, Any]) -> bool:
        """Save settings to JSON file atomically."""
        try:
            # Write to temp file first
            temp_file = self.settings_file.with_suffix('.tmp')
            with open(temp_file, 'w') as f:
                json.dump(settings, f, indent=2)
            
            # Atomic replace
            temp_file.replace(self.settings_file)
            self.settings_file.chmod(0o600)
            
            return True
        except Exception as e:
            print(f"Error saving settings: {e}")
            return False
    
    def get_token(self) -> str:
        """Get Replicate API token."""
        settings = self.load_settings()
        token = settings.get('replicate_token', '')
        # Strip whitespace to handle paste issues
        return token.strip() if token else ''
    
    def save_token(self, token: str) -> bool:
        """Save Replicate API token."""
        settings = self.load_settings()
        # Strip whitespace when saving to prevent paste issues
        settings['replicate_token'] = token.strip() if token else ''
        return self.save_settings(settings)
    
    def get_last_mode(self) -> str:
        """Get last selected mode (single or batch)."""
        settings = self.load_settings()
        return settings.get('last_mode', 'single')
    
    def save_last_mode(self, mode: str) -> bool:
        """Save last selected mode."""
        settings = self.load_settings()
        settings['last_mode'] = mode
        return self.save_settings(settings)
    
    def get_single_settings(self) -> SingleSettings:
        """Get Single mode settings."""
        settings = self.load_settings()
        return SingleSettings.from_dict(settings.get('single', {}))
    
    def save_single_settings(self, single_settings: SingleSettings) -> bool:
        """Save Single mode settings."""
        settings = self.load_settings()
        settings['single'] = single_settings.to_dict()
        return self.save_settings(settings)
    
    def get_batch_settings(self) -> BatchSettings:
        """Get Batch mode settings."""
        settings = self.load_settings()
        return BatchSettings.from_dict(settings.get('batch', {}))
    
    def save_batch_settings(self, batch_settings: BatchSettings) -> bool:
        """Save Batch mode settings."""
        settings = self.load_settings()
        settings['batch'] = batch_settings.to_dict()
        return self.save_settings(settings)
    
    def get_lyrics_settings(self) -> 'LyricsSettings':
        """Get Lyrics mode settings."""
        settings = self.load_settings()
        return LyricsSettings.from_dict(settings.get('lyrics', {}))
    
    def save_lyrics_settings(self, lyrics_settings: 'LyricsSettings') -> bool:
        """Save Lyrics mode settings."""
        settings = self.load_settings()
        settings['lyrics'] = lyrics_settings.to_dict()
        return self.save_settings(settings)


