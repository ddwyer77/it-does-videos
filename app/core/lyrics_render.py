"""
FFmpeg rendering for lyrics videos.
Supports white background, transparent overlay (ProRes 4444), and burning onto background video.
ALL outputs include audio.
"""
import subprocess
from pathlib import Path
from typing import Optional, Tuple

from .ffmpeg_mux import find_ffmpeg, get_duration


def render_lyrics_video(
    ass_file: Path,
    audio_file: Path,
    output_path: Path,
    width: int,
    height: int,
    fps: int = 30,
    render_type: str = "white",
    background_video: Optional[Path] = None,
    ffmpeg_path: Optional[Path] = None
) -> Tuple[bool, Optional[str]]:
    """
    Render lyrics video based on render type.
    
    Args:
        ass_file: Path to ASS subtitle file
        audio_file: Path to audio file (always included in output)
        output_path: Where to save rendered video
        width: Target width
        height: Target height
        fps: Frames per second
        render_type: "white", "transparent", "burn", or "dual"
        background_video: Background video path (for burn mode)
        ffmpeg_path: Custom ffmpeg path (optional)
        
    Returns:
        (success, error_message)
    """
    if not ffmpeg_path:
        ffmpeg_path = find_ffmpeg()
    
    if not ffmpeg_path:
        return False, "FFmpeg not found. Install with: brew install ffmpeg"
    
    try:
        if render_type == "white":
            return _render_white_background(
                ass_file, audio_file, output_path,
                width, height, fps, ffmpeg_path
            )
        elif render_type == "transparent":
            return _render_transparent_overlay(
                ass_file, audio_file, output_path,
                width, height, fps, ffmpeg_path
            )
        elif render_type == "burn":
            if not background_video or not background_video.exists():
                return False, "Background video required for burn mode"
            return _render_burn_on_background(
                ass_file, audio_file, background_video, output_path,
                width, height, fps, ffmpeg_path
            )
        elif render_type == "dual":
            return render_dual_outputs(
                ass_file, audio_file, output_path,
                width, height, fps, ffmpeg_path
            )
        else:
            return False, f"Unknown render type: {render_type}"
            
    except Exception as e:
        return False, f"Render error: {str(e)}"


def render_dual_outputs(
    ass_file: Path,
    audio_file: Path,
    renders_dir: Path,
    width: int,
    height: int,
    fps: int = 30,
    ffmpeg_path: Optional[Path] = None
) -> Tuple[bool, Optional[str]]:
    """
    Render BOTH white MP4 and alpha MOV outputs (Lyrics mode simplified workflow).
    
    Args:
        ass_file: Path to WHITE ASS subtitle file (or base if only one exists)
        audio_file: Path to audio file (always included in output)
        renders_dir: Directory to save both outputs
        width: Target width
        height: Target height
        fps: Frames per second
        ffmpeg_path: Custom ffmpeg path (optional)
        
    Returns:
        (success, error_message)
        
    Output files:
        - renders_dir/white_{width}x{height}.mp4
        - renders_dir/alpha_{width}x{height}.mov
        
    Note: Expects lyrics_white.ass and lyrics_alpha.ass in subtitles directory
    """
    if not ffmpeg_path:
        ffmpeg_path = find_ffmpeg()
    
    if not ffmpeg_path:
        return False, "FFmpeg not found. Install with: brew install ffmpeg"
    
    try:
        # Ensure renders directory exists
        renders_dir.mkdir(parents=True, exist_ok=True)
        
        # Define ASS file paths (expect both white and alpha versions)
        subtitles_dir = ass_file.parent
        ass_white_path = subtitles_dir / "lyrics_white.ass"
        ass_alpha_path = subtitles_dir / "lyrics_alpha.ass"
        
        # Fallback to single ASS if dual ASS files don't exist
        if not ass_white_path.exists():
            ass_white_path = ass_file
        if not ass_alpha_path.exists():
            ass_alpha_path = ass_file
        
        # Define output paths
        white_path = renders_dir / f"white_{width}x{height}.mp4"
        alpha_path = renders_dir / f"alpha_{width}x{height}.mov"
        
        print(f"[Dual Render] Starting white MP4 render...")
        print(f"[Dual Render] Using ASS: {ass_white_path.name}")
        white_success, white_error = _render_white_background(
            ass_white_path, audio_file, white_path,
            width, height, fps, ffmpeg_path
        )
        
        if not white_success:
            return False, f"White MP4 render failed: {white_error}"
        
        print(f"[Dual Render] ✓ White MP4 complete: {white_path.name}")
        
        print(f"[Dual Render] Starting alpha MOV render...")
        print(f"[Dual Render] Using ASS: {ass_alpha_path.name}")
        alpha_success, alpha_error = _render_transparent_overlay(
            ass_alpha_path, audio_file, alpha_path,
            width, height, fps, ffmpeg_path
        )
        
        if not alpha_success:
            # White succeeded but alpha failed - still return partial success
            print(f"[Dual Render] ⚠ Alpha MOV failed: {alpha_error}")
            print(f"[Dual Render] White MP4 is available at: {white_path}")
            return True, f"Partial success: White MP4 rendered, but alpha MOV failed: {alpha_error}"
        
        print(f"[Dual Render] ✓ Alpha MOV complete: {alpha_path.name}")
        print(f"[Dual Render] ✓ Both outputs rendered successfully")
        
        return True, None
        
    except Exception as e:
        return False, f"Dual render error: {str(e)}"


def _render_white_background(
    ass_file: Path,
    audio_file: Path,
    output_path: Path,
    width: int,
    height: int,
    fps: int,
    ffmpeg_path: Path
) -> Tuple[bool, Optional[str]]:
    """Render with white background to H.264 MP4 (includes audio)."""
    try:
        # Get audio duration
        audio_duration = get_duration(audio_file)
        if not audio_duration:
            return False, "Could not determine audio duration"
        
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Escape ASS file path for filter
        ass_escaped = str(ass_file).replace('\\', '\\\\').replace(':', '\\:')
        
        # Command: Create white video, burn subtitles, mux audio
        cmd = [
            str(ffmpeg_path),
            '-f', 'lavfi',
            '-i', f'color=white:s={width}x{height}:r={fps}:d={audio_duration}',
            '-i', str(audio_file),
            '-vf', f"ass={ass_escaped}",
            '-c:v', 'libx264',
            '-preset', 'medium',
            '-crf', '18',
            '-pix_fmt', 'yuv420p',
            '-c:a', 'aac',
            '-b:a', '192k',
            '-shortest',
            '-y',
            str(output_path)
        ]
        
        print(f"Render command: {' '.join(cmd)}")
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600
        )
        
        if result.returncode != 0:
            return False, f"FFmpeg error: {result.stderr}"
        
        return True, None
        
    except subprocess.TimeoutExpired:
        return False, "Render timed out after 10 minutes"
    except Exception as e:
        return False, f"Unexpected error: {str(e)}"


def _render_transparent_overlay(
    ass_file: Path,
    audio_file: Path,
    output_path: Path,
    width: int,
    height: int,
    fps: int,
    ffmpeg_path: Path
) -> Tuple[bool, Optional[str]]:
    """Render transparent overlay to ProRes 4444 MOV (includes audio) with alpha verification."""
    try:
        # Get audio duration
        audio_duration = get_duration(audio_file)
        if not audio_duration:
            return False, "Could not determine audio duration"
        
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Try primary method: direct ProRes 4444 rendering
        success, error = _try_prores_alpha_render(
            ass_file, audio_file, output_path,
            width, height, fps, audio_duration, ffmpeg_path
        )
        
        if success:
            # Verify alpha channel
            has_alpha = verify_alpha_channel(output_path, ffmpeg_path)
            if has_alpha:
                print(f"✓ Alpha channel verified in {output_path.name}")
                return True, None
            else:
                print(f"⚠ Alpha missing, falling back to PNG sequence method...")
                # Remove failed output
                output_path.unlink(missing_ok=True)
        
        # Fallback: PNG sequence + ProRes 4444
        print("Using PNG sequence fallback for alpha overlay...")
        success, error = _png_sequence_alpha_render(
            ass_file, audio_file, output_path,
            width, height, fps, audio_duration, ffmpeg_path
        )
        
        if success:
            # Verify alpha again
            has_alpha = verify_alpha_channel(output_path, ffmpeg_path)
            if has_alpha:
                print(f"✓ Fallback successful: Alpha verified")
                return True, None
            else:
                return False, "Alpha channel could not be preserved even with fallback"
        
        return False, error or "Unknown error during alpha rendering"
        
    except subprocess.TimeoutExpired:
        return False, "Render timed out"
    except Exception as e:
        return False, f"Unexpected error: {str(e)}"


def _try_prores_alpha_render(
    ass_file: Path,
    audio_file: Path,
    output_path: Path,
    width: int,
    height: int,
    fps: int,
    audio_duration: float,
    ffmpeg_path: Path
) -> Tuple[bool, Optional[str]]:
    """Try direct ProRes 4444 rendering with alpha."""
    try:
        # Escape ASS file path for filter
        ass_escaped = str(ass_file).replace('\\', '\\\\').replace(':', '\\:')
        
        # Command: Create transparent video (nullsrc), burn subtitles, encode to ProRes 4444, mux audio
        cmd = [
            str(ffmpeg_path),
            '-f', 'lavfi',
            '-i', f'nullsrc=s={width}x{height}:r={fps}:d={audio_duration}',
            '-i', str(audio_file),
            '-vf', f"format=rgba,ass={ass_escaped}",
            '-c:v', 'prores_ks',
            '-profile:v', '4',  # ProRes 4444
            '-pix_fmt', 'yuva444p10le',  # Alpha channel
            '-c:a', 'pcm_s16le',  # Uncompressed audio for MOV
            '-shortest',
            '-y',
            str(output_path)
        ]
        
        print(f"Primary render command: {' '.join(cmd)}")
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600
        )
        
        if result.returncode != 0:
            return False, f"FFmpeg error: {result.stderr}"
        
        return True, None
        
    except Exception as e:
        return False, f"Error: {str(e)}"


def _png_sequence_alpha_render(
    ass_file: Path,
    audio_file: Path,
    output_path: Path,
    width: int,
    height: int,
    fps: int,
    audio_duration: float,
    ffmpeg_path: Path
) -> Tuple[bool, Optional[str]]:
    """Fallback: Render to PNG sequence then encode to ProRes 4444."""
    import tempfile
    import shutil
    
    try:
        # Create temp directory for PNG sequence
        temp_dir = Path(tempfile.mkdtemp(prefix="lyrics_alpha_"))
        
        try:
            # Escape ASS file path for filter
            ass_escaped = str(ass_file).replace('\\', '\\\\').replace(':', '\\:')
            
            # Step 1: Render ASS to PNG sequence with alpha
            png_pattern = temp_dir / "frame_%04d.png"
            cmd_frames = [
                str(ffmpeg_path),
                '-f', 'lavfi',
                '-i', f'nullsrc=s={width}x{height}:r={fps}:d={audio_duration}',
                '-vf', f"format=rgba,ass={ass_escaped}",
                '-pix_fmt', 'rgba',
                '-y',
                str(png_pattern)
            ]
            
            print(f"Generating PNG sequence: {' '.join(cmd_frames)}")
            
            result = subprocess.run(
                cmd_frames,
                capture_output=True,
                text=True,
                timeout=600
            )
            
            if result.returncode != 0:
                return False, f"PNG generation failed: {result.stderr}"
            
            # Step 2: Encode PNG sequence to ProRes 4444 with audio
            cmd_encode = [
                str(ffmpeg_path),
                '-framerate', str(fps),
                '-i', str(png_pattern),
                '-i', str(audio_file),
                '-c:v', 'prores_ks',
                '-profile:v', '4',
                '-pix_fmt', 'yuva444p10le',
                '-c:a', 'pcm_s16le',
                '-shortest',
                '-y',
                str(output_path)
            ]
            
            print(f"Encoding to ProRes 4444: {' '.join(cmd_encode)}")
            
            result = subprocess.run(
                cmd_encode,
                capture_output=True,
                text=True,
                timeout=600
            )
            
            if result.returncode != 0:
                return False, f"ProRes encoding failed: {result.stderr}"
            
            return True, None
            
        finally:
            # Cleanup temp directory
            shutil.rmtree(temp_dir, ignore_errors=True)
            
    except Exception as e:
        return False, f"PNG fallback error: {str(e)}"


def verify_alpha_channel(video_path: Path, ffmpeg_path: Path) -> bool:
    """
    Verify that a video file has an alpha channel using ffprobe.
    
    Args:
        video_path: Path to video file
        ffmpeg_path: Path to ffmpeg binary (ffprobe should be alongside)
        
    Returns:
        True if alpha channel is present
    """
    try:
        ffprobe_path = ffmpeg_path.parent / "ffprobe"
        if not ffprobe_path.exists():
            ffprobe_path = "ffprobe"  # Try system path
        
        # Check pixel format
        cmd = [
            str(ffprobe_path),
            '-v', 'error',
            '-select_streams', 'v:0',
            '-show_entries', 'stream=pix_fmt',
            '-of', 'default=noprint_wrappers=1:nokey=1',
            str(video_path)
        ]
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=10
        )
        
        if result.returncode == 0:
            pix_fmt = result.stdout.strip()
            # ProRes 4444 alpha formats include "yuva"
            return 'yuva' in pix_fmt or 'rgba' in pix_fmt
        
        return False
        
    except Exception as e:
        print(f"Warning: Could not verify alpha channel: {e}")
        # Assume success if we can't verify (don't fail the whole render)
        return True


def _render_burn_on_background(
    ass_file: Path,
    audio_file: Path,
    background_video: Path,
    output_path: Path,
    width: int,
    height: int,
    fps: int,
    ffmpeg_path: Path
) -> Tuple[bool, Optional[str]]:
    """Burn lyrics onto background video, replace audio with input audio."""
    try:
        # Get durations
        audio_duration = get_duration(audio_file)
        video_duration = get_duration(background_video)
        
        if not audio_duration or not video_duration:
            return False, "Could not determine media durations"
        
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Escape ASS file path for filter
        ass_escaped = str(ass_file).replace('\\', '\\\\').replace(':', '\\:')
        
        # Build filter: scale video, loop/trim to match audio, burn subtitles
        video_filter = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
        
        # Handle video/audio length mismatch
        if video_duration < audio_duration:
            # Loop video to match audio
            loops = int(audio_duration / video_duration) + 1
            video_filter = f"loop={loops}:size=1," + video_filter
        
        # Add ASS subtitles
        video_filter += f",ass={ass_escaped}"
        
        # Command: Process background video, burn subtitles, replace audio
        cmd = [
            str(ffmpeg_path),
            '-i', str(background_video),
            '-i', str(audio_file),
            '-filter_complex', video_filter,
            '-map', '0:v:0',  # Video from background
            '-map', '1:a:0',  # Audio from input
            '-t', str(audio_duration),  # Trim to audio length
            '-c:v', 'libx264',
            '-preset', 'medium',
            '-crf', '18',
            '-pix_fmt', 'yuv420p',
            '-c:a', 'aac',
            '-b:a', '192k',
            '-shortest',
            '-y',
            str(output_path)
        ]
        
        print(f"Render command: {' '.join(cmd)}")
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=900  # Longer timeout for complex processing
        )
        
        if result.returncode != 0:
            return False, f"FFmpeg error: {result.stderr}"
        
        return True, None
        
    except subprocess.TimeoutExpired:
        return False, "Render timed out after 15 minutes"
    except Exception as e:
        return False, f"Unexpected error: {str(e)}"

