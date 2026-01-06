"""File system utilities for scanning and filtering media files."""

import os
from pathlib import Path
from typing import List, Optional
import random


# Supported file extensions
IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.heic', '.heif', '.bmp', '.tiff', '.tif'}
AUDIO_EXTENSIONS = {'.mp3', '.wav', '.m4a', '.aac', '.flac', '.ogg'}


def scan_images(folder: Path) -> List[Path]:
    """Scan a folder for supported image files."""
    if not folder.exists() or not folder.is_dir():
        return []
    
    images = []
    for file_path in folder.iterdir():
        if file_path.is_file() and file_path.suffix.lower() in IMAGE_EXTENSIONS:
            images.append(file_path)
    
    return sorted(images, key=lambda p: p.name.lower())


def scan_audios(folder: Path) -> List[Path]:
    """Scan a folder for supported audio files."""
    if not folder.exists() or not folder.is_dir():
        return []
    
    audios = []
    for file_path in folder.iterdir():
        if file_path.is_file() and file_path.suffix.lower() in AUDIO_EXTENSIONS:
            audios.append(file_path)
    
    return sorted(audios, key=lambda p: p.name.lower())


def assign_audios_random(
    num_videos: int,
    audio_paths: List[Path],
    single_audio: Optional[Path] = None
) -> List[Optional[Path]]:
    """
    Assign audio files to videos randomly without repeats until necessary.
    
    Args:
        num_videos: Number of videos to assign audio to
        audio_paths: List of available audio files
        single_audio: If provided, use this audio for all videos
        
    Returns:
        List of audio paths assigned to each video (length = num_videos)
    """
    if single_audio:
        return [single_audio] * num_videos
    
    if not audio_paths:
        return [None] * num_videos
    
    assignments = []
    audio_pool = list(audio_paths)
    
    while len(assignments) < num_videos:
        # Shuffle the pool when starting a new cycle
        random.shuffle(audio_pool)
        
        # Take as many as we need from this cycle
        remaining = num_videos - len(assignments)
        assignments.extend(audio_pool[:remaining])
    
    return assignments


def make_safe_filename(name: str) -> str:
    """Make a filename safe by removing/replacing problematic characters."""
    # Replace common problematic characters
    safe = name.replace('/', '_').replace('\\', '_').replace(':', '_')
    safe = safe.replace('*', '_').replace('?', '_').replace('"', '_')
    safe = safe.replace('<', '_').replace('>', '_').replace('|', '_')
    
    # Remove leading/trailing spaces and dots
    safe = safe.strip('. ')
    
    return safe or 'unnamed'


def ensure_dir(path: Path) -> None:
    """Ensure a directory exists, creating it if necessary."""
    path.mkdir(parents=True, exist_ok=True)


def get_output_paths(output_folder: Path, job_id: str, simple_output: bool = False) -> dict:
    """
    Get all output subfolder paths for a job.
    
    Args:
        output_folder: Base output folder
        job_id: Job ID (timestamp)
        simple_output: If True, output final videos directly to output_folder
        
    Returns:
        Dictionary of output paths
    """
    if simple_output:
        # Simple mode: all files go to output folder root
        paths = {
            'base': output_folder,
            'expanded_images': output_folder / '_temp_expanded',
            'raw_videos': output_folder / '_temp_raw',
            'final_videos': output_folder,  # Final videos go directly here
            'run_logs': output_folder / '_logs',
        }
    else:
        # Standard mode: organized in timestamped subfolders
        base = output_folder / job_id
        paths = {
            'base': base,
            'expanded_images': base / 'expanded_images',
            'raw_videos': base / 'raw_videos',
            'final_videos': base / 'final_videos',
            'run_logs': base / 'run_logs',
        }
    
    return paths

