#!/bin/bash
# Development run script

set -e

# Get script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_DIR="$( cd "$SCRIPT_DIR/.." && pwd )"

cd "$PROJECT_DIR"

# Check if virtual environment exists
if [ ! -d ".venv" ]; then
    echo "Virtual environment not found. Creating..."
    python3.11 -m venv .venv
fi

# Activate virtual environment
echo "Activating virtual environment..."
source .venv/bin/activate

# Install/update requirements
echo "Checking requirements..."
pip install -q -r requirements.txt

# Check ffmpeg
echo ""
echo "Checking FFmpeg..."
python scripts/check_ffmpeg.py
FFMPEG_STATUS=$?

if [ $FFMPEG_STATUS -ne 0 ]; then
    echo ""
    echo "WARNING: FFmpeg check failed. Audio muxing will not work."
    echo "Press Enter to continue anyway, or Ctrl+C to abort..."
    read
fi

# Run the application
echo ""
echo "Starting Batch Video Builder..."
echo ""
python -m app

