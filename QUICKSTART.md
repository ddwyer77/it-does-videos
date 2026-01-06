# Quick Start Guide

Get up and running with Batch Video Builder in 5 minutes.

## Prerequisites

- macOS
- Python 3.11+ installed
- Terminal access

## Installation (5 minutes)

### Step 1: Install FFmpeg

```bash
brew install ffmpeg
```

### Step 2: Setup Python Environment

```bash
# Navigate to the project directory
cd "/Users/danieldwyer/Desktop/it does videos"

# Create virtual environment
python3.11 -m venv .venv

# Activate it
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Step 3: Get Replicate API Token

1. Go to https://replicate.com
2. Sign up or log in
3. Go to Account → API Tokens
4. Copy your API token

## Running the App

```bash
# Activate virtual environment (if not already active)
source .venv/bin/activate

# Run the application
python -m app
```

Or use the dev script:

```bash
./scripts/dev_run.sh
```

## First Run Workflow

1. **Enter API Token**
   - Paste your Replicate token
   - Click "Test Token"

2. **Select Folders**
   - Images Folder: Your input images
   - Audios Folder: Your audio files (optional)
   - Output Folder: Where to save results

3. **Enter Prompt**
   - Example: "gentle camera movement with cinematic feel"

4. **Check Cost Estimate**
   - Review the cost before running

5. **Click "Run Batch"**
   - Processing will start automatically
   - Monitor progress in real-time

6. **Get Results**
   - Find videos in: `output_folder/TIMESTAMP/final_videos/`

## Test with Sample Files

For your first test:
- Use 1-3 images (to minimize cost)
- Use 1-2 audio files
- Check the cost estimate (should be ~$0.12-0.40 for 3 images)

## Troubleshooting

### FFmpeg not found
```bash
brew install ffmpeg
```

### Virtual environment issues
```bash
deactivate
rm -rf .venv
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### "No module named PySide6"
```bash
source .venv/bin/activate
pip install -r requirements.txt
```

## Cost Reference

- Image expansion: $0.04 per image
- Video generation: Time-based (typically $0.10-0.30 per 10s video)
- Total for 10 images: ~$2-4

## Next Steps

- Read the full [README.md](README.md) for detailed documentation
- Check the Advanced settings for concurrency control
- Review logs in `output_folder/TIMESTAMP/run_logs/`

## Support

Having issues? Check:
1. FFmpeg is installed: `ffmpeg -version`
2. Python version: `python --version` (should be 3.11+)
3. Virtual environment is activated (look for `(.venv)` in terminal)
4. Replicate token is valid (test in the app)

