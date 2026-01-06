# 📑 Project Index

Quick reference guide to all files in the Batch Video Builder project.

---

## 🚀 START HERE

| File | Purpose | When to Use |
|------|---------|-------------|
| **GET_STARTED.md** | 3-step quick start | First time setup |
| **QUICKSTART.md** | 5-minute guide | Want to get running fast |
| **IMPLEMENTATION_COMPLETE.md** | Completion summary | Overview of what was built |

---

## 📚 Documentation

### User Documentation
| File | Purpose | Audience |
|------|---------|----------|
| `README.md` | Complete user manual | All users |
| `QUICKSTART.md` | Quick setup guide | New users |
| `GET_STARTED.md` | 3-step reference | First-time users |
| `ACCEPTANCE_TESTS.md` | Test checklist | Users validating functionality |

### Developer Documentation
| File | Purpose | Audience |
|------|---------|----------|
| `PROJECT_SUMMARY.md` | Architecture overview | Developers extending the app |
| `IMPLEMENTATION_COMPLETE.md` | Build summary | Project stakeholders |
| `INDEX.md` (this file) | File navigation | Everyone |

---

## 💻 Application Code

### Core Application
```
app/
├── __init__.py              # Package initialization
├── __main__.py              # Entry point (run with: python -m app)
├── core/                    # Business logic
│   ├── __init__.py
│   ├── models.py            # Data models (JobItem, JobConfig, etc.)
│   ├── replicate_client.py # Replicate API wrapper
│   ├── ffmpeg_mux.py        # FFmpeg audio/video muxing
│   ├── file_utils.py        # File scanning and utilities
│   ├── scheduler.py         # Queue orchestration
│   ├── cost.py              # Cost estimation
│   └── logger.py            # Logging (file + UI)
└── ui/                      # User interface
    ├── __init__.py
    ├── main_window.py       # Main application window
    └── widgets.py           # Custom UI widgets
```

### Key Files Explained

#### `app/__main__.py`
- Application entry point
- Creates QApplication and MainWindow
- Run with: `python -m app`

#### `app/core/models.py`
- `JobItem`: Represents one image→video conversion
- `JobConfig`: Batch job configuration
- `JobStatus`: Status enum (Queued, Running, Done, Failed, etc.)
- `ModelSpec`: Model definitions (extensible)

#### `app/core/replicate_client.py`
- Wraps Replicate API calls
- `expand_image()`: Bria expand-image model
- `generate_video()`: Minimax Hailuo model
- Handles polling and downloads

#### `app/core/ffmpeg_mux.py`
- FFmpeg detection and execution
- `mux_audio_to_video()`: Main muxing function
- Handles loop/trim behaviors
- Fallback re-encoding

#### `app/core/scheduler.py`
- `BatchScheduler`: Orchestrates 3-stage pipeline
- `ExpandWorker`, `VideoWorker`, `MuxWorker`: QRunnable workers
- Concurrency control
- Retry logic

#### `app/ui/main_window.py`
- Main application window (1000+ lines)
- All UI logic and event handling
- Progress tracking
- Table updates

#### `app/ui/widgets.py`
- `FolderSelector`: Folder picker widget
- `FileSelector`: File picker widget
- `CollapsibleSection`: Expandable group
- `LabeledSlider`: Slider with label

---

## 🛠️ Helper Scripts

| Script | Purpose | Usage |
|--------|---------|-------|
| `scripts/dev_run.sh` | Quick launch script | `./scripts/dev_run.sh` |
| `scripts/check_ffmpeg.py` | Verify FFmpeg installation | `python scripts/check_ffmpeg.py` |
| `scripts/verify_install.py` | Full installation check | `python scripts/verify_install.py` |
| `scripts/package.sh` | Packaging stub (future) | `./scripts/package.sh` |

---

## 📦 Configuration Files

| File | Purpose |
|------|---------|
| `requirements.txt` | Python dependencies (pip) |
| `pyproject.toml` | Project metadata (PEP 621) |
| `.gitignore` | Git ignore rules |

---

## 📖 Documentation Map

### I want to...

**...get started quickly**
→ Read `GET_STARTED.md` (3 steps)

**...understand the full application**
→ Read `README.md` (complete manual)

**...set up in 5 minutes**
→ Read `QUICKSTART.md`

**...test the application**
→ Follow `ACCEPTANCE_TESTS.md`

**...understand the architecture**
→ Read `PROJECT_SUMMARY.md`

**...see what was built**
→ Read `IMPLEMENTATION_COMPLETE.md`

**...extend the application**
→ Read `PROJECT_SUMMARY.md` → "Future Enhancement Opportunities"

**...troubleshoot issues**
→ Check `README.md` → "Troubleshooting" section

---

## 🎯 Common Tasks

### Running the Application
```bash
# Method 1: Direct
source .venv/bin/activate
python -m app

# Method 2: Dev script
./scripts/dev_run.sh
```

### Verifying Installation
```bash
python scripts/verify_install.py
```

### Checking FFmpeg
```bash
python scripts/check_ffmpeg.py
# or
ffmpeg -version
```

### Installing Dependencies
```bash
pip install -r requirements.txt
```

---

## 📂 Output Structure

When you run a batch job, outputs are created in:

```
<output_folder>/
└── <YYYYMMDD_HHMMSS>/           # Job ID (timestamp)
    ├── expanded_images/          # Stage 1: Expanded images
    │   └── filename__expanded.png
    ├── raw_videos/               # Stage 2: Generated videos
    │   └── filename__hailuo.mp4
    ├── final_videos/             # Stage 3: Videos with audio
    │   └── filename__final.mp4
    └── run_logs/                 # Logs and metadata
        ├── run_<timestamp>.log   # Text log
        └── run_<timestamp>.json  # Job manifest
```

---

## 🔍 Finding Information

### Error Messages
1. Check the log panel in the app (bottom section)
2. Check log file: `<output_folder>/<job_id>/run_logs/run_*.log`
3. Check `README.md` → "Troubleshooting"

### Cost Information
- In-app: Cost Estimation section
- Documentation: `README.md` → "Cost Information"
- Code: `app/core/cost.py`

### Model Details
- Code: `app/core/models.py` → `EXPAND_MODEL`, `VIDEO_MODEL`
- Documentation: `README.md` → "Models Used"

### API Integration
- Code: `app/core/replicate_client.py`
- Documentation: `README.md` → "Replicate Integration"

---

## 🧪 Testing

### Manual Testing
Follow the test cases in `ACCEPTANCE_TESTS.md`

### Quick Smoke Test
1. Run with 1 image + 1 audio
2. Check all stages complete
3. Verify output video plays with audio

### Verification Script
```bash
python scripts/verify_install.py
```

---

## 🔧 Development

### Code Structure
- **Separation**: UI (`app/ui/`) vs Core (`app/core/`)
- **Models**: Data structures in `app/core/models.py`
- **Threading**: QThreadPool workers in `app/core/scheduler.py`
- **API**: Replicate wrapper in `app/core/replicate_client.py`

### Adding a New Model
1. Define in `app/core/models.py` as `ModelSpec`
2. Add API method in `app/core/replicate_client.py`
3. Create worker in `app/core/scheduler.py`
4. Update UI in `app/ui/main_window.py`

### Extending the UI
- Custom widgets: `app/ui/widgets.py`
- Main window: `app/ui/main_window.py`
- Use Qt Designer for complex layouts (optional)

---

## 📊 File Statistics

```
Documentation:     7 markdown files
Python code:      15 .py files (~2,500 lines)
Helper scripts:    4 executable scripts
Config files:      3 files
Total:            ~30 files
```

---

## 🎓 Learning Path

### For End Users
1. `GET_STARTED.md` → Quick 3-step setup
2. `QUICKSTART.md` → 5-minute walkthrough
3. `README.md` → Full manual (reference)
4. `ACCEPTANCE_TESTS.md` → Validate functionality

### For Developers
1. `IMPLEMENTATION_COMPLETE.md` → What was built
2. `PROJECT_SUMMARY.md` → Architecture deep-dive
3. `app/core/models.py` → Data structures
4. `app/core/scheduler.py` → Processing pipeline
5. `app/ui/main_window.py` → UI implementation

---

## 🆘 Quick Help

| Issue | Solution |
|-------|----------|
| Can't find where to start | Read `GET_STARTED.md` |
| Installation failing | Run `python scripts/verify_install.py` |
| FFmpeg not found | `brew install ffmpeg` |
| Import errors | `pip install -r requirements.txt` |
| API errors | Test token in app, check Replicate status |
| Need architecture info | Read `PROJECT_SUMMARY.md` |
| Want to extend app | Read `PROJECT_SUMMARY.md` → "Future Enhancements" |

---

## ✅ Quick Reference

**Run the app:**
```bash
python -m app
```

**Verify installation:**
```bash
python scripts/verify_install.py
```

**Check FFmpeg:**
```bash
ffmpeg -version
```

**Install dependencies:**
```bash
pip install -r requirements.txt
```

**Get help:**
- User manual: `README.md`
- Quick start: `GET_STARTED.md`
- Architecture: `PROJECT_SUMMARY.md`

---

## 🎉 You're Ready!

Everything you need is documented and organized. Start with `GET_STARTED.md` and you'll be running in minutes!

**Happy video creating!** 🎥✨

