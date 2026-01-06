#!/usr/bin/env python3
"""Check if ffmpeg is installed and working."""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.ffmpeg_mux import check_ffmpeg_installed, find_ffmpeg, find_ffprobe


def main():
    """Check ffmpeg installation."""
    print("Checking FFmpeg installation...")
    print("-" * 50)
    
    # Check ffmpeg
    ffmpeg_path = find_ffmpeg()
    if ffmpeg_path:
        print(f"✓ ffmpeg found: {ffmpeg_path}")
    else:
        print("✗ ffmpeg not found")
        print("\nTo install ffmpeg:")
        print("  brew install ffmpeg")
        return 1
    
    # Check ffprobe
    ffprobe_path = find_ffprobe()
    if ffprobe_path:
        print(f"✓ ffprobe found: {ffprobe_path}")
    else:
        print("✗ ffprobe not found")
        return 1
    
    # Test ffmpeg
    print("\nTesting ffmpeg...")
    is_installed, version = check_ffmpeg_installed()
    
    if is_installed:
        print(f"✓ {version}")
        print("\n✓ FFmpeg is properly installed and working!")
        return 0
    else:
        print(f"✗ FFmpeg test failed: {version}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

