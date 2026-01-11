"""
Data models for Lyrics mode.
Canonical structures for word-level timestamped lyrics.
"""
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any
from pathlib import Path
import json


@dataclass
class WordToken:
    """A single word with timing information."""
    id: int
    text: str
    start: float
    end: float
    confidence: Optional[float] = None
    
    def duration(self) -> float:
        return self.end - self.start
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'WordToken':
        return cls(**data)


@dataclass
class Phrase:
    """A group of words forming a lyrical phrase."""
    id: int
    word_ids: List[int]
    start: float
    end: float
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Phrase':
        return cls(**data)


@dataclass
class PhraseLayout:
    """Layout information for a single phrase."""
    phrase_id: int
    lines_word_ids: List[List[int]]  # Each line is a list of word IDs
    font_size: int
    x: int
    y: int
    w: int
    h: int
    lines: List[str] = field(default_factory=list)  # Derived text (convenience)
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'PhraseLayout':
        # Backward compatibility: if lines_word_ids missing, create empty list
        if 'lines_word_ids' not in data:
            data = dict(data)
            data['lines_word_ids'] = []
        # Allow extra keys for forward compatibility
        valid_keys = {'phrase_id', 'lines_word_ids', 'font_size', 'x', 'y', 'w', 'h', 'lines'}
        filtered_data = {k: v for k, v in data.items() if k in valid_keys}
        return cls(**filtered_data)


@dataclass
class LayoutInfo:
    """Complete layout information for all phrases."""
    target: Dict[str, int]  # {"w": 1080, "h": 1920}
    margins: Dict[str, int]  # {"l": 120, "t": 180, "r": 120, "b": 180}
    phrases: List[PhraseLayout] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "target": self.target,
            "margins": self.margins,
            "phrases": [p.to_dict() for p in self.phrases]
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LayoutInfo':
        return cls(
            target=data["target"],
            margins=data["margins"],
            phrases=[PhraseLayout.from_dict(p) for p in data.get("phrases", [])]
        )


@dataclass
class LyricsProject:
    """Represents a complete lyrics project with all artifacts."""
    project_dir: Path
    audio_name: str
    
    # Paths to canonical files
    input_audio: Optional[Path] = None
    vocals_wav: Optional[Path] = None
    raw_whisper_json: Optional[Path] = None
    words_json: Optional[Path] = None
    phrases_json: Optional[Path] = None
    layout_json: Optional[Path] = None
    ass_file: Optional[Path] = None
    rendered_videos: List[Path] = field(default_factory=list)
    
    def __post_init__(self):
        """Create project directory structure."""
        self.project_dir.mkdir(parents=True, exist_ok=True)
        (self.project_dir / "input").mkdir(exist_ok=True)
        (self.project_dir / "stems").mkdir(exist_ok=True)
        (self.project_dir / "transcript").mkdir(exist_ok=True)
        (self.project_dir / "layout").mkdir(exist_ok=True)
        (self.project_dir / "subtitles").mkdir(exist_ok=True)
        (self.project_dir / "renders").mkdir(exist_ok=True)
        (self.project_dir / "logs").mkdir(exist_ok=True)
    
    def get_input_dir(self) -> Path:
        return self.project_dir / "input"
    
    def get_stems_dir(self) -> Path:
        return self.project_dir / "stems"
    
    def get_transcript_dir(self) -> Path:
        return self.project_dir / "transcript"
    
    def get_layout_dir(self) -> Path:
        return self.project_dir / "layout"
    
    def get_subtitles_dir(self) -> Path:
        return self.project_dir / "subtitles"
    
    def get_renders_dir(self) -> Path:
        return self.project_dir / "renders"
    
    def get_logs_dir(self) -> Path:
        return self.project_dir / "logs"
    
    def load_words(self) -> List[WordToken]:
        """Load words from words.json."""
        if not self.words_json or not self.words_json.exists():
            return []
        with open(self.words_json, 'r') as f:
            data = json.load(f)
        return [WordToken.from_dict(w) for w in data.get("words", [])]
    
    def save_words(self, words: List[WordToken]):
        """Save words to words.json."""
        self.words_json = self.get_transcript_dir() / "words.json"
        with open(self.words_json, 'w') as f:
            json.dump({"words": [w.to_dict() for w in words]}, f, indent=2)
    
    def load_phrases(self) -> List[Phrase]:
        """Load phrases from phrases.json."""
        if not self.phrases_json or not self.phrases_json.exists():
            return []
        with open(self.phrases_json, 'r') as f:
            data = json.load(f)
        return [Phrase.from_dict(p) for p in data.get("phrases", [])]
    
    def save_phrases(self, phrases: List[Phrase]):
        """Save phrases to phrases.json."""
        self.phrases_json = self.get_transcript_dir() / "phrases.json"
        with open(self.phrases_json, 'w') as f:
            json.dump({"phrases": [p.to_dict() for p in phrases]}, f, indent=2)
    
    def load_layout(self) -> Optional[LayoutInfo]:
        """Load layout from layout.json."""
        if not self.layout_json or not self.layout_json.exists():
            return None
        with open(self.layout_json, 'r') as f:
            data = json.load(f)
        return LayoutInfo.from_dict(data)
    
    def save_layout(self, layout: LayoutInfo):
        """Save layout to layout.json."""
        self.layout_json = self.get_layout_dir() / "layout.json"
        with open(self.layout_json, 'w') as f:
            json.dump(layout.to_dict(), f, indent=2)
    
    def get_manifest_path(self) -> Path:
        """Get path to project manifest."""
        return self.project_dir / "project.json"
    
    def save_manifest(self, metadata: Dict[str, Any]):
        """Save project manifest with settings snapshot and metadata."""
        from datetime import datetime
        
        manifest = {
            "project_name": self.audio_name,
            "created_at": metadata.get("created_at", datetime.now().isoformat()),
            "last_updated": datetime.now().isoformat(),
            "settings": metadata.get("settings", {}),
            "model_slugs": metadata.get("model_slugs", {}),
            "prediction_ids": metadata.get("prediction_ids", {}),
            "files": {
                "input_audio": str(self.input_audio.relative_to(self.project_dir)) if self.input_audio else None,
                "vocals_wav": str(self.vocals_wav.relative_to(self.project_dir)) if self.vocals_wav else None,
                "raw_whisper_json": str(self.raw_whisper_json.relative_to(self.project_dir)) if self.raw_whisper_json else None,
                "words_json": str(self.words_json.relative_to(self.project_dir)) if self.words_json else None,
                "phrases_json": str(self.phrases_json.relative_to(self.project_dir)) if self.phrases_json else None,
                "layout_json": str(self.layout_json.relative_to(self.project_dir)) if self.layout_json else None,
                "ass_file": str(self.ass_file.relative_to(self.project_dir)) if self.ass_file else None,
                "rendered_videos": [str(v.relative_to(self.project_dir)) for v in self.rendered_videos]
            }
        }
        
        with open(self.get_manifest_path(), 'w') as f:
            json.dump(manifest, f, indent=2)
    
    def load_manifest(self) -> Optional[Dict[str, Any]]:
        """Load project manifest."""
        manifest_path = self.get_manifest_path()
        if not manifest_path.exists():
            return None
        
        with open(manifest_path, 'r') as f:
            return json.load(f)
    
    @classmethod
    def from_manifest(cls, project_dir: Path) -> Optional['LyricsProject']:
        """Load existing project from manifest."""
        manifest_path = project_dir / "project.json"
        if not manifest_path.exists():
            return None
        
        with open(manifest_path, 'r') as f:
            manifest = json.load(f)
        
        project = cls(
            project_dir=project_dir,
            audio_name=manifest.get("project_name", project_dir.name)
        )
        
        # Restore file paths from manifest
        files = manifest.get("files", {})
        if files.get("input_audio"):
            project.input_audio = project_dir / files["input_audio"]
        if files.get("vocals_wav"):
            project.vocals_wav = project_dir / files["vocals_wav"]
        if files.get("raw_whisper_json"):
            project.raw_whisper_json = project_dir / files["raw_whisper_json"]
        if files.get("words_json"):
            project.words_json = project_dir / files["words_json"]
        if files.get("phrases_json"):
            project.phrases_json = project_dir / files["phrases_json"]
        if files.get("layout_json"):
            project.layout_json = project_dir / files["layout_json"]
        if files.get("ass_file"):
            project.ass_file = project_dir / files["ass_file"]
        if files.get("rendered_videos"):
            project.rendered_videos = [project_dir / v for v in files["rendered_videos"]]
        
        return project

