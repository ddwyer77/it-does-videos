# Batch Video Builder (Replicate)

A production-ready desktop application for macOS that batch-processes images into 9:16 videos using Replicate's AI models, with automatic audio muxing.

## Features

- **Batch Image Expansion**: Automatically expands images to 9:16 aspect ratio using Bria's expand-image model
- **AI Video Generation**: Converts expanded images to 10-second videos using Minimax Hailuo 2.3
- **Audio Muxing**: Randomly assigns audio files to videos (or use a single audio for all) with FFmpeg
- **Resilient Processing**: Stage-by-stage queue with error handling and manual retry
- **Cost Estimation**: Real-time cost estimates for image expansion and video generation
- **Progress Tracking**: Live progress bars, per-item status tracking, and detailed logging
- **Extensible Architecture**: Designed to easily add more models in the future

## Requirements

- macOS (tested on macOS 10.15+)
- Python 3.11 or higher
- FFmpeg (for audio muxing)
- Replicate API account and token

## Installation

### 1. Install Python Dependencies

```bash
# Create virtual environment
python3.11 -m venv .venv

# Activate virtual environment
source .venv/bin/activate

# Install requirements
pip install -r requirements.txt
```

### 2. Install FFmpeg

FFmpeg is required for audio muxing. Install via Homebrew:

```bash
brew install ffmpeg
```

To verify installation:

```bash
ffmpeg -version
```

### 3. Get Replicate API Token

1. Sign up at [replicate.com](https://replicate.com)
2. Navigate to your account settings
3. Generate an API token
4. Keep this token secure - you'll enter it in the application

## Usage

### Running the Application

```bash
# Make sure virtual environment is activated
source .venv/bin/activate

# Run the application
python -m app
```

### Workflow

1. **Enter API Token**: Paste your Replicate API token and click "Test Token" to verify
2. **Select Folders**:
   - **Images Folder**: Folder containing your input images (JPG, PNG, WEBP, HEIC, etc.)
   - **Audios Folder**: Folder containing audio files (MP3, WAV, M4A, etc.) - optional
   - **Output Folder**: Where processed videos will be saved
3. **Enter Prompt**: Describe the desired video motion/style (e.g., "gentle camera pan across the scene")
4. **Configure Settings** (optional):
   - Audio behavior when audio is shorter than video
   - Audio mode (random 1:1 or single audio for all)
   - Advanced settings (concurrency, cost override, etc.)
5. **Review Cost Estimate**: Check the estimated cost before running
6. **Click "Run Batch"**: Processing will begin automatically
7. **Monitor Progress**: Watch the progress bars and log panel
8. **Handle Errors**: If any items fail, use "Retry Failed" to re-process them

### Output Structure

After running, your output folder will contain:

```
output_folder/
  └── YYYYMMDD_HHMMSS/           # Job ID timestamp
      ├── expanded_images/        # 9:16 expanded images
      │   └── image__expanded.png
      ├── raw_videos/             # Generated videos (no audio)
      │   └── image__hailuo.mp4
      ├── final_videos/           # Final videos with audio
      │   └── image__final.mp4
      └── run_logs/               # Logs and job manifest
          ├── run_YYYYMMDD_HHMMSS.log
          └── run_YYYYMMDD_HHMMSS.json
```

## Configuration

### API Token Storage

The application securely stores your Replicate API token in:
```
~/.batch_video_builder/config.json
```

This file is created with restricted permissions (chmod 600) for security.

### Supported File Types

**Images**: JPG, JPEG, PNG, WEBP, GIF (first frame), HEIC/HEIF, BMP, TIFF

**Audio**: MP3, WAV, M4A, AAC, FLAC, OGG

## Cost Information

### Image Expansion
- **Model**: bria/expand-image
- **Cost**: $0.04 per image
- **Estimation**: Shown automatically in the app

### Video Generation
- **Model**: minimax/hailuo-2.3
- **Cost**: Time-based billing (varies)
- **Estimation**: Can manually set cost per video in Advanced settings for estimation purposes
- **Duration**: Videos are generated at 10 seconds each

### Tips to Minimize Costs
- Test with a small batch first (1-3 images)
- Use the cost estimator before running large batches
- Check Replicate's current pricing at [replicate.com/pricing](https://replicate.com/pricing)

## Advanced Features

### Concurrency Control
Adjust how many items process simultaneously at each stage:
- **Expand concurrency**: 1-5 (default: 2)
- **Video concurrency**: 1-3 (default: 1)  
- **Mux concurrency**: 1-5 (default: 2)

Higher concurrency = faster processing but higher API load.

### Audio Length Behavior
- **Loop audio** (default): If audio is shorter than video, loop it to fill the duration
- **Trim video to audio**: If video is longer than audio, cut the video to match audio length

### Audio Assignment Modes
- **Random 1:1** (default): Assigns each audio to one video, no repeats until all audios are used
- **Single audio for all**: Use the same audio file for all videos

### Retry Failed Items
If any items fail during processing:
1. Click "Retry Failed" to re-process only failed items
2. Failed items restart from the stage where they failed
3. Successful items are not re-processed

## Troubleshooting

### FFmpeg Not Found
```
Error: ffmpeg not found
Solution: Install FFmpeg with: brew install ffmpeg
```

### Replicate API Errors
```
Error: Invalid API token
Solution: Check your token at replicate.com and re-enter it
```

### Out of Memory
```
Solution: Reduce concurrency settings in Advanced section
```

### HEIC/HEIF Images Not Loading
```
Solution: pillow-heif is included in requirements.txt, but if issues persist:
pip install pillow-heif
```

### Application Won't Start
```
Solution: Verify Python version (3.11+) and that all requirements are installed:
python --version
pip install -r requirements.txt
```

## Development

### Project Structure

```
.
├── README.md
├── requirements.txt
├── app/
│   ├── __init__.py
│   ├── __main__.py          # Application entry point
│   ├── core/                # Core processing logic
│   │   ├── models.py        # Data models
│   │   ├── replicate_client.py
│   │   ├── ffmpeg_mux.py
│   │   ├── file_utils.py
│   │   ├── scheduler.py     # Queue orchestration
│   │   ├── cost.py
│   │   └── logger.py
│   └── ui/                  # PySide6 UI components
│       ├── main_window.py
│       └── widgets.py
└── scripts/
    ├── check_ffmpeg.py
    └── dev_run.sh
```

### Running from Source

```bash
# Development mode
source .venv/bin/activate
python -m app
```

### Future Enhancements

The application architecture supports easy addition of:
- More image expansion models (via `ModelSpec` in `core/models.py`)
- More video generation models (same mechanism)
- Additional aspect ratios and video durations
- Batch job resumption after app restart
- Custom video post-processing steps

## Models Used

### Image Expansion
- **Model**: [bria/expand-image](https://replicate.com/bria/expand-image)
- **Purpose**: Expands/outpaints images to target aspect ratio
- **Output**: 9:16 aspect ratio images suitable for video generation

### Video Generation
- **Model**: [minimax/hailuo-2.3](https://replicate.com/minimax/hailuo-2.3)
- **Purpose**: Image-to-video AI model
- **Output**: 10-second MP4 videos

## License

This is a demonstration/MVP application. Modify as needed for your use case.

## Support

For issues or questions:
1. Check the Troubleshooting section above
2. Verify FFmpeg installation: `ffmpeg -version`
3. Check Replicate API status: [replicate.com/status](https://replicate.com/status)
4. Review application logs in the output folder's `run_logs/` directory

## Notes

- **First run**: Allow extra time for model cold starts on Replicate
- **Costs**: Always monitor your Replicate usage dashboard
- **Privacy**: All processing happens locally except for API calls to Replicate
- **Performance**: Video generation can take 1-3 minutes per video depending on Replicate queue

