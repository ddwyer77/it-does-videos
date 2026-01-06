"""FFmpeg utilities for audio/video muxing."""

import subprocess
import shutil
import json
from pathlib import Path
from typing import Optional, Tuple


def find_ffmpeg() -> Optional[Path]:
    """
    Find ffmpeg executable.
    
    Checks in order:
    1. System PATH
    2. Homebrew paths (Apple Silicon and Intel)
    
    Returns:
        Path to ffmpeg or None if not found
    """
    # Check system PATH first
    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path:
        return Path(ffmpeg_path)
    
    # Check common Homebrew paths
    brew_paths = [
        Path("/opt/homebrew/bin/ffmpeg"),  # Apple Silicon
        Path("/usr/local/bin/ffmpeg"),     # Intel Mac
    ]
    
    for path in brew_paths:
        if path.exists():
            return path
    
    return None


def find_ffprobe() -> Optional[Path]:
    """Find ffprobe executable (companion to ffmpeg)."""
    ffprobe_path = shutil.which("ffprobe")
    if ffprobe_path:
        return Path(ffprobe_path)
    
    brew_paths = [
        Path("/opt/homebrew/bin/ffprobe"),
        Path("/usr/local/bin/ffprobe"),
    ]
    
    for path in brew_paths:
        if path.exists():
            return path
    
    return None


def get_duration(media_path: Path, ffprobe_path: Optional[Path] = None) -> Optional[float]:
    """
    Get duration of a media file in seconds.
    
    Args:
        media_path: Path to media file
        ffprobe_path: Optional explicit ffprobe path
        
    Returns:
        Duration in seconds or None if failed
    """
    if ffprobe_path is None:
        ffprobe_path = find_ffprobe()
    
    if not ffprobe_path:
        return None
    
    try:
        cmd = [
            str(ffprobe_path),
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "json",
            str(media_path)
        ]
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        if result.returncode == 0:
            data = json.loads(result.stdout)
            duration_str = data.get('format', {}).get('duration')
            if duration_str:
                return float(duration_str)
        
        return None
        
    except Exception:
        return None


# Alias for compatibility
get_media_duration = get_duration


def mux_audio_to_video(
    video_path: Path,
    audio_path: Path,
    output_path: Path,
    loop_audio: bool = True,
    trim_video: bool = False,
    loop_video_for_long_audio: bool = False,
    ffmpeg_path: Optional[Path] = None
) -> Tuple[bool, Optional[str]]:
    """
    Mux audio onto video using FFmpeg.
    
    Args:
        video_path: Input video file
        audio_path: Input audio file
        output_path: Output video file
        loop_audio: If True and audio shorter than video, loop audio to fill
        trim_video: If True and video longer than audio, trim video to audio length
        ffmpeg_path: Optional explicit ffmpeg path
        
    Returns:
        (success, error_message)
    """
    if ffmpeg_path is None:
        ffmpeg_path = find_ffmpeg()
    
    if not ffmpeg_path:
        return False, "ffmpeg not found. Please install: brew install ffmpeg"
    
    try:
        # Ensure output directory exists
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Get durations
        video_duration = get_duration(video_path)
        audio_duration = get_duration(audio_path)
        
        # Handle long audio: duplicate + reverse video to fill audio length
        if loop_video_for_long_audio and audio_duration and video_duration and audio_duration > video_duration:
            # Create extended video (original + reversed) to match audio
            extended_video = output_path.parent / f"temp_extended_{output_path.name}"
            success, error = _create_extended_video(video_path, audio_duration, extended_video, ffmpeg_path)
            
            if not success:
                return False, f"Failed to create extended video: {error}"
            
            # Now mux the extended video with audio
            cmd = [str(ffmpeg_path), "-y"]
            cmd.extend(["-i", str(extended_video)])
            cmd.extend(["-i", str(audio_path)])
            cmd.extend(["-t", str(audio_duration)])  # Trim to audio duration
            cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"])
            cmd.extend(["-c:a", "aac"])
            cmd.extend([str(output_path)])
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            
            # Clean up temp file
            if extended_video.exists():
                extended_video.unlink()
            
            if result.returncode == 0:
                return True, None
            else:
                return False, f"ffmpeg mux failed: {result.stderr}"
        
        # Build ffmpeg command for standard cases
        cmd = [str(ffmpeg_path), "-y"]  # -y to overwrite
        
        # Handle audio looping if needed
        if loop_audio and audio_duration and video_duration and audio_duration < video_duration:
            # Loop audio to match video
            cmd.extend(["-stream_loop", "-1", "-i", str(audio_path)])
            cmd.extend(["-i", str(video_path)])
            cmd.extend(["-t", str(video_duration)])  # Trim to video duration
        elif trim_video and audio_duration and video_duration and video_duration > audio_duration:
            # Trim video to match audio
            cmd.extend(["-i", str(video_path)])
            cmd.extend(["-i", str(audio_path)])
            cmd.extend(["-t", str(audio_duration)])  # Trim to audio duration
        else:
            # Standard mux
            cmd.extend(["-i", str(video_path)])
            cmd.extend(["-i", str(audio_path)])
        
        # Output options
        cmd.extend([
            "-c:v", "copy",  # Copy video stream (fast)
            "-c:a", "aac",   # Encode audio to AAC
            "-shortest",     # End when shortest stream ends
            str(output_path)
        ])
        
        # Run ffmpeg
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300  # 5 minute timeout
        )
        
        if result.returncode == 0:
            return True, None
        else:
            # If copy failed, try re-encoding video
            if "-c:v copy" in ' '.join(cmd):
                return _mux_with_reencode(
                    video_path, audio_path, output_path,
                    loop_audio, trim_video, ffmpeg_path
                )
            else:
                return False, f"ffmpeg failed: {result.stderr}"
        
    except subprocess.TimeoutExpired:
        return False, "ffmpeg timed out after 5 minutes"
    except Exception as e:
        return False, f"Unexpected error: {str(e)}"


def _create_extended_video(
    video_path: Path,
    target_duration: float,
    output_path: Path,
    ffmpeg_path: Path
) -> Tuple[bool, Optional[str]]:
    """
    Create an extended video by duplicating and reversing to match target duration.
    
    The output will be: original -> reversed -> original -> reversed... (trimmed to target)
    This creates a smooth "there and back" effect.
    
    Args:
        video_path: Input video file
        target_duration: Target duration in seconds
        output_path: Output extended video file
        ffmpeg_path: Path to ffmpeg
        
    Returns:
        (success, error_message)
    """
    try:
        video_duration = get_duration(video_path)
        if not video_duration:
            return False, "Could not determine video duration"
        
        # Calculate how many loops we need (each loop is 2x video duration)
        loop_duration = video_duration * 2  # original + reversed
        num_loops = int(target_duration / loop_duration) + 1
        
        # Create concat filter string: original,reversed,original,reversed...
        # Using reverse filter: [0:v]reverse[r]; then concat [0:v][r]
        concat_parts = []
        for i in range(num_loops):
            concat_parts.append("[0:v]")
            concat_parts.append(f"[r{i}]")
        
        # Build complex filter
        # 1. Create reversed versions
        reverse_filters = []
        for i in range(num_loops):
            reverse_filters.append(f"[0:v]reverse[r{i}]")
        
        # 2. Concatenate all parts
        all_parts = "".join(concat_parts[:num_loops * 2])
        concat_filter = f"{';'.join(reverse_filters)};{all_parts}concat=n={num_loops * 2}:v=1:a=0[outv]"
        
        # Run ffmpeg with complex filter
        cmd = [
            str(ffmpeg_path), "-y",
            "-i", str(video_path),
            "-filter_complex", concat_filter,
            "-map", "[outv]",
            "-t", str(target_duration),
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "18",
            str(output_path)
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        
        if result.returncode == 0:
            return True, None
        else:
            return False, f"ffmpeg filter failed: {result.stderr}"
            
    except Exception as e:
        return False, f"Extended video error: {str(e)}"


def _mux_with_reencode(
    video_path: Path,
    audio_path: Path,
    output_path: Path,
    loop_audio: bool,
    trim_video: bool,
    ffmpeg_path: Path
) -> Tuple[bool, Optional[str]]:
    """
    Mux with video re-encoding (fallback when copy fails).
    """
    try:
        video_duration = get_duration(video_path)
        audio_duration = get_duration(audio_path)
        
        cmd = [str(ffmpeg_path), "-y"]
        
        if loop_audio and audio_duration and video_duration and audio_duration < video_duration:
            cmd.extend(["-stream_loop", "-1", "-i", str(audio_path)])
            cmd.extend(["-i", str(video_path)])
            cmd.extend(["-t", str(video_duration)])
        elif trim_video and audio_duration and video_duration and video_duration > audio_duration:
            cmd.extend(["-i", str(video_path)])
            cmd.extend(["-i", str(audio_path)])
            cmd.extend(["-t", str(audio_duration)])
        else:
            cmd.extend(["-i", str(video_path)])
            cmd.extend(["-i", str(audio_path)])
        
        # Re-encode video with fast preset
        cmd.extend([
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "18",
            "-c:a", "aac",
            "-shortest",
            str(output_path)
        ])
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        
        if result.returncode == 0:
            return True, None
        else:
            return False, f"ffmpeg re-encode failed: {result.stderr}"
            
    except Exception as e:
        return False, f"Re-encode error: {str(e)}"


def extract_last_frame(video_path: Path, output_image_path: Path, ffmpeg_path: Optional[Path] = None) -> Tuple[bool, Optional[str]]:
    """
    Extract the last frame from a video.
    
    Args:
        video_path: Input video file
        output_image_path: Output image file (PNG)
        ffmpeg_path: Optional explicit ffmpeg path
        
    Returns:
        (success, error_message)
    """
    if ffmpeg_path is None:
        ffmpeg_path = find_ffmpeg()
    
    if not ffmpeg_path:
        return False, "ffmpeg not found"
    
    try:
        # Ensure output directory exists
        output_image_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Extract last frame using sseof (seek to end and extract one frame before)
        cmd = [
            str(ffmpeg_path), "-y",
            "-sseof", "-0.5",  # Seek to 0.5s before end
            "-i", str(video_path),
            "-frames:v", "1",  # Extract one frame
            "-q:v", "2",  # High quality
            str(output_image_path)
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        
        if result.returncode == 0 and output_image_path.exists():
            return True, None
        else:
            return False, f"Failed to extract frame: {result.stderr}"
            
    except Exception as e:
        return False, f"Extract frame error: {str(e)}"


def concatenate_videos(video_paths: list, output_path: Path, ffmpeg_path: Optional[Path] = None) -> Tuple[bool, Optional[str]]:
    """
    Concatenate multiple videos together.
    
    Args:
        video_paths: List of input video files (in order)
        output_path: Output concatenated video file
        ffmpeg_path: Optional explicit ffmpeg path
        
    Returns:
        (success, error_message)
    """
    if ffmpeg_path is None:
        ffmpeg_path = find_ffmpeg()
    
    if not ffmpeg_path:
        return False, "ffmpeg not found"
    
    try:
        # Ensure output directory exists
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Create temporary concat list file
        concat_list_path = output_path.parent / f"concat_list_{output_path.stem}.txt"
        
        with open(concat_list_path, 'w') as f:
            for video_path in video_paths:
                # Use absolute paths and escape special characters
                abs_path = str(video_path.resolve())
                f.write(f"file '{abs_path}'\n")
        
        # Concatenate using concat demuxer (fast, no re-encoding if codecs match)
        cmd = [
            str(ffmpeg_path), "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list_path),
            "-c", "copy",  # Copy streams (fast)
            str(output_path)
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        
        # Clean up concat list
        if concat_list_path.exists():
            concat_list_path.unlink()
        
        if result.returncode == 0:
            return True, None
        else:
            # Try with re-encoding if copy failed
            return _concatenate_with_reencode(video_paths, output_path, ffmpeg_path)
            
    except Exception as e:
        # Clean up concat list if it exists
        concat_list_path = output_path.parent / f"concat_list_{output_path.stem}.txt"
        if concat_list_path.exists():
            concat_list_path.unlink()
        return False, f"Concatenate error: {str(e)}"


def _concatenate_with_reencode(video_paths: list, output_path: Path, ffmpeg_path: Path) -> Tuple[bool, Optional[str]]:
    """Concatenate with re-encoding (fallback)."""
    try:
        concat_list_path = output_path.parent / f"concat_list_{output_path.stem}.txt"
        
        with open(concat_list_path, 'w') as f:
            for video_path in video_paths:
                abs_path = str(video_path.resolve())
                f.write(f"file '{abs_path}'\n")
        
        cmd = [
            str(ffmpeg_path), "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list_path),
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "18",
            "-c:a", "aac",
            str(output_path)
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        
        # Clean up
        if concat_list_path.exists():
            concat_list_path.unlink()
        
        if result.returncode == 0:
            return True, None
        else:
            return False, f"Concatenate with re-encode failed: {result.stderr}"
            
    except Exception as e:
        return False, f"Concatenate re-encode error: {str(e)}"


def check_ffmpeg_installed() -> Tuple[bool, Optional[str]]:
    """
    Check if ffmpeg is installed and working.
    
    Returns:
        (is_installed, version_or_error)
    """
    ffmpeg_path = find_ffmpeg()
    
    if not ffmpeg_path:
        return False, "ffmpeg not found. Install with: brew install ffmpeg"
    
    try:
        result = subprocess.run(
            [str(ffmpeg_path), "-version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        
        if result.returncode == 0:
            # Extract version from first line
            first_line = result.stdout.split('\n')[0]
            return True, first_line
        else:
            return False, "ffmpeg found but not working"
            
    except Exception as e:
        return False, f"Error checking ffmpeg: {str(e)}"

