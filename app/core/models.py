"""Core data models for the batch video builder."""

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime


class JobStatus(Enum):
    """Status for each processing stage."""
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


@dataclass
class JobItem:
    """Represents a single item in the batch processing queue."""
    
    # Input
    image_path: Path
    assigned_audio_path: Optional[Path] = None
    
    # Output paths
    expanded_image_path: Optional[Path] = None
    raw_video_path: Optional[Path] = None
    final_video_path: Optional[Path] = None
    
    # Status tracking
    expand_status: JobStatus = JobStatus.QUEUED
    video_status: JobStatus = JobStatus.QUEUED
    mux_status: JobStatus = JobStatus.QUEUED
    
    # Error tracking
    expand_error: Optional[str] = None
    video_error: Optional[str] = None
    mux_error: Optional[str] = None
    
    # Metadata
    expand_prediction_id: Optional[str] = None
    video_prediction_id: Optional[str] = None
    video_predict_time: Optional[float] = None  # seconds
    
    def get_base_name(self) -> str:
        """Get the base filename without extension."""
        return self.image_path.stem
    
    def has_failed(self) -> bool:
        """Check if any stage has failed."""
        return any(status == JobStatus.FAILED for status in [
            self.expand_status, self.video_status, self.mux_status
        ])
    
    def is_complete(self) -> bool:
        """Check if all stages are done or skipped."""
        return all(status in [JobStatus.DONE, JobStatus.SKIPPED] for status in [
            self.expand_status, self.video_status, self.mux_status
        ])
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary."""
        return {
            'image_path': str(self.image_path),
            'assigned_audio_path': str(self.assigned_audio_path) if self.assigned_audio_path else None,
            'expanded_image_path': str(self.expanded_image_path) if self.expanded_image_path else None,
            'raw_video_path': str(self.raw_video_path) if self.raw_video_path else None,
            'final_video_path': str(self.final_video_path) if self.final_video_path else None,
            'expand_status': self.expand_status.value,
            'video_status': self.video_status.value,
            'mux_status': self.mux_status.value,
            'expand_error': self.expand_error,
            'video_error': self.video_error,
            'mux_error': self.mux_error,
            'expand_prediction_id': self.expand_prediction_id,
            'video_prediction_id': self.video_prediction_id,
            'video_predict_time': self.video_predict_time,
        }


class AudioMode(Enum):
    """Audio assignment mode."""
    RANDOM_ONE_TO_ONE = "random_1to1"
    SINGLE_FOR_ALL = "single_for_all"


class AudioLengthBehavior(Enum):
    """What to do when audio is shorter than video."""
    LOOP_AUDIO = "loop_audio"
    TRIM_VIDEO = "trim_video"


class LongAudioMode(Enum):
    """What to do when audio is longer than video (10s)."""
    DUPLICATE_REVERSE = "duplicate_reverse"  # Duplicate and reverse original video
    DOUBLE_GENERATION = "double_generation"  # Generate second video from last frame


@dataclass
class JobConfig:
    """Configuration for a batch job."""
    
    # Folders
    images_folder: Path
    audios_folder: Optional[Path]
    output_folder: Path
    
    # Replicate
    replicate_token: str
    prompt: str
    
    # Audio settings
    audio_mode: AudioMode = AudioMode.RANDOM_ONE_TO_ONE
    single_audio_path: Optional[Path] = None
    audio_length_behavior: AudioLengthBehavior = AudioLengthBehavior.LOOP_AUDIO
    loop_video_for_long_audio: bool = False  # Enable long audio handling
    long_audio_mode: LongAudioMode = LongAudioMode.DUPLICATE_REVERSE  # How to handle long audio
    
    # Output settings
    simple_output: bool = False  # Output only final videos to single folder
    
    # Concurrency
    expand_concurrency: int = 2
    video_concurrency: int = 1
    mux_concurrency: int = 2
    
    # Retry
    auto_retry: bool = False
    retry_count: int = 3
    
    # Cost estimation
    video_cost_override: Optional[float] = None  # $ per video
    
    # Fixed for MVP
    target_aspect: str = "9:16"
    video_length_seconds: int = 10
    
    # Job metadata
    job_id: str = field(default_factory=lambda: datetime.now().strftime("%Y%m%d_%H%M%S"))
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary."""
        return {
            'images_folder': str(self.images_folder),
            'audios_folder': str(self.audios_folder) if self.audios_folder else None,
            'output_folder': str(self.output_folder),
            'prompt': self.prompt,
            'audio_mode': self.audio_mode.value,
            'single_audio_path': str(self.single_audio_path) if self.single_audio_path else None,
            'audio_length_behavior': self.audio_length_behavior.value,
            'loop_video_for_long_audio': self.loop_video_for_long_audio,
            'long_audio_mode': self.long_audio_mode.value,
            'simple_output': self.simple_output,
            'expand_concurrency': self.expand_concurrency,
            'video_concurrency': self.video_concurrency,
            'mux_concurrency': self.mux_concurrency,
            'auto_retry': self.auto_retry,
            'retry_count': self.retry_count,
            'video_cost_override': self.video_cost_override,
            'target_aspect': self.target_aspect,
            'video_length_seconds': self.video_length_seconds,
            'job_id': self.job_id,
        }


@dataclass
class ModelSpec:
    """Specification for a Replicate model (for future extensibility)."""
    name: str
    slug: str  # owner/model:version or owner/model
    stage: str  # "expand" or "video"
    default_params: Dict[str, Any] = field(default_factory=dict)
    
    
# Model definitions (MVP locked to these)
EXPAND_MODEL = ModelSpec(
    name="Bria Expand Image",
    slug="bria/expand-image",
    stage="expand",
    default_params={}
)

VIDEO_MODEL = ModelSpec(
    name="Hailuo 2.3",
    slug="minimax/hailuo-2.3",
    stage="video",
    default_params={"duration": "10 seconds"}
)

