# Complete Application Documentation
# Batch Video Builder - PySide6 macOS Desktop Application
**Last Updated:** January 8, 2026

---

## Table of Contents
1. [Application Overview](#application-overview)
2. [Architecture & Design Patterns](#architecture--design-patterns)
3. [Project Structure](#project-structure)
4. [Core Components](#core-components)
5. [UI Layer](#ui-layer)
6. [Data Models](#data-models)
7. [Settings & Persistence](#settings--persistence)
8. [API Integrations](#api-integrations)
9. [Threading & Concurrency](#threading--concurrency)
10. [FFmpeg Integration](#ffmpeg-integration)
11. [Mode-Specific Details](#mode-specific-details)
12. [Code Patterns & Conventions](#code-patterns--conventions)
13. [Common Issues & Solutions](#common-issues--solutions)
14. [Development Workflow](#development-workflow)

---

## Application Overview

### Purpose
Batch Video Builder is a macOS desktop application for AI-powered video generation and manipulation. It provides three distinct modes:
1. **Single Mode**: Generate individual videos from images using AI (image expansion + video generation)
2. **Batch Mode**: Process multiple videos in batch with preset prompts and configurations
3. **Lyrics Mode**: Create karaoke-style lyric videos from audio files using AI vocal separation and transcription

### Tech Stack
- **Language**: Python 3.x
- **GUI Framework**: PySide6 (Qt for Python)
- **AI Services**: Replicate API (Bria, Minimax, Spleeter, Whisper)
- **Media Processing**: FFmpeg (external binary)
- **Audio Playback**: QMediaPlayer + QAudioOutput
- **Storage**: JSON files for configuration and project data

### Platform
- **Primary Target**: macOS (darwin)
- **Architecture**: Desktop application with native Qt UI
- **Dependencies Management**: pip + requirements.txt

---

## Architecture & Design Patterns

### Overall Architecture
```
┌─────────────────────────────────────────────┐
│         AppMainWindow (Shell)                │
│  ┌────────────┐  ┌──────────────────────┐  │
│  │  Sidebar   │  │   QStackedWidget     │  │
│  │  (Modes)   │  │  ┌────────────────┐  │  │
│  │            │  │  │  SinglePage    │  │  │
│  │  Single    │  │  ├────────────────┤  │  │
│  │  Batch     │  │  │  BatchPage     │  │  │
│  │  Lyrics    │  │  ├────────────────┤  │  │
│  │            │  │  │  LyricsPage    │  │  │
│  └────────────┘  │  └────────────────┘  │  │
│                  └──────────────────────┘  │
└─────────────────────────────────────────────┘
           │
           ├─── SettingsStore (Persistent Config)
           │
           ├─── ReplicateClient (API Wrapper)
           │
           ├─── Controllers (Business Logic)
           │    ├─── SingleController
           │    ├─── BatchController
           │    └─── LyricsController
           │
           └─── QThreadPool (Async Workers)
                ├─── ExpansionWorker
                ├─── VideoGenerationWorker
                ├─── BatchVideoWorker
                ├─── DemucsWorker
                ├─── WhisperWorker
                └─── RenderWorker
```

### Key Design Patterns

#### 1. **Shell Architecture**
- `AppMainWindow` is a minimal shell containing:
  - Left sidebar (`QListWidget`) for mode selection
  - Central area (`QStackedWidget`) for page content
  - Header with logo and token management
- Pages are completely independent and self-contained

#### 2. **Controller Pattern**
Each mode has a dedicated controller (`QObject` subclass) that:
- Orchestrates multi-step workflows
- Manages worker lifecycle
- Emits signals for UI updates
- Handles error propagation
- Never performs blocking operations

#### 3. **Worker Pattern (QRunnable)**
All async operations use `QRunnable` workers submitted to `QThreadPool`:
- Workers are fire-and-forget (no manual thread management)
- Custom `WorkerSignals` class for communication
- Workers NEVER directly update UI (signals only)
- Each worker is single-purpose and stateless

#### 4. **Signal-Slot Communication**
Strict separation between logic and UI:
- Controllers emit: `stage_started`, `stage_progress`, `stage_completed`, `stage_failed`, `log`
- UI slots update widgets based on signals
- No direct coupling between workers and UI

#### 5. **Settings Persistence**
- Central `SettingsStore` class manages all persistent state
- JSON storage at `~/.batch_video_builder/config.json`
- Dataclass-based settings (type-safe, serializable)
- Mode-specific settings namespaces

#### 6. **Project Structure (Lyrics Mode)**
Each run creates a timestamped project folder with canonical structure:
```
<audio_name>__YYYYMMDD_HHMMSS/
├── input/          # Original audio
├── stems/          # vocals.wav (separated)
├── transcript/     # raw_whisper.json, words.json, phrases.json
├── layout/         # layout.json (computed visual layout)
├── subtitles/      # lyrics.ass (ASS subtitle file)
├── renders/        # Output videos (MP4, MOV)
└── logs/           # run.log (detailed execution log)
```

---

## Project Structure

### Directory Layout
```
it does videos/
├── app/
│   ├── __init__.py
│   ├── __main__.py              # Entry point
│   │
│   ├── core/                    # Business logic (no UI)
│   │   ├── __init__.py
│   │   ├── settings_store.py   # Persistent settings
│   │   ├── replicate_client.py # API wrapper
│   │   ├── logger.py            # Dual logger (file + UI)
│   │   ├── ffmpeg_utils.py      # FFmpeg helpers
│   │   │
│   │   ├── single_controller.py    # Single mode orchestration
│   │   ├── batch_controller.py     # Batch mode orchestration
│   │   │
│   │   ├── lyrics_models.py        # Lyrics data models
│   │   ├── lyrics_controller.py    # Lyrics orchestration
│   │   ├── lyrics_layout.py        # Layout computation
│   │   ├── lyrics_ass.py           # ASS subtitle generation
│   │   ├── lyrics_render.py        # FFmpeg rendering
│   │   └── lyrics_phrase.py        # Phrase segmentation
│   │
│   ├── ui/                      # User interface
│   │   ├── __init__.py
│   │   ├── app_main_window.py  # Main shell window
│   │   │
│   │   ├── pages/               # Mode-specific pages
│   │   │   ├── __init__.py
│   │   │   ├── single_page.py
│   │   │   ├── batch_page.py
│   │   │   └── lyrics_page.py
│   │   │
│   │   └── widgets/             # Reusable UI components
│   │       ├── __init__.py
│   │       ├── collapsible_section.py
│   │       ├── drop_zone.py
│   │       ├── file_selector.py
│   │       └── folder_selector.py
│   │
│   └── assets/                  # Static resources
│       └── logo.png
│
├── .venv/                       # Python virtual environment
├── requirements.txt             # Python dependencies
├── .gitignore
└── README.md
```

### Module Responsibilities

#### `app/core/` (Business Logic)
- **NO UI CODE** - Pure Python logic
- **Thread-safe** - All blocking operations in workers
- **Testable** - No Qt dependencies except QObject/QRunnable

#### `app/ui/` (User Interface)
- **PySide6 only** - Qt widgets and layouts
- **Signal handlers** - Connect to controller signals
- **State management** - Track UI state (enabled/disabled, visibility)
- **User input** - File selection, text input, button clicks

#### `app/ui/widgets/` (Reusable Components)
Custom widgets used across multiple pages:
- `CollapsibleSection`: Expandable/collapsible group box
- `DropZone`: Drag-and-drop file picker
- `FileSelector`: File browser button
- `FolderSelector`: Folder browser button

---

## Core Components

### 1. SettingsStore (`app/core/settings_store.py`)

**Purpose**: Central configuration and persistence layer.

**Storage Location**: `~/.batch_video_builder/config.json`

**Dataclass Structure**:
```python
@dataclass
class SingleSettings:
    output_folder: str
    aspect_ratio: str  # "9:16" or "16:9"
    duration: int      # Video duration in seconds
    
@dataclass
class BatchSettings:
    output_folder: str
    video_duration: int
    aspect_ratio: str
    # Presets: List of (name, prompt) tuples
    presets: List[Tuple[str, str]]
    
@dataclass
class LyricsSettings:
    output_folder: str
    aspect_ratio: str       # "9:16" or "1:1"
    resolution: str         # "1080x1920", "720x1280", "1080x1080", "2048x2048"
    fps: int                # Default 30
    background_mode: str    # "white" or "transparent"
    render_type: str        # "standalone", "burn_on_background", "alpha_overlay"
    language: str           # "auto", "en", "es", etc.
    pause_gap_threshold: float     # Phrase boundary detection (default 0.6s)
    max_words_per_phrase: int      # Max words per phrase (default 7)
    font_name: str          # Default "Arial Narrow"
    scale_x: int            # Font horizontal scale (default 90%)
    blur: float             # Text blur amount (default 0.9)
    margin_l: int           # Left margin (default 120)
    margin_t: int           # Top margin (default 180)
    margin_r: int           # Right margin (default 120)
    margin_b: int           # Bottom margin (default 180)
    ass_alignment: int      # ASS alignment code (default 7 = top-left)
    include_audio_in_overlay: bool  # Include audio in overlay renders
```

**Config File Structure**:
```json
{
  "api_token": "r8_...",
  "last_mode": "lyrics",
  "single": { /* SingleSettings */ },
  "batch": { /* BatchSettings */ },
  "lyrics": { /* LyricsSettings */ }
}
```

**Key Methods**:
```python
# Token management
get_api_token() -> Optional[str]
save_api_token(token: str)

# Mode memory
get_last_mode() -> str  # Returns "single", "batch", or "lyrics"
save_last_mode(mode: str)

# Mode-specific settings
get_single_settings() -> SingleSettings
save_single_settings(settings: SingleSettings)

get_batch_settings() -> BatchSettings
save_batch_settings(settings: BatchSettings)

get_lyrics_settings() -> LyricsSettings
save_lyrics_settings(settings: LyricsSettings)
```

**Thread Safety**: All methods are synchronous and should be called from UI thread only.

---

### 2. ReplicateClient (`app/core/replicate_client.py`)

**Purpose**: Wrapper around Replicate Python SDK for AI model execution.

**Initialization**:
```python
client = ReplicateClient(api_token="r8_...")
```

**API Methods**:

#### Image Expansion
```python
def expand_image(
    image_path: Path,
    target_aspect: str = "9:16"
) -> Tuple[bool, Optional[str], Optional[str], Optional[Dict[str, Any]]]:
    """
    Expand image using bria/expand-image model.
    
    Returns:
        (success, output_url, prediction_id, metadata)
    """
```

**Model**: `bria/expand-image`
**Input**: Image file + aspect ratio ("9:16" or "16:9")
**Output**: URL to expanded image

#### Video Generation
```python
def generate_video(
    image_path: Path,
    prompt: str,
    duration: int = 10
) -> Tuple[bool, Optional[str], Optional[str], Optional[Dict[str, Any]]]:
    """
    Generate video using minimax/hailuo-2.3 model.
    
    Returns:
        (success, output_url, prediction_id, metadata)
    """
```

**Model**: `minimax/hailuo-2.3`
**Input**: Image file + text prompt + duration (5 or 10 seconds)
**Output**: URL to generated video

#### Vocal Separation (Lyrics Mode)
```python
def run_demucs_vocals(
    audio_path: Path,
    model_slug: str
) -> Tuple[bool, Optional[Dict[str, str]], Optional[str], Optional[Dict[str, Any]]]:
    """
    Separate vocals using Spleeter.
    
    Returns:
        (success, stem_urls_dict, prediction_id, metadata)
        stem_urls_dict: {"vocals": "https://...", "bass": "https://...", ...}
    """
```

**Model**: `soykertje/spleeter:cd128044253523c86abfd743dea680c88559ad975ccd72378c8433f067ab5d0a`
**Input**: Audio file
**Output**: Dict of stem URLs (vocals, bass, drums, other)
**Note**: Uses `client.run()` (blocking) instead of `predictions.create()` to support version hashes

#### Whisper Transcription (Lyrics Mode)
```python
def run_whisper_timestamped(
    audio_path: Path,
    language: Optional[str] = None,
    model_slug: str
) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str], Optional[Dict[str, Any]]]:
    """
    Transcribe audio with timestamps using Whisper.
    
    Returns:
        (success, transcript_data, prediction_id, metadata)
    """
```

**Model**: `openai/whisper:4d50797290df275329f202e48c76360b3f22b08d28c196cbc54600319435f8d2`
**Input**: Audio file (vocals) + optional language code
**Output**: Transcript with segments (phrases) and timing
**Note**: Returns phrase-level timestamps; words are extracted via even distribution

#### Utility Methods
```python
def test_connection() -> Tuple[bool, Optional[str]]:
    """Test API token validity."""

def download_file(url: str, output_path: Path) -> Tuple[bool, Optional[str]]:
    """Download file from URL to local path."""
    
def _wait_for_prediction(prediction, timeout: int = 600, poll_interval: float = 2.0):
    """Poll prediction until complete (internal helper)."""
```

**Error Handling**:
- All methods return tuples with `(success, ...)` pattern
- Errors captured in metadata dict: `{'error': 'message'}`
- Exceptions caught and converted to error returns
- ReplicateError vs generic Exception differentiated

**Threading**:
- All methods are **blocking** (synchronous)
- Must be called from worker threads, NEVER from UI thread
- Polling happens internally (no manual sleep loops)

---

### 3. Controllers

All controllers inherit from `QObject` and follow the same pattern:

**Signals** (emitted by all controllers):
```python
stage_started = Signal(str)                  # Stage name
stage_progress = Signal(str, str, int)       # Stage, message, percent
stage_completed = Signal(str, dict)          # Stage, outputs
stage_failed = Signal(str, str)              # Stage, error message
log = Signal(str)                            # Log message for UI
```

#### SingleController (`app/core/single_controller.py`)

**Purpose**: Orchestrates image expansion + video generation workflow.

**Workflow**:
```
1. expand_image() → ExpansionWorker
   └─> Downloads expanded image
   
2. generate_video() → VideoGenerationWorker
   └─> Downloads generated video
```

**State**:
- `current_image_path`: Input image
- `current_prompt`: Video generation prompt
- `expanded_image_path`: Result of expansion stage
- `video_output_path`: Final video path

**Methods**:
```python
def run_all(image_path: Path, prompt: str, output_folder: Path, aspect: str, duration: int)
    """Run expansion + generation pipeline."""
    
def expand_only(image_path: Path, output_folder: Path, aspect: str)
    """Run only image expansion."""
    
def generate_only(image_path: Path, prompt: str, output_folder: Path, duration: int)
    """Run only video generation (no expansion)."""
    
def cancel()
    """Cancel current operation."""
```

#### BatchController (`app/core/batch_controller.py`)

**Purpose**: Process multiple videos sequentially with queue management.

**Queue Structure**:
```python
@dataclass
class BatchItem:
    id: str                    # Unique ID
    image_path: Path          # Input image
    prompt: str               # Generation prompt
    status: str               # "pending", "processing", "completed", "failed"
    expanded_image: Optional[Path]
    video_output: Optional[Path]
    error_message: Optional[str]
```

**Workflow**:
```
1. User adds items to queue
2. run_batch() processes queue sequentially:
   For each item:
     a. expand_image() → ExpansionWorker
     b. generate_video() → VideoGenerationWorker
     c. Update item status
     d. Emit batch_item_completed signal
3. All items processed → batch_completed signal
```

**Methods**:
```python
def add_item(image_path: Path, prompt: str) -> str
    """Add item to queue, return ID."""
    
def remove_item(item_id: str)
    """Remove item from queue."""
    
def clear_queue()
    """Remove all items."""
    
def run_batch(output_folder: Path, aspect: str, duration: int)
    """Process entire queue sequentially."""
    
def cancel()
    """Cancel current batch operation."""
```

**Additional Signals**:
```python
batch_item_completed = Signal(str, bool, str)  # item_id, success, message
batch_completed = Signal()
queue_updated = Signal()
```

#### LyricsController (`app/core/lyrics_controller.py`)

**Purpose**: Orchestrates lyrics video generation pipeline (vocals → transcription → render).

**Workflow**:
```
1. run_demucs() → DemucsWorker
   ├─> Calls Replicate Spleeter API
   ├─> Downloads vocals.wav
   └─> Saves to project/stems/

2. run_transcribe() → WhisperWorker
   ├─> Calls Replicate Whisper API
   ├─> Saves raw_whisper.json
   ├─> Normalizes to WordToken list
   ├─> Splits segments into words (even distribution)
   ├─> Auto-generates phrases
   └─> Saves words.json, phrases.json

3. run_render() → RenderWorker
   ├─> Computes layout (Brat-style)
   ├─> Generates ASS subtitle file
   ├─> Renders video with FFmpeg
   └─> Saves to project/renders/
```

**State**:
```python
current_project: Optional[LyricsProject]
current_audio_path: Optional[Path]
cached_render_settings: Optional[Dict[str, Any]]
```

**Methods**:
```python
def run_all(
    audio_path: Path,
    output_folder: Path,
    settings: LyricsSettings,
    background_video: Optional[Path] = None
)
    """Run complete pipeline: vocals → transcribe → render."""

def run_demucs(audio_path: Path, output_folder: Path)
    """Extract vocals from audio."""

def run_transcribe(vocals_path: Path, language: str, settings: LyricsSettings)
    """Transcribe vocals to words with timestamps."""

def run_render(settings: LyricsSettings, background_video: Optional[Path])
    """Render lyrics video from words/phrases."""

def cancel()
    """Cancel current operation."""
```

**Project Management**:
- Creates timestamped project folder per run
- Maintains canonical file structure
- Allows re-rendering without re-processing
- All artifacts are human-readable (JSON, ASS)

---

## UI Layer

### Main Window (`app/ui/app_main_window.py`)

**Class**: `AppMainWindow(QMainWindow)`

**Structure**:
```python
┌────────────────────────────────────────┐
│  Header: Logo + Token Management       │
├────────────┬───────────────────────────┤
│  Sidebar   │  Page Content             │
│  (List)    │  (Stacked Widget)         │
│            │                            │
│  Single    │  ┌─────────────────────┐  │
│  Batch     │  │   Active Page       │  │
│  Lyrics    │  │   (SinglePage,      │  │
│            │  │    BatchPage, or    │  │
│            │  │    LyricsPage)      │  │
│            │  └─────────────────────┘  │
└────────────┴───────────────────────────┘
```

**Responsibilities**:
1. Token input field + "Test Token" button
2. Sidebar mode selection (saves last_mode to settings)
3. QStackedWidget to switch between pages
4. FFmpeg detection on startup (shows warning if missing)
5. Pass `token_provider` callback to all pages

**Token Provider Pattern**:
```python
def _get_token(self) -> Optional[str]:
    """Called by pages to get current API token."""
    return self.token_input.text().strip() or None

# Pages receive this as callback:
self.single_page = SinglePage(token_provider=self._get_token)
```

**Startup Flow**:
1. Load SettingsStore
2. Populate token field from saved config
3. Check FFmpeg availability
4. Restore last_mode (select correct sidebar item)
5. Show appropriate page

---

### Pages

All pages follow the same structure:
1. Inherit from `QWidget`
2. Accept `token_provider` callback in `__init__`
3. Create controller instance lazily
4. Use `QScrollArea` for main content (responsive on small screens)
5. Connect UI signals to controller methods
6. Connect controller signals to UI update slots

#### SinglePage (`app/ui/pages/single_page.py`)

**Layout**:
```
┌─────────────────────────────────────┐
│  Image Drop Zone / File Selector    │
├─────────────────────────────────────┤
│  Prompt Text Edit                   │
├─────────────────────────────────────┤
│  Output Folder Selector             │
├─────────────────────────────────────┤
│  Format Settings (collapsible)      │
│   - Aspect Ratio: 9:16 / 16:9      │
│   - Duration: 5s / 10s              │
├─────────────────────────────────────┤
│  Pipeline Buttons                   │
│   [Run All] [Expand] [Generate]    │
├─────────────────────────────────────┤
│  Log Panel (read-only text edit)   │
└─────────────────────────────────────┘
```

**Key Features**:
- Drag-and-drop image input
- Real-time log streaming
- Stage progress indicators
- "Apply to Batch" button (adds current config to batch queue)
- Automatic file naming: `{image_name}_video_{timestamp}.mp4`

**Signal Connections**:
```python
# Controller → UI
controller.stage_started.connect(self._on_stage_started)
controller.stage_progress.connect(self._on_stage_progress)
controller.stage_completed.connect(self._on_stage_completed)
controller.stage_failed.connect(self._on_stage_failed)
controller.log.connect(self._append_log)

# UI → Controller
run_all_btn.clicked.connect(self._run_all)
expand_btn.clicked.connect(self._expand_only)
generate_btn.clicked.connect(self._generate_only)
cancel_btn.clicked.connect(self.controller.cancel)
```

#### BatchPage (`app/ui/pages/batch_page.py`)

**Layout**:
```
┌─────────────────────────────────────┐
│  Add Items (collapsible)            │
│   - Folder Scanner                  │
│   - Manual Add (Image + Prompt)    │
├─────────────────────────────────────┤
│  Batch Queue Table                  │
│   Columns: [Img] [Prompt] [Status] │
│   Actions: [Remove] [Clear All]    │
├─────────────────────────────────────┤
│  Settings (collapsible)             │
│   - Output Folder                   │
│   - Aspect Ratio                    │
│   - Duration                        │
│   - Preset Management               │
├─────────────────────────────────────┤
│  Pipeline Buttons                   │
│   [Run Batch] [Cancel]             │
├─────────────────────────────────────┤
│  Log Panel (collapsible)           │
└─────────────────────────────────────┘
```

**Key Features**:
- Folder scanner: Recursively finds images, assigns preset prompts based on image count
- Manual add: Individual image + prompt combinations
- Queue table with status indicators (pending, processing, completed, failed)
- Preset management: Save/load/delete prompt presets
- Sequential processing with per-item progress
- "Open output folder" button for each completed item

**Preset System**:
- User defines (name, prompt) pairs
- Stored in `BatchSettings.presets`
- Folder scanner cycles through presets: 
  - Image 1 → Preset 1
  - Image 2 → Preset 2
  - Image 3 → Preset 1 (wrap around)
  - etc.

**Signal Connections**:
```python
# Controller → UI
controller.batch_item_completed.connect(self._on_item_completed)
controller.batch_completed.connect(self._on_batch_completed)
controller.queue_updated.connect(self._refresh_queue_table)
controller.stage_progress.connect(self._update_progress)
controller.log.connect(self._append_log)

# UI → Controller
run_batch_btn.clicked.connect(self._run_batch)
add_folder_btn.clicked.connect(self._scan_folder)
add_manual_btn.clicked.connect(self._add_manual_item)
cancel_btn.clicked.connect(self.controller.cancel)
```

#### LyricsPage (`app/ui/pages/lyrics_page.py`)

**Layout**:
```
┌─────────────────────────────────────┐
│  Input (collapsible)                │
│   - Audio Drop Zone                 │
│   - Background Video (optional)     │
│   - Output Folder                   │
├─────────────────────────────────────┤
│  Format & Settings (collapsible)    │
│   - Aspect Ratio: 9:16 / 1:1       │
│   - Resolution: dropdown            │
│   - Background: White / Transparent │
│   - Render Type: Standalone / Burn │
│   - Language: Auto / en / es / etc. │
│   - FPS: 30                         │
├─────────────────────────────────────┤
│  Pipeline                           │
│   [▶ Run All]                      │
│   [1. Extract Vocals]              │
│   [2. Transcribe]                  │
│   [3. Render]                      │
├─────────────────────────────────────┤
│  Word Editor (collapsible, default  │
│   collapsed)                        │
│   - Audio Player Controls           │
│   - Word Table (editable)           │
│   - Edit Tools (nudge, merge, etc.) │
│   - Phrase Tools                    │
├─────────────────────────────────────┤
│  Export                             │
│   [Open Project Folder]            │
│   [Export Video] [Export ASS]      │
│   [Export JSON]                    │
├─────────────────────────────────────┤
│  Log (collapsible, default          │
│   collapsed)                        │
└─────────────────────────────────────┘
```

**Key Features**:

**Audio Player**:
- Uses `QMediaPlayer` + `QAudioOutput`
- Playback controls: Play/Pause, Stop, Seek slider
- Current time display
- Plays original audio (or vocals if extracted)

**Word Table**:
- Columns: [#] [Phrase #] [Word] [Start] [End] [Duration] [Confidence]
- Inline editing of word text
- Row selection seeks audio to word start time
- Current word highlighted during playback
- Sortable columns

**Edit Tools**:
- **Nudge**: Adjust start/end time by ±0.05s increments
- **Shift Word**: Move both start and end by same amount
- **Merge Words**: Combine 2+ selected words into one
- **Split Word**: Divide word into multiple tokens
- **Insert/Delete**: Add or remove words with timing adjustment
- **Helpers**: "End = Next Start", "Start = Prev End" for seamless transitions

**Phrase Tools**:
- **Auto Phrase**: Group words into phrases based on:
  - `pause_gap_threshold`: Gap between words to split phrase (default 0.6s)
  - `max_words_per_phrase`: Maximum words per phrase (default 7)
- **Split Phrase Here**: Manually split at selected word
- **Merge With Next Phrase**: Combine two adjacent phrases

**Render Types**:
1. **Standalone Background**:
   - White: MP4 with solid white background
   - Transparent: MOV (ProRes 4444) with alpha channel
2. **Burn onto Background Video**: Replace audio, burn ASS subtitles onto video
3. **Alpha Overlay**: Generate transparent overlay MOV (for compositing)

**Signal Connections**:
```python
# Controller → UI
controller.stage_started.connect(self._on_stage_started)
controller.stage_progress.connect(self._on_stage_progress)
controller.stage_completed.connect(self._on_stage_completed)
controller.stage_failed.connect(self._on_stage_failed)
controller.log.connect(self._append_log)

# UI → Controller
run_all_btn.clicked.connect(self._run_all)
extract_vocals_btn.clicked.connect(self._extract_vocals)
transcribe_btn.clicked.connect(self._transcribe)
render_btn.clicked.connect(self._render)
cancel_btn.clicked.connect(self.controller.cancel)

# Word editor → Updates JSON files
word_table.itemChanged.connect(self._on_word_edited)
merge_btn.clicked.connect(self._merge_words)
split_btn.clicked.connect(self._split_word)
auto_phrase_btn.clicked.connect(self._auto_phrase)

# Audio player → Table highlighting
media_player.positionChanged.connect(self._highlight_current_word)
word_table.itemSelectionChanged.connect(self._seek_to_word)
```

---

### Reusable Widgets (`app/ui/widgets/`)

#### CollapsibleSection
**File**: `collapsible_section.py`

**Purpose**: Expandable/collapsible group box with toggle button.

**Usage**:
```python
section = CollapsibleSection("Section Title")
section.content_widget  # QWidget container for content

# Add widgets
section.add_widget(my_widget)
section.add_layout(my_layout)

# Control state
section.toggle_btn.setChecked(True)   # Expand
section.toggle_btn.setChecked(False)  # Collapse
```

**Implementation**:
- Custom `QWidget` with vertical layout
- Toggle button (▼/▶) in header
- Content widget shown/hidden based on state
- Smooth transitions

#### DropZone
**File**: `drop_zone.py`

**Purpose**: Drag-and-drop file picker with visual feedback.

**Usage**:
```python
drop_zone = DropZone(
    label="Drop file here",
    file_filter="Audio Files (*.mp3 *.wav)"
)
drop_zone.file_dropped.connect(self._on_file_selected)

# Signals
drop_zone.file_dropped.emit(file_path: str)
```

**Features**:
- Drag-and-drop support
- Click to browse files
- Visual hover state
- Displays selected file name
- Optional file filter

#### FileSelector
**File**: `file_selector.py`

**Purpose**: File browser button with label and path display.

**Usage**:
```python
selector = FileSelector(
    label="Select Image",
    file_filter="Images (*.png *.jpg)"
)
selector.file_changed.connect(self._on_file_changed)

# Signals
selector.file_changed.emit(file_path: str)

# Methods
selector.get_file() -> str
selector.set_file(path: str)
```

#### FolderSelector
**File**: `folder_selector.py`

**Purpose**: Folder browser button with label and path display.

**Usage**:
```python
selector = FolderSelector(label="Output Folder")
selector.folder_changed.connect(self._on_folder_changed)

# Signals
selector.folder_changed.emit(folder_path: str)

# Methods
selector.get_folder() -> str
selector.set_folder(path: str)
```

---

## Data Models

### Lyrics Mode Data Models (`app/core/lyrics_models.py`)

All models use Python `@dataclass` for type safety and serialization.

#### WordToken
```python
@dataclass
class WordToken:
    id: int                    # Unique word ID (0-indexed)
    text: str                  # Word text
    start: float               # Start time (seconds)
    end: float                 # End time (seconds)
    confidence: Optional[float]  # Transcription confidence (0-1)
    
    def duration(self) -> float:
        return self.end - self.start
    
    def to_dict(self) -> Dict[str, Any]
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'WordToken'
```

**Storage**: `transcript/words.json`
```json
{
  "words": [
    {"id": 0, "text": "How", "start": 0.0, "end": 0.5, "confidence": null},
    {"id": 1, "text": "come", "start": 0.5, "end": 1.0, "confidence": null},
    ...
  ]
}
```

#### Phrase
```python
@dataclass
class Phrase:
    id: int              # Unique phrase ID (0-indexed)
    word_ids: List[int]  # IDs of words in this phrase
    start: float         # Start time (from first word)
    end: float           # End time (from last word)
    
    def to_dict(self) -> Dict[str, Any]
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Phrase'
```

**Storage**: `transcript/phrases.json`
```json
{
  "phrases": [
    {"id": 0, "word_ids": [0, 1, 2, 3, 4], "start": 0.0, "end": 2.5},
    {"id": 1, "word_ids": [5, 6, 7], "start": 3.0, "end": 4.2},
    ...
  ]
}
```

#### PhraseLayout
```python
@dataclass
class PhraseLayout:
    phrase_id: int       # References Phrase.id
    lines: List[str]     # Text split into lines (for multi-line phrases)
    font_size: int       # Computed font size for this phrase
    x: int               # X position
    y: int               # Y position
    w: int               # Width
    h: int               # Height
    
    def to_dict(self) -> Dict[str, Any]
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'PhraseLayout'
```

#### LayoutInfo
```python
@dataclass
class LayoutInfo:
    target: Dict[str, int]    # {"w": 1080, "h": 1920}
    margins: Dict[str, int]   # {"l": 120, "t": 180, "r": 120, "b": 180}
    phrases: List[PhraseLayout]
    
    def to_dict(self) -> Dict[str, Any]
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LayoutInfo'
```

**Storage**: `layout/layout.json`
```json
{
  "target": {"w": 1080, "h": 1920},
  "margins": {"l": 120, "t": 180, "r": 120, "b": 180},
  "phrases": [
    {
      "phrase_id": 0,
      "lines": ["How come I can't", "look away"],
      "font_size": 120,
      "x": 120, "y": 180,
      "w": 840, "h": 300
    },
    ...
  ]
}
```

#### LyricsProject
```python
@dataclass
class LyricsProject:
    project_dir: Path
    audio_name: str
    
    # Paths to canonical files (set as pipeline progresses)
    input_audio: Optional[Path] = None
    vocals_wav: Optional[Path] = None
    raw_whisper_json: Optional[Path] = None
    words_json: Optional[Path] = None
    phrases_json: Optional[Path] = None
    layout_json: Optional[Path] = None
    ass_file: Optional[Path] = None
    rendered_videos: List[Path] = field(default_factory=list)
    
    def __post_init__(self):
        """Create directory structure."""
    
    # Directory getters
    def get_input_dir(self) -> Path
    def get_stems_dir(self) -> Path
    def get_transcript_dir(self) -> Path
    def get_layout_dir(self) -> Path
    def get_subtitles_dir(self) -> Path
    def get_renders_dir(self) -> Path
    def get_logs_dir(self) -> Path
    
    # Data I/O
    def load_words(self) -> List[WordToken]
    def save_words(self, words: List[WordToken])
    def load_phrases(self) -> List[Phrase]
    def save_phrases(self, phrases: List[Phrase])
    def load_layout(self) -> Optional[LayoutInfo]
    def save_layout(self, layout: LayoutInfo)
```

**Project Creation**:
```python
project = LyricsProject(
    project_dir=Path("/path/to/output/song_name__20260108_123456"),
    audio_name="song_name.mp3"
)
project.__post_init__()  # Creates all subdirectories
```

---

## Settings & Persistence

### Configuration File Location
```
~/.batch_video_builder/
├── config.json          # Main configuration
└── (future: cache, logs, etc.)
```

### Config File Format
```json
{
  "api_token": "r8_xxxxxxxxxxxxxxxxxxxxxxxxxxxx",
  "last_mode": "lyrics",
  
  "single": {
    "output_folder": "/Users/username/Movies/BatchVideoBuilder/Single",
    "aspect_ratio": "9:16",
    "duration": 10
  },
  
  "batch": {
    "output_folder": "/Users/username/Movies/BatchVideoBuilder/Batch",
    "video_duration": 10,
    "aspect_ratio": "9:16",
    "presets": [
      ["Preset 1", "A cinematic video of..."],
      ["Preset 2", "An aerial shot of..."],
      ["Preset 3", "A slow zoom on..."]
    ]
  },
  
  "lyrics": {
    "output_folder": "/Users/username/Movies/BatchVideoBuilder/Lyrics",
    "aspect_ratio": "9:16",
    "resolution": "1080x1920",
    "fps": 30,
    "background_mode": "white",
    "render_type": "standalone",
    "language": "auto",
    "pause_gap_threshold": 0.6,
    "max_words_per_phrase": 7,
    "font_name": "Arial Narrow",
    "scale_x": 90,
    "blur": 0.9,
    "margin_l": 120,
    "margin_t": 180,
    "margin_r": 120,
    "margin_b": 180,
    "ass_alignment": 7,
    "include_audio_in_overlay": true
  }
}
```

### Settings Access Pattern

**From UI**:
```python
from app.core.settings_store import SettingsStore

# In __init__
self.settings_store = SettingsStore()

# Read
lyrics_settings = self.settings_store.get_lyrics_settings()
output_folder = lyrics_settings.output_folder

# Modify
lyrics_settings.output_folder = "/new/path"
self.settings_store.save_lyrics_settings(lyrics_settings)

# Token management
token = self.settings_store.get_api_token()
self.settings_store.save_api_token("r8_new_token")

# Mode memory
last_mode = self.settings_store.get_last_mode()  # "single", "batch", or "lyrics"
self.settings_store.save_last_mode("lyrics")
```

**Thread Safety**:
- All settings operations are file I/O (blocking)
- Must be called from UI thread
- Consider adding a settings cache if performance becomes an issue

---

## API Integrations

### Replicate Models Used

#### 1. Image Expansion (Single + Batch)
**Model**: `bria/expand-image`
**Purpose**: Expand images to target aspect ratio using AI outpainting
**Input**:
```python
{
    "image": file_object,
    "aspect_ratio": "9:16"  # or "16:9"
}
```
**Output**: URL to expanded image (JPEG/PNG)
**Cost**: ~$0.01 per image
**Duration**: ~5-10 seconds

#### 2. Video Generation (Single + Batch)
**Model**: `minimax/hailuo-2.3`
**Purpose**: Generate video from image + text prompt
**Input**:
```python
{
    "image": file_object,
    "prompt": "A cinematic shot...",
    "duration": 10  # 5 or 10 seconds
}
```
**Output**: URL to generated video (MP4)
**Cost**: ~$0.10 per video
**Duration**: ~2-5 minutes

#### 3. Vocal Separation (Lyrics)
**Model**: `soykertje/spleeter:cd128044253523c86abfd743dea680c88559ad975ccd72378c8433f067ab5d0a`
**Purpose**: Separate vocals from music using Deezer's Spleeter
**Input**:
```python
{
    "audio": file_object
}
```
**Output**: Dict of stem URLs
```python
{
    "vocals": "https://...",
    "bass": "https://...",
    "drums": "https://...",
    "other": "https://..."
}
```
**Cost**: ~$0.00023 per run
**Duration**: ~2 seconds

**Important**: Must use `client.run()` method (blocking) instead of `predictions.create()` to support version hash format.

#### 4. Whisper Transcription (Lyrics)
**Model**: `openai/whisper:4d50797290df275329f202e48c76360b3f22b08d28c196cbc54600319435f8d2`
**Purpose**: Transcribe audio with timestamps
**Input**:
```python
{
    "audio": file_object,
    "language": "en"  # Optional, omit for auto-detect
}
```
**Output**: Transcript with segments
```python
{
    "detected_language": "english",
    "segments": [
        {
            "text": " How come I can't look away...",
            "start": 0.0,
            "end": 2.96,
            "tokens": [50365, 1012, 808, ...],
            # ... other metadata
        },
        ...
    ],
    "transcription": "Full text...",
    "translation": null
}
```
**Cost**: ~$0.005 per minute of audio
**Duration**: ~30-60 seconds for a typical song

**Important**: 
- Returns phrase-level timestamps (not word-level)
- Our code splits segments into words with evenly distributed timing
- Alternative WhisperX models exist but require correct version hashes

---

## Threading & Concurrency

### Threading Architecture

**Rule**: NEVER block the UI thread with network or heavy computation.

**Pattern**: All async work uses QThreadPool + QRunnable workers.

### Worker Base Pattern

```python
from PySide6.QtCore import QRunnable, Slot, QObject, Signal

class WorkerSignals(QObject):
    """Signals for worker communication (must be QObject)."""
    started = Signal()
    progress = Signal(str, int)  # message, percent
    completed = Signal(dict)     # outputs
    failed = Signal(str)         # error message

class MyWorker(QRunnable):
    """Worker for async operation."""
    
    def __init__(self, ...):
        super().__init__()
        self.signals = WorkerSignals()
        # Store params
    
    @Slot()
    def run(self):
        """Execute task (runs in thread pool)."""
        try:
            self.signals.started.emit()
            
            # Do work...
            result = some_blocking_operation()
            
            self.signals.completed.emit({"result": result})
            
        except Exception as e:
            self.signals.failed.emit(str(e))
```

### Worker Lifecycle

```python
# In Controller
worker = MyWorker(params)

# Connect signals
worker.signals.started.connect(self._on_started)
worker.signals.completed.connect(self._on_completed)
worker.signals.failed.connect(self._on_failed)

# Submit to thread pool (fire-and-forget)
QThreadPool.globalInstance().start(worker)

# Worker runs in background, emits signals
# Controller forwards signals to UI
```

### Thread Safety Rules

1. **UI Updates**: ONLY from main/UI thread
   - Workers emit signals
   - Slots connected to signals run in UI thread automatically (Qt handles this)

2. **Data Sharing**: Pass data via signals (Qt handles marshalling)
   - Avoid shared mutable state
   - Use immutable types or deep copies

3. **Blocking Operations**: ONLY in workers
   - Replicate API calls
   - File downloads
   - FFmpeg execution
   - File I/O

4. **QObjects**: Cannot be moved between threads
   - Workers create their own QObject for signals
   - Don't pass QWidgets to workers

### Example: Single Mode Pipeline

```python
# SingleController (runs in UI thread)
def run_all(self, image_path, prompt, ...):
    # 1. Create expansion worker
    expansion_worker = ExpansionWorker(image_path, ...)
    expansion_worker.signals.completed.connect(self._on_expansion_done)
    expansion_worker.signals.failed.connect(self._on_expansion_failed)
    QThreadPool.globalInstance().start(expansion_worker)

@Slot(dict)
def _on_expansion_done(self, outputs):
    # Still in UI thread (Qt magic)
    self.expanded_image_path = outputs['image_path']
    
    # 2. Start video generation
    video_worker = VideoGenerationWorker(self.expanded_image_path, ...)
    video_worker.signals.completed.connect(self._on_video_done)
    QThreadPool.globalInstance().start(video_worker)

# ExpansionWorker (runs in thread pool)
@Slot()
def run(self):
    # This runs in background thread
    success, url, pred_id, metadata = self.client.expand_image(...)  # BLOCKING
    
    if success:
        # Download (also blocking)
        self.client.download_file(url, output_path)
        
        # Emit signal (Qt marshals to UI thread)
        self.signals.completed.emit({"image_path": output_path})
    else:
        self.signals.failed.emit("Expansion failed")
```

---

## FFmpeg Integration

### FFmpeg Detection

**On Startup** (`AppMainWindow`):
```python
def _check_ffmpeg(self):
    try:
        result = subprocess.run(
            ["ffmpeg", "-version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            self.log(f"FFmpeg found: {result.stdout.split('version')[1].split()[0]}")
        else:
            self._show_ffmpeg_warning()
    except FileNotFoundError:
        self._show_ffmpeg_warning()
```

**Warning Message**:
```
FFmpeg not found!

FFmpeg is required for video rendering.

Install via Homebrew:
  brew install ffmpeg

Or download from: https://ffmpeg.org/download.html
```

### FFmpeg Usage Patterns

#### 1. Video Re-encoding (Single/Batch)
Minimal re-encoding to ensure compatibility:
```python
subprocess.run([
    "ffmpeg",
    "-i", input_video,
    "-c:v", "libx264",
    "-preset", "fast",
    "-crf", "23",
    "-c:a", "aac",
    "-b:a", "192k",
    "-y",  # Overwrite
    output_video
], check=True)
```

#### 2. Audio Duration Extraction (Lyrics)
```python
cmd = [
    "ffprobe",
    "-v", "error",
    "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1",
    str(audio_path)
]
result = subprocess.run(cmd, capture_output=True, text=True, check=True)
duration = float(result.stdout.strip())
```

#### 3. Standalone White Background Video (Lyrics)
```python
cmd = [
    "ffmpeg",
    "-f", "lavfi",
    "-i", f"color=c=white:s={width}x{height}:d={duration}:r={fps}",
    "-i", str(audio_path),  # Input audio
    "-vf", f"subtitles={ass_path}:fontsdir={fonts_dir}",
    "-c:v", "libx264",
    "-preset", "fast",
    "-crf", "23",
    "-pix_fmt", "yuv420p",
    "-c:a", "aac",
    "-b:a", "192k",
    "-shortest",
    "-y",
    str(output_path)
]
subprocess.run(cmd, check=True)
```

#### 4. Transparent Overlay MOV (Lyrics)
```python
cmd = [
    "ffmpeg",
    # Create transparent base
    "-f", "lavfi",
    "-i", f"color=c=black@0.0:s={width}x{height}:d={duration}:r={fps},format=rgba",
    "-i", str(audio_path),  # Input audio
    # Burn subtitles
    "-filter_complex", f"[0:v]subtitles={ass_path}:fontsdir={fonts_dir}[v]",
    "-map", "[v]",
    "-map", "1:a",  # Map audio from second input
    # ProRes 4444 with alpha
    "-c:v", "prores_ks",
    "-profile:v", "4",
    "-pix_fmt", "yuva444p10le",
    "-c:a", "pcm_s16le",  # Uncompressed audio
    "-shortest",
    "-y",
    str(output_path)
]
subprocess.run(cmd, check=True)
```

#### 5. Burn onto Background Video (Lyrics)
```python
cmd = [
    "ffmpeg",
    "-i", str(background_video),
    "-i", str(audio_path),  # Replacement audio
    "-vf", f"subtitles={ass_path}:fontsdir={fonts_dir}",
    "-map", "0:v",  # Video from background
    "-map", "1:a",  # Audio from input (replace original)
    "-c:v", "libx264",
    "-preset", "fast",
    "-crf", "23",
    "-pix_fmt", "yuv420p",
    "-c:a", "aac",
    "-b:a", "192k",
    "-shortest",  # Match shortest stream (important for looping)
    "-y",
    str(output_path)
]
subprocess.run(cmd, check=True)
```

### FFmpeg Error Handling

```python
try:
    subprocess.run(cmd, check=True, capture_output=True, text=True)
except subprocess.CalledProcessError as e:
    error_msg = f"FFmpeg failed: {e.stderr}"
    logger.error(error_msg)
    # Emit failure signal
except FileNotFoundError:
    error_msg = "FFmpeg not found. Please install via 'brew install ffmpeg'"
    logger.error(error_msg)
    # Emit failure signal
```

---

## Mode-Specific Details

### Single Mode

**Workflow**:
```
User Input:
  ├─ Image (drag-drop or browse)
  ├─ Prompt (text)
  ├─ Output folder
  ├─ Aspect ratio (9:16 or 16:9)
  └─ Duration (5s or 10s)

Pipeline:
  1. Expand Image
     ├─ Upload to Replicate
     ├─ Wait for processing (~5-10s)
     ├─ Download expanded image
     └─ Save: {output_folder}/{image_name}_expanded.{ext}
  
  2. Generate Video
     ├─ Upload expanded image + prompt
     ├─ Wait for processing (~2-5 min)
     ├─ Download video
     └─ Save: {output_folder}/{image_name}_video_{timestamp}.mp4

Output:
  ├─ Expanded image (intermediate)
  └─ Final video (MP4)
```

**Features**:
- Real-time progress indicators per stage
- "Run All" or step-by-step execution
- "Apply to Batch" button (adds to batch queue)
- "Open output folder" button
- Cancel support (stops current prediction)

**Error Handling**:
- Token validation before starting
- Replicate API errors shown in log
- FFmpeg errors shown in log
- Network timeouts handled gracefully

---

### Batch Mode

**Workflow**:
```
Build Queue:
  Option A: Scan Folder
    ├─ Recursively find images
    ├─ Cycle through presets (wrap around)
    └─ Add all to queue
  
  Option B: Manual Add
    ├─ Select image
    ├─ Enter prompt
    └─ Add to queue

Run Batch:
  For each item in queue (sequential):
    1. Expand image → {output_folder}/{image_name}_expanded.{ext}
    2. Generate video → {output_folder}/{image_name}_video_{timestamp}.mp4
    3. Update queue table status
    4. Emit batch_item_completed signal
  
  When all complete:
    └─ Emit batch_completed signal

Output:
  For each item:
    ├─ {image_name}_expanded.{ext}
    └─ {image_name}_video_{timestamp}.mp4
```

**Queue Management**:
```python
@dataclass
class BatchItem:
    id: str                          # UUID
    image_path: Path
    prompt: str
    status: str                      # "pending", "processing", "completed", "failed"
    expanded_image: Optional[Path]
    video_output: Optional[Path]
    error_message: Optional[str]
```

**Preset System**:
- User creates named presets: `[("Preset 1", "prompt..."), ...]`
- Stored in `BatchSettings.presets`
- Folder scanner assigns presets cyclically:
  ```python
  for i, image in enumerate(images):
      preset_index = i % len(presets)
      prompt = presets[preset_index][1]
      add_item(image, prompt)
  ```

**UI Behavior**:
- Queue table updates in real-time
- "Open folder" button per completed item
- Progress bar for current item
- Log panel shows all operations
- Cancel stops after current item completes

---

### Lyrics Mode

**Workflow**:
```
User Input:
  ├─ Audio file (mp3, wav, m4a, etc.)
  ├─ Background video (optional)
  ├─ Output folder
  ├─ Aspect ratio (9:16 or 1:1)
  ├─ Resolution (1080x1920, 720x1280, 1080x1080, 2048x2048)
  ├─ Background mode (white or transparent)
  ├─ Render type (standalone, burn_on_background, alpha_overlay)
  └─ Language (auto, en, es, fr, etc.)

Pipeline:
  1. Extract Vocals (Spleeter)
     ├─ Upload audio to Replicate
     ├─ Separate vocals (~2s)
     ├─ Download vocals.wav
     └─ Save: {project}/stems/vocals.wav
  
  2. Transcribe (Whisper)
     ├─ Upload vocals.wav to Replicate
     ├─ Transcribe with OpenAI Whisper (~30-60s)
     ├─ Save raw output: {project}/transcript/raw_whisper.json
     ├─ Normalize to WordToken list (split segments into words)
     ├─ Save: {project}/transcript/words.json
     ├─ Auto-generate phrases (pause detection + max words)
     └─ Save: {project}/transcript/phrases.json
  
  3. Render Lyrics Video
     ├─ Compute Brat-style layout (Qt font metrics)
     ├─ Save: {project}/layout/layout.json
     ├─ Generate ASS subtitle file (karaoke tags)
     ├─ Save: {project}/subtitles/lyrics.ass
     ├─ Render video with FFmpeg
     └─ Save: {project}/renders/{type}_{resolution}.{mp4|mov}

Output:
  Project Folder: {audio_name}__YYYYMMDD_HHMMSS/
  ├─ input/audio.{ext}
  ├─ stems/vocals.wav
  ├─ transcript/
  │   ├─ raw_whisper.json
  │   ├─ words.json
  │   └─ phrases.json
  ├─ layout/layout.json
  ├─ subtitles/lyrics.ass
  ├─ renders/
  │   ├─ white_1080x1920.mp4
  │   ├─ alpha_1080x1920.mov
  │   └─ burned_1080x1920.mp4
  └─ logs/run.log
```

**Word Extraction Algorithm**:
Since OpenAI Whisper only returns phrase-level timestamps, we split evenly:
```python
segment = {
    "text": "How come I can't look away",
    "start": 0.0,
    "end": 3.0
}

words = segment["text"].split()  # ["How", "come", "I", "can't", "look", "away"]
num_words = 6
duration = 3.0 - 0.0 = 3.0
word_duration = 3.0 / 6 = 0.5

WordToken(id=0, text="How", start=0.0, end=0.5)
WordToken(id=1, text="come", start=0.5, end=1.0)
WordToken(id=2, text="I", start=1.0, end=1.5)
WordToken(id=3, text="can't", start=1.5, end=2.0)
WordToken(id=4, text="look", start=2.0, end=2.5)
WordToken(id=5, text="away", start=2.5, end=3.0)
```

**Auto Phrase Algorithm** (`app/core/lyrics_phrase.py`):
```python
def auto_phrase_words(
    words: List[WordToken],
    pause_gap_threshold: float = 0.6,
    max_words_per_phrase: int = 7
) -> List[Phrase]:
    """
    Group words into phrases based on:
    1. Pause gaps (silence between words)
    2. Maximum words per phrase
    """
    phrases = []
    current_phrase_words = []
    phrase_id = 0
    
    for i, word in enumerate(words):
        current_phrase_words.append(word.id)
        
        # Check for phrase boundary
        if i < len(words) - 1:
            next_word = words[i + 1]
            gap = next_word.start - word.end
            
            # Split if gap exceeds threshold OR max words reached
            if gap > pause_gap_threshold or len(current_phrase_words) >= max_words_per_phrase:
                # Create phrase
                phrases.append(Phrase(
                    id=phrase_id,
                    word_ids=current_phrase_words,
                    start=words[current_phrase_words[0]].start,
                    end=words[current_phrase_words[-1]].end
                ))
                phrase_id += 1
                current_phrase_words = []
    
    # Last phrase
    if current_phrase_words:
        phrases.append(Phrase(...))
    
    return phrases
```

**Layout Algorithm** (`app/core/lyrics_layout.py`):
```python
def compute_best_layout(
    words: List[WordToken],
    phrases: List[Phrase],
    width: int,
    height: int,
    margin_l: int, margin_t: int, margin_r: int, margin_b: int,
    font_name: str,
    scale_x: int
) -> LayoutInfo:
    """
    Compute Brat-style layout:
    - Fewer words => BIGGER font
    - More words => smaller font
    - Multi-line wrapping if needed
    - Top-left alignment
    """
    
    usable_width = width - margin_l - margin_r
    usable_height = height - margin_t - margin_b
    
    phrase_layouts = []
    
    for phrase in phrases:
        phrase_words = [words[wid] for wid in phrase.word_ids]
        phrase_text = " ".join([w.text for w in phrase_words])
        
        # Binary search for best font size
        font_size = _find_best_font_size(
            phrase_text,
            usable_width, usable_height,
            font_name, scale_x
        )
        
        # Compute line breaks
        lines = _compute_line_breaks(
            phrase_text,
            font_size, usable_width,
            font_name, scale_x
        )
        
        # Position (top-left)
        x = margin_l
        y = margin_t
        
        phrase_layouts.append(PhraseLayout(
            phrase_id=phrase.id,
            lines=lines,
            font_size=font_size,
            x=x, y=y,
            w=usable_width,
            h=_compute_text_height(lines, font_size, font_name)
        ))
    
    return LayoutInfo(
        target={"w": width, "h": height},
        margins={"l": margin_l, "t": margin_t, "r": margin_r, "b": margin_b},
        phrases=phrase_layouts
    )
```

**ASS Generation** (`app/core/lyrics_ass.py`):
```python
def generate_ass_file(
    output_path: Path,
    words: List[WordToken],
    phrases: List[Phrase],
    layout: LayoutInfo,
    font_name: str,
    scale_x: int,
    blur: float,
    primary_color: str,
    back_color: str,
    alignment: int,
    target_w: int,
    target_h: int
) -> bool:
    """
    Generate ASS subtitle file with karaoke timing.
    
    ASS Format:
    [Script Info]
    ScriptType: v4.00+
    PlayResX: {width}
    PlayResY: {height}
    
    [V4+ Styles]
    Format: Name, Fontname, Fontsize, PrimaryColour, ...
    Style: Default,{font_name},{font_size},{primary_color},...,{alignment},...
    
    [Events]
    Format: Layer, Start, End, Style, Text
    Dialogue: 0,{start},{end},Default,{text_with_karaoke_tags}
    
    Karaoke Tags:
    - \k<duration_cs> : Duration in centiseconds (1/100 second)
    - \N : Line break
    - {\fscx90} : Horizontal scale 90%
    - {\blur0.9} : Blur amount
    """
    
    for phrase in phrases:
        phrase_layout = layout.get_phrase_layout(phrase.id)
        phrase_words = [words[wid] for wid in phrase.word_ids]
        
        # Build karaoke text
        karaoke_text = ""
        for line in phrase_layout.lines:
            line_words = [w for w in phrase_words if w.text in line]
            
            for word in line_words:
                duration_cs = int((word.end - word.start) * 100)
                karaoke_text += f"\\k{duration_cs}{word.text} "
            
            karaoke_text += "\\N"  # Line break
        
        # Write dialogue line
        dialogue = f"Dialogue: 0,{format_time(phrase.start)},{format_time(phrase.end)},Default,{karaoke_text}"
```

**Render Types**:

1. **Standalone White Background**:
   - FFmpeg `color=c=white` source
   - Burn ASS subtitles
   - Mux audio from original/vocals
   - Output: MP4 (H.264)

2. **Standalone Transparent Overlay**:
   - FFmpeg `color=c=black@0.0,format=rgba` source
   - Burn ASS subtitles
   - Mux audio
   - Output: MOV (ProRes 4444 with alpha channel)

3. **Burn onto Background Video**:
   - Input: background video
   - Replace audio with original/vocals
   - Burn ASS subtitles on video
   - Match video length to audio (trim or loop)
   - Output: MP4 (H.264)

**Audio Inclusion**:
- **Standalone White/Transparent**: Uses original input audio (NOT vocals)
- **Burn onto Background**: Uses original input audio (replaces video's audio)
- **Why?** Vocals-only would sound weird; full mix is desired output

---

## Code Patterns & Conventions

### File Naming
```
Single Mode:
  {image_name}_expanded.{ext}
  {image_name}_video_{timestamp}.mp4

Batch Mode:
  {image_name}_expanded.{ext}
  {image_name}_video_{timestamp}.mp4

Lyrics Mode (Project Folder):
  {audio_name}__YYYYMMDD_HHMMSS/
  renders/{type}_{resolution}.{ext}
```

### Timestamp Format
```python
from datetime import datetime

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
# Result: "20260108_123456"
```

### Path Handling
```python
from pathlib import Path

# Use Path objects everywhere
input_path = Path("/path/to/file.mp3")
output_dir = Path("/output")

# Create directories
output_dir.mkdir(parents=True, exist_ok=True)

# File operations
with open(input_path, 'rb') as f:
    data = f.read()

# Name manipulation
name_without_ext = input_path.stem
extension = input_path.suffix
parent_dir = input_path.parent
```

### Error Handling Pattern
```python
# In Workers
try:
    result = blocking_operation()
    self.signals.completed.emit({"result": result})
except SpecificError as e:
    self.signals.failed.emit(f"Specific error: {str(e)}")
except Exception as e:
    self.signals.failed.emit(f"Unexpected error: {str(e)}")

# In Controllers
@Slot(str)
def _on_stage_failed(self, stage, error_msg):
    self.log.emit(f"ERROR: {stage} failed - {error_msg}")
    # Update UI state (re-enable buttons, etc.)
```

### Logging Pattern
```python
# DualLogger (file + UI)
from app.core.logger import DualLogger

logger = DualLogger(
    log_file=log_path,
    ui_callback=self.log_signal.emit
)

logger.info("Normal message")
logger.error("Error message")
logger.debug("Debug message")

# Output:
# - File: [TIMESTAMP] INFO: Normal message
# - UI: [TIMESTAMP] INFO: Normal message
```

### Signal/Slot Connections
```python
# Connect signal to slot
self.controller.log.connect(self._append_log)

# Slot signature must match signal
@Slot(str)
def _append_log(self, message: str):
    self.log_panel.append(message)

# Disconnect (rare)
self.controller.log.disconnect(self._append_log)
```

### Button State Management
```python
# Disable during processing
def _run_all(self):
    self.run_all_btn.setEnabled(False)
    self.cancel_btn.setEnabled(True)
    self.controller.run_all(...)

# Re-enable on completion
@Slot(str, dict)
def _on_stage_completed(self, stage, outputs):
    if stage == "video":
        self.run_all_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
```

### QScrollArea Pattern (Responsive Layout)
```python
# Main layout
main_layout = QVBoxLayout(self)

# Scroll area
scroll_area = QScrollArea()
scroll_area.setWidgetResizable(True)
scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

# Content widget
scroll_content = QWidget()
scroll_layout = QVBoxLayout(scroll_content)

# Add widgets to scroll_layout
scroll_layout.addWidget(my_widget)

# Assemble
scroll_area.setWidget(scroll_content)
main_layout.addWidget(scroll_area)
```

---

## Common Issues & Solutions

### 1. "Nothing happens when pressing button"
**Symptoms**: Button click, no action, no log output.

**Causes**:
- Worker not started (`QThreadPool.globalInstance().start(worker)` missing)
- Signals not connected (`worker.signals.completed.connect(...)` missing)
- Token not set (controller checks token before starting)

**Debug**:
```python
# Add print statements in controller
def run_all(self):
    print(f"[Controller] run_all called")  # Debug
    token = self.token_provider()
    print(f"[Controller] Token: {token}")  # Debug
    if not token:
        print("[Controller] No token!")  # Debug
        return
```

### 2. "ImportError: cannot import name 'Widget' from 'app.ui.widgets'"
**Cause**: Widget not exported in `__init__.py`.

**Solution**:
```python
# app/ui/widgets/__init__.py
from .drop_zone import DropZone
from .file_selector import FileSelector
# etc.

__all__ = [
    "DropZone",
    "FileSelector",
    # etc.
]
```

### 3. "TypeError: __init__() got an unexpected keyword argument"
**Cause**: Incorrect widget initialization signature.

**Solution**: Check widget `__init__` signature:
```python
# Correct
drop_zone = DropZone(label="Drop file", file_filter="*.mp3")

# Wrong
drop_zone = DropZone(label="Drop file", filter="*.mp3")  # Should be 'file_filter'
```

### 4. "Replicate API error: status: 404"
**Cause**: Incorrect model slug or missing version hash.

**Solution**:
```python
# Wrong (no version hash)
model = "owner/model"

# Correct (full version hash)
model = "owner/model:cd1280442535..."

# Use client.run() instead of predictions.create()
output = client.run(model, input={...})
```

### 5. "Replicate API error: status: 422 - Invalid version"
**Cause**: Version hash is incorrect or model changed.

**Solution**: Get correct hash from Replicate API docs:
```javascript
// From Replicate docs
const output = await replicate.run(
  "owner/model:CORRECT_HASH_HERE",
  { input: {...} }
);
```

### 6. "FFmpeg not found" or "command not found: ffmpeg"
**Cause**: FFmpeg not installed or not in PATH.

**Solution**:
```bash
# Install on macOS
brew install ffmpeg

# Verify
ffmpeg -version
```

### 7. "Python imports stale code after changes"
**Cause**: `__pycache__` contains old bytecode.

**Solution**:
```bash
# Remove all cache files
find . -type d -name __pycache__ -exec rm -r {} + 2>/dev/null

# Then restart app
```

### 8. "UI freezes during processing"
**Cause**: Blocking operation in UI thread.

**Solution**: Move to worker:
```python
# Wrong (blocks UI)
def _run_pipeline(self):
    result = replicate_client.expand_image(...)  # BLOCKING!
    self.update_ui(result)

# Correct (worker thread)
def _run_pipeline(self):
    worker = ExpansionWorker(...)
    worker.signals.completed.connect(self._on_done)
    QThreadPool.globalInstance().start(worker)
```

### 9. "Lyrics mode: No words found in transcript"
**Cause**: Whisper output format changed or word extraction failed.

**Solution**: Check raw Whisper output and add debug logging:
```python
def _normalize_transcript(self, transcript_data):
    print(f"Transcript keys: {list(transcript_data.keys())}")
    
    if 'segments' in transcript_data:
        for seg in transcript_data['segments']:
            print(f"Segment keys: {list(seg.keys())}")
    
    # ... extraction logic
```

### 10. "Lyrics video has no audio"
**Cause**: FFmpeg audio mapping incorrect.

**Solution**: Ensure audio is mapped in FFmpeg command:
```python
# Correct
cmd = [
    "ffmpeg",
    "-i", video_source,
    "-i", audio_path,    # Audio input
    "-map", "0:v",       # Map video from first input
    "-map", "1:a",       # Map audio from second input
    "-c:a", "aac",       # Encode audio
    output_path
]
```

---

## Development Workflow

### Setup
```bash
# 1. Clone/navigate to project
cd "/Users/username/Desktop/it does videos"

# 2. Create virtual environment
python3 -m venv .venv

# 3. Activate
source .venv/bin/activate

# 4. Install dependencies
pip install -r requirements.txt

# 5. Install FFmpeg
brew install ffmpeg
```

### Running the App
```bash
# From project root
python -m app

# Or with virtual environment
.venv/bin/python -m app
```

### Making Changes

1. **Edit files** in `app/` directory
2. **Clear cache** if imports are stale:
   ```bash
   find . -type d -name __pycache__ -exec rm -r {} + 2>/dev/null
   ```
3. **Restart app**

### Adding a New UI Component

1. Create widget in `app/ui/widgets/my_widget.py`:
   ```python
   from PySide6.QtWidgets import QWidget
   from PySide6.QtCore import Signal
   
   class MyWidget(QWidget):
       value_changed = Signal(str)
       
       def __init__(self, parent=None):
           super().__init__(parent)
           # Initialize UI
   ```

2. Export in `app/ui/widgets/__init__.py`:
   ```python
   from .my_widget import MyWidget
   
   __all__ = [
       # ... existing
       "MyWidget",
   ]
   ```

3. Use in page:
   ```python
   from app.ui.widgets import MyWidget
   
   widget = MyWidget()
   widget.value_changed.connect(self._on_value_changed)
   layout.addWidget(widget)
   ```

### Adding a New Worker

1. Create worker in appropriate controller file:
   ```python
   class MyWorker(QRunnable):
       signals = WorkerSignals()  # Reuse existing signals class
       
       def __init__(self, ...):
           super().__init__()
           # Store params
       
       @Slot()
       def run(self):
           try:
               # Do work
               self.signals.completed.emit({...})
           except Exception as e:
               self.signals.failed.emit(str(e))
   ```

2. Use in controller:
   ```python
   def run_my_task(self, ...):
       worker = MyWorker(...)
       worker.signals.completed.connect(self._on_completed)
       worker.signals.failed.connect(self._on_failed)
       QThreadPool.globalInstance().start(worker)
   ```

### Adding Settings

1. Add dataclass to `app/core/settings_store.py`:
   ```python
   @dataclass
   class MyModeSettings:
       param1: str = "default"
       param2: int = 10
       
       def to_dict(self) -> Dict[str, Any]:
           return asdict(self)
       
       @classmethod
       def from_dict(cls, data: Dict[str, Any]) -> 'MyModeSettings':
           return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})
   ```

2. Add to SettingsStore:
   ```python
   DEFAULT_SETTINGS = {
       # ... existing
       "mymode": MyModeSettings().to_dict(),
   }
   
   def get_mymode_settings(self) -> MyModeSettings:
       data = self.settings.get("mymode", MyModeSettings().to_dict())
       return MyModeSettings.from_dict(data)
   
   def save_mymode_settings(self, settings: MyModeSettings):
       self.settings["mymode"] = settings.to_dict()
       self._save()
   ```

### Testing Replicate Models

Use the Replicate playground to test models before integrating:
1. Go to https://replicate.com/
2. Find the model (e.g., `soykertje/spleeter`)
3. Test with sample inputs
4. Copy the correct version hash from the API code example
5. Use in your code:
   ```python
   MODEL_SLUG = "owner/model:HASH_FROM_PLAYGROUND"
   ```

---

## Summary of Key Technologies

| Component | Technology | Purpose |
|-----------|-----------|---------|
| GUI Framework | PySide6 (Qt 6) | Cross-platform desktop UI |
| Language | Python 3.x | Core application logic |
| Concurrency | QThreadPool + QRunnable | Background task execution |
| AI Services | Replicate API | Image expansion, video generation, vocal separation, transcription |
| Media Processing | FFmpeg | Video encoding, audio muxing, subtitle burning |
| Settings Storage | JSON files | Persistent configuration |
| Audio Playback | QMediaPlayer + QAudioOutput | Lyrics editor audio controls |
| Subtitles | ASS (Advanced SubStation Alpha) | Karaoke-style lyrics rendering |
| Font Metrics | QFontMetrics | Dynamic text layout computation |
| File I/O | pathlib.Path | Cross-platform path handling |
| HTTP Downloads | requests | Downloading files from URLs |
| Process Execution | subprocess | Running FFmpeg commands |

---

## Files Summary

### Core Files (Business Logic)
- `app/core/settings_store.py`: Configuration and persistence
- `app/core/replicate_client.py`: Replicate API wrapper
- `app/core/single_controller.py`: Single mode orchestration
- `app/core/batch_controller.py`: Batch mode orchestration
- `app/core/lyrics_controller.py`: Lyrics mode orchestration
- `app/core/lyrics_models.py`: Lyrics data structures
- `app/core/lyrics_layout.py`: Brat-style layout computation
- `app/core/lyrics_ass.py`: ASS subtitle generation
- `app/core/lyrics_render.py`: FFmpeg rendering
- `app/core/lyrics_phrase.py`: Auto-phrase algorithm
- `app/core/logger.py`: Dual logger (file + UI)
- `app/core/ffmpeg_utils.py`: FFmpeg helper functions

### UI Files
- `app/ui/app_main_window.py`: Main application window (shell)
- `app/ui/pages/single_page.py`: Single mode UI
- `app/ui/pages/batch_page.py`: Batch mode UI
- `app/ui/pages/lyrics_page.py`: Lyrics mode UI
- `app/ui/widgets/collapsible_section.py`: Expandable section widget
- `app/ui/widgets/drop_zone.py`: Drag-and-drop file picker
- `app/ui/widgets/file_selector.py`: File browser button
- `app/ui/widgets/folder_selector.py`: Folder browser button

### Configuration Files
- `requirements.txt`: Python dependencies
- `.gitignore`: Git ignore patterns
- `README.md`: Project readme

### Entry Point
- `app/__main__.py`: Application entry point

---

## Future Enhancement Ideas

1. **Lyrics Mode Improvements**:
   - Use true word-level timestamp models (e.g., WhisperX with correct version)
   - Add more text styling options (colors, outlines, shadows)
   - Support custom fonts (font file upload)
   - Add animation presets (fade in/out, slide, bounce)
   - Export to other subtitle formats (SRT, VTT)

2. **Batch Mode Improvements**:
   - Parallel processing (multiple workers)
   - Priority queue (reorder items)
   - Retry failed items
   - Import/export queue as CSV/JSON

3. **UI Improvements**:
   - Dark mode
   - Customizable themes
   - Keyboard shortcuts
   - Drag-and-drop anywhere
   - Progress notifications (macOS notification center)

4. **General Features**:
   - Undo/redo system
   - Project templates
   - Cloud storage integration (save to Dropbox, Google Drive)
   - Batch operations (apply edits to multiple projects)
   - Preview before rendering
   - Render queue (schedule multiple renders)

5. **Performance**:
   - Cache expanded images (reuse for multiple prompts)
   - Parallel API calls where possible
   - Background pre-processing
   - Smart polling (exponential backoff)

6. **Error Recovery**:
   - Auto-retry on network errors
   - Resume interrupted operations
   - Checkpoint system (save state periodically)

7. **Analytics**:
   - Track API usage and costs
   - Processing time statistics
   - Success/failure rates

---

## Conclusion

This application is a well-structured PySide6 desktop application with three distinct modes for AI-powered video generation. The architecture follows Qt best practices with clear separation between UI and logic, proper threading for async operations, and comprehensive error handling.

Key strengths:
- **Modular design**: Easy to add new modes or modify existing ones
- **Thread-safe**: No UI freezing, proper signal-slot communication
- **Persistent settings**: User preferences saved between sessions
- **Comprehensive logging**: Debug-friendly with dual logging (file + UI)
- **Canonical data**: Lyrics mode uses standardized JSON formats for interoperability

The codebase is ready for further enhancement and provides a solid foundation for adding new AI models, UI features, or processing capabilities.

---

**Document Version**: 1.0  
**Last Updated**: January 8, 2026  
**Total Lines of Code**: ~5,000+ lines  
**Total Files**: 25+ Python files  
**Dependencies**: PySide6, replicate, requests, pathlib, subprocess, json, datetime

