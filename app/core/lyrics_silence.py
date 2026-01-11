"""
FFmpeg-based silence detection for lyric phrasing.
Lightweight alternative to ML-based VAD, suitable for API-orchestrator architecture.
"""
import subprocess
import re
from pathlib import Path
from typing import List, Tuple, Dict, Any, Optional
import logging

from .ffmpeg_mux import find_ffmpeg


def detect_silence_gaps_ffmpeg(
    audio_path: Path,
    *,
    noise_db: float = -35.0,
    min_silence: float = 0.18,
    ffmpeg_path: Optional[Path] = None
) -> List[Tuple[float, float]]:
    """
    Detect silence gaps in audio using FFmpeg silencedetect filter.
    
    Args:
        audio_path: Path to audio file (typically vocals.wav)
        noise_db: Noise threshold in dB (default: -35.0, lower = more sensitive)
        min_silence: Minimum silence duration in seconds (default: 0.25)
        ffmpeg_path: Optional explicit ffmpeg path
        
    Returns:
        List of (silence_start, silence_end) tuples in seconds
        
    Raises:
        RuntimeError: If ffmpeg not found or execution fails
    """
    if ffmpeg_path is None:
        ffmpeg_path = find_ffmpeg()
    
    if not ffmpeg_path:
        raise RuntimeError("FFmpeg not found. Install with: brew install ffmpeg")
    
    try:
        # Build silencedetect command
        cmd = [
            str(ffmpeg_path),
            "-i", str(audio_path),
            "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}",
            "-f", "null",
            "-"
        ]
        
        # Run ffmpeg and capture stderr (where silencedetect writes)
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=120
        )
        
        # Parse stderr for silence intervals
        silence_gaps = _parse_silence_output(result.stderr)
        
        logging.info(f"[SilenceDetect] Found {len(silence_gaps)} silence gaps (noise={noise_db}dB, min={min_silence}s)")
        if silence_gaps:
            logging.debug(f"[SilenceDetect] First 3 gaps: {silence_gaps[:3]}")
        
        return silence_gaps
        
    except subprocess.TimeoutExpired:
        raise RuntimeError("FFmpeg silencedetect timed out after 120s")
    except Exception as e:
        raise RuntimeError(f"FFmpeg silencedetect failed: {e}")


def _parse_silence_output(stderr_text: str) -> List[Tuple[float, float]]:
    """
    Parse FFmpeg stderr output for silence_start and silence_end timestamps.
    
    Expected format in stderr:
        [silencedetect @ ...] silence_start: 12.345
        [silencedetect @ ...] silence_end: 13.456 | silence_duration: 1.111
    
    Args:
        stderr_text: FFmpeg stderr output
        
    Returns:
        List of (start, end) tuples
    """
    silence_gaps = []
    current_start = None
    
    # Regex patterns
    start_pattern = re.compile(r'silence_start:\s*(\d+\.?\d*)')
    end_pattern = re.compile(r'silence_end:\s*(\d+\.?\d*)')
    
    for line in stderr_text.split('\n'):
        # Look for silence_start
        start_match = start_pattern.search(line)
        if start_match:
            current_start = float(start_match.group(1))
            continue
        
        # Look for silence_end
        end_match = end_pattern.search(line)
        if end_match and current_start is not None:
            silence_end = float(end_match.group(1))
            silence_gaps.append((current_start, silence_end))
            current_start = None
    
    # Handle case where audio ends in silence (no silence_end)
    # In this case, we simply don't add an incomplete gap
    
    return silence_gaps


def _merge_silence_gaps(gaps: List[Tuple[float, float]], threshold: float = 0.10) -> List[Tuple[float, float]]:
    """
    Merge overlapping or very close silence gaps.
    
    Args:
        gaps: List of (start, end) tuples (may be unsorted/overlapping)
        threshold: Merge gaps closer than this (seconds)
        
    Returns:
        Sorted list of non-overlapping gaps
    """
    if not gaps:
        return []
    
    # Sort by start time
    sorted_gaps = sorted(gaps, key=lambda x: x[0])
    
    merged = [sorted_gaps[0]]
    
    for start, end in sorted_gaps[1:]:
        last_start, last_end = merged[-1]
        
        # Check if overlapping or very close
        if start <= last_end + threshold:
            # Merge: extend the last gap
            merged[-1] = (last_start, max(last_end, end))
        else:
            # Add as new gap
            merged.append((start, end))
    
    return merged


def detect_silence_gaps_twopass(
    audio_path: Path,
    *,
    macro_noise_db: float = -30.0,
    macro_min_silence: float = 0.40,
    micro_noise_db: float = -35.0,
    micro_min_silence: float = 0.15,
    merge_threshold: float = 0.10,
    ffmpeg_path: Optional[Path] = None
) -> Tuple[List[Tuple[float, float]], Dict[str, Any]]:
    """
    Two-pass silence detection: macro (sentences) + micro (clauses).
    Merges overlapping/adjacent gaps.
    
    Args:
        audio_path: Path to vocals.wav
        macro_noise_db: Threshold for long pauses (less sensitive, longer gaps)
        macro_min_silence: Minimum duration for macro pass (e.g., 0.40s)
        micro_noise_db: Threshold for short pauses (more sensitive, shorter gaps)
        micro_min_silence: Minimum duration for micro pass (e.g., 0.15s)
        merge_threshold: Merge gaps closer than this (seconds)
        ffmpeg_path: Optional FFmpeg path
        
    Returns:
        (merged_gaps, stats_dict)
    """
    # Pass 1: Macro (long pauses for sentence boundaries)
    macro_gaps = detect_silence_gaps_ffmpeg(
        audio_path,
        noise_db=macro_noise_db,
        min_silence=macro_min_silence,
        ffmpeg_path=ffmpeg_path
    )
    
    # Pass 2: Micro (short pauses for clause boundaries)
    micro_gaps = detect_silence_gaps_ffmpeg(
        audio_path,
        noise_db=micro_noise_db,
        min_silence=micro_min_silence,
        ffmpeg_path=ffmpeg_path
    )
    
    # Merge and deduplicate
    all_gaps = macro_gaps + micro_gaps
    merged_gaps = _merge_silence_gaps(all_gaps, threshold=merge_threshold)
    
    stats = {
        'macro_count': len(macro_gaps),
        'micro_count': len(micro_gaps),
        'merged_count': len(merged_gaps),
        'params': {
            'macro_noise_db': macro_noise_db,
            'macro_min_silence': macro_min_silence,
            'micro_noise_db': micro_noise_db,
            'micro_min_silence': micro_min_silence,
            'merge_threshold': merge_threshold
        }
    }
    
    logging.info(f"[TwoPassSilence] macro={len(macro_gaps)} micro={len(micro_gaps)} merged={len(merged_gaps)} params=(macro:{macro_noise_db}dB/{macro_min_silence}s, micro:{micro_noise_db}dB/{micro_min_silence}s)")
    
    return merged_gaps, stats


def compute_phrase_breaks_from_silences(
    aligned_words: List[Dict[str, Any]],
    silence_gaps: List[Tuple[float, float]],
    *,
    min_gap_for_break: float = 0.35,
    soft_target_words: Tuple[int, int] = (3, 8),
    hard_max_words: int = 12,
    soft_max_chars: int = 120,
    use_punctuation: bool = True
) -> List[int]:
    """
    Compute phrase break indices by snapping silence gaps to word boundaries.
    Also considers punctuation boundaries and character length for natural phrase breaks.
    
    Args:
        aligned_words: List of {'word': str, 'start': float, 'end': float, ...}
        silence_gaps: List of (silence_start, silence_end) from detect_silence_gaps_ffmpeg
        min_gap_for_break: Minimum gap duration to consider as phrase break (seconds)
        soft_target_words: (min_ideal, max_ideal) words per phrase
        hard_max_words: Absolute maximum words before forcing a break
        soft_max_chars: Soft maximum characters per phrase (prefers breaks near this)
        use_punctuation: Whether to use punctuation as break candidates
        
    Returns:
        List of phrase-starting word indices (0-based)
        Example: [0, 5, 12] means phrases are words[0:5], words[5:12], words[12:]
    """
    if not aligned_words:
        return [0]
    
    n_words = len(aligned_words)
    min_ideal, max_ideal = soft_target_words
    
    # Convert silence gaps to break candidates using midpoint
    candidate_break_times = []
    for silence_start, silence_end in silence_gaps:
        gap_duration = silence_end - silence_start
        if gap_duration >= min_gap_for_break:
            midpoint = (silence_start + silence_end) / 2.0
            candidate_break_times.append((midpoint, gap_duration, 'silence'))
    
    silence_candidate_count = len(candidate_break_times)
    
    # Add punctuation-based break candidates
    punct_candidates = []
    if use_punctuation:
        from .lyrics_text_normalize import is_strong_punct_boundary, is_medium_punct_boundary
        
        for i in range(n_words - 1):
            word_text = aligned_words[i].get('word', '')
            
            # Strong punctuation (. ! ?) - always consider
            if is_strong_punct_boundary(word_text):
                # Break after this word (at i+1)
                break_time = aligned_words[i]['end']
                candidate_break_times.append((break_time, 0.0, 'punct_strong'))
                punct_candidates.append((i, word_text, aligned_words[i]['end']))
                logging.debug(f"[Phrasing] Strong punct break after '{word_text}' at t={break_time:.2f}")
            
            # Medium punctuation (, ; :) - consider if phrase is getting long
            elif is_medium_punct_boundary(word_text):
                break_time = aligned_words[i]['end']
                candidate_break_times.append((break_time, 0.0, 'punct_medium'))
    
    punct_candidate_count = len(punct_candidates)
    
    if punct_candidate_count > 0:
        logging.info(f"[Phrasing] Found {silence_candidate_count} silence + {punct_candidate_count} punctuation break candidates")
    
    # Snap each candidate to nearest word boundary
    snapped_breaks = {}  # idx -> (type, score)
    
    for break_time, gap_duration, break_type in candidate_break_times:
        best_break_idx = None
        best_distance = float('inf')
        
        # Find best word boundary (between word i and i+1)
        for i in range(n_words - 1):
            word_end = aligned_words[i]['end']
            next_start = aligned_words[i + 1]['start']
            
            # Check if break_time falls between these words
            if word_end <= break_time <= next_start:
                # Perfect snap - break between i and i+1
                best_break_idx = i + 1
                best_distance = 0
                break
            
            # Otherwise, find nearest boundary time
            boundary_time = (word_end + next_start) / 2.0
            distance = abs(break_time - boundary_time)
            if distance < best_distance:
                best_distance = distance
                best_break_idx = i + 1
        
        if best_break_idx is not None and best_distance < 1.0:  # Within 1 second
            # Score: silence duration + bonus for punctuation
            score = gap_duration
            if break_type == 'punct_strong':
                score += 2.0  # Strong punctuation gets high priority
            elif break_type == 'punct_medium':
                score += 0.5  # Medium punctuation gets modest boost
            
            # Keep highest score for each index
            if best_break_idx not in snapped_breaks or score > snapped_breaks[best_break_idx][1]:
                snapped_breaks[best_break_idx] = (break_type, score)
    
    # Convert to sorted list
    phrase_breaks = sorted(snapped_breaks.keys())
    
    # Apply soft constraints: merge/split phrases with punctuation and char awareness
    phrase_breaks = _apply_phrase_constraints_with_punct_and_chars(
        aligned_words,
        phrase_breaks,
        snapped_breaks,
        soft_target_words=soft_target_words,
        hard_max_words=hard_max_words,
        soft_max_chars=soft_max_chars
    )
    
    # Always start at 0
    if not phrase_breaks or phrase_breaks[0] != 0:
        phrase_breaks = [0] + phrase_breaks
    
    logging.info(f"[PhraseBreaks] Created {len(phrase_breaks)} phrases from {n_words} words")
    
    return phrase_breaks


def _apply_phrase_constraints_with_punct_and_chars(
    aligned_words: List[Dict[str, Any]],
    breaks: List[int],
    break_info: Dict[int, Tuple[str, float]],
    soft_target_words: Tuple[int, int],
    hard_max_words: int,
    soft_max_chars: int
) -> List[int]:
    """
    Apply soft constraints to phrase breaks with punctuation and character length awareness.
    
    Args:
        aligned_words: List of word dicts
        breaks: List of break indices
        break_info: Dict mapping break_idx -> (break_type, score)
        soft_target_words: (min_ideal, max_ideal)
        hard_max_words: Hard maximum words
        soft_max_chars: Soft maximum characters per phrase
        
    Returns:
        Refined list of breaks
    """
    if not breaks:
        return breaks
    
    n_words = len(aligned_words)
    min_ideal, max_ideal = soft_target_words
    
    # Add final boundary
    if breaks[-1] != n_words:
        breaks = breaks + [n_words]
    
    refined_breaks = [breaks[0]]  # Keep first
    
    for i in range(1, len(breaks)):
        phrase_start = refined_breaks[-1]
        phrase_end = breaks[i]
        phrase_length = phrase_end - phrase_start
        
        # Calculate phrase character length
        phrase_words = [aligned_words[j].get('word', '') for j in range(phrase_start, phrase_end)]
        phrase_text = ' '.join([w for w in phrase_words if w])
        phrase_chars = len(phrase_text)
        
        # Check if this is a punctuation break
        break_type = break_info.get(phrase_end, ('unknown', 0.0))[0] if phrase_end in break_info else 'unknown'
        is_strong_punct = break_type == 'punct_strong'
        
        # Hard word limit: force break
        if phrase_length > hard_max_words:
            # Insert breaks at intervals, preferring punctuation if available
            num_sub_breaks = (phrase_length // max_ideal)
            for j in range(1, num_sub_breaks + 1):
                sub_break = phrase_start + (j * phrase_length // (num_sub_breaks + 1))
                refined_breaks.append(sub_break)
        
        # Strong punctuation: always keep (unless extremely short)
        elif is_strong_punct and phrase_length >= 2:
            refined_breaks.append(phrase_end)
        
        # Phrase exceeds soft char limit: prefer break
        elif phrase_chars > soft_max_chars and phrase_length >= min_ideal:
            # If there's a medium punct or silence candidate, take the break
            if break_type in ('punct_medium', 'silence'):
                refined_breaks.append(phrase_end)
            # Otherwise, still take it if phrase is getting very long in chars
            elif phrase_chars > soft_max_chars * 1.3:  # 30% over limit
                refined_breaks.append(phrase_end)
            else:
                refined_breaks.append(phrase_end)  # Default: keep the break
        
        # Very short phrase: consider merging (unless strong punct)
        elif phrase_length < min_ideal and i < len(breaks) - 1 and not is_strong_punct:
            # Check if next phrase is also short; if so, skip this break
            next_phrase_length = breaks[i + 1] - phrase_end if i + 1 < len(breaks) else 0
            if next_phrase_length < min_ideal:
                # Skip this break (merge with next)
                continue
            refined_breaks.append(phrase_end)
        
        else:
            refined_breaks.append(phrase_end)
    
    # Remove the final boundary (it's just a marker)
    if refined_breaks[-1] == n_words:
        refined_breaks = refined_breaks[:-1]
    
    return refined_breaks


def _apply_phrase_constraints_with_punct(
    aligned_words: List[Dict[str, Any]],
    breaks: List[int],
    break_info: Dict[int, Tuple[str, float]],
    soft_target_words: Tuple[int, int],
    hard_max_words: int
) -> List[int]:
    """
    Apply soft constraints to phrase breaks with punctuation awareness.
    Legacy wrapper for backwards compatibility.
    """
    return _apply_phrase_constraints_with_punct_and_chars(
        aligned_words,
        breaks,
        break_info,
        soft_target_words,
        hard_max_words,
        soft_max_chars=120  # Default char limit
    )


def _apply_phrase_constraints(
    aligned_words: List[Dict[str, Any]],
    breaks: List[int],
    soft_target_words: Tuple[int, int],
    hard_max_words: int
) -> List[int]:
    """Apply soft constraints to phrase breaks (merge short, split long) - legacy fallback."""
    return _apply_phrase_constraints_with_punct(
        aligned_words, breaks, {}, soft_target_words, hard_max_words
    )


def build_guidance_text(
    aligned_words: List[Dict[str, Any]],
    breaks: List[int]
) -> str:
    """
    Build newline-separated guidance text from aligned words and phrase breaks.
    Applies text cleaning to remove extra spaces around punctuation and apostrophes.
    
    Args:
        aligned_words: List of {'word': str, 'start': float, 'end': float}
        breaks: List of phrase-starting indices (e.g., [0, 5, 12])
        
    Returns:
        Newline-separated string where each line is one phrase
    """
    if not aligned_words or not breaks:
        return ""
    
    from .lyrics_text_normalize import clean_text_spacing
    
    phrases = []
    
    # Add end marker
    breaks_with_end = breaks + [len(aligned_words)]
    
    for i in range(len(breaks_with_end) - 1):
        phrase_start = breaks_with_end[i]
        phrase_end = breaks_with_end[i + 1]
        
        # Get words for this phrase
        phrase_words = []
        for j in range(phrase_start, phrase_end):
            if j < len(aligned_words):
                word = aligned_words[j]['word'].strip()
                if word:
                    phrase_words.append(word)
        
        if phrase_words:
            # Join with spaces
            phrase_line = ' '.join(phrase_words)
            # Clean spacing around punctuation and apostrophes
            phrase_line = clean_text_spacing(phrase_line)
            phrases.append(phrase_line)
    
    return '\n'.join(phrases)


def compute_fallback_phrase_breaks(
    aligned_words: List[Dict[str, Any]],
    *,
    min_gap: float = 0.60,
    soft_target_words: Tuple[int, int] = (3, 8),
    hard_max_words: int = 10
) -> List[int]:
    """
    Fallback phrase breaking using only aligned word gaps (no silence detection).
    Used when FFmpeg silencedetect fails.
    
    Args:
        aligned_words: List of {'word': str, 'start': float, 'end': float}
        min_gap: Minimum gap between words to consider as phrase break (seconds)
        soft_target_words: (min_ideal, max_ideal) words per phrase
        hard_max_words: Absolute maximum words before forcing a break
        
    Returns:
        List of phrase-starting word indices
    """
    if not aligned_words:
        return [0]
    
    n_words = len(aligned_words)
    min_ideal, max_ideal = soft_target_words
    
    breaks = [0]  # Always start at 0
    current_phrase_start = 0
    
    for i in range(n_words - 1):
        phrase_length = i - current_phrase_start + 1
        gap = aligned_words[i + 1]['start'] - aligned_words[i]['end']
        
        should_break = False
        
        # Hard constraint: force break if phrase too long
        if phrase_length >= hard_max_words:
            should_break = True
        
        # Significant gap and reasonable length
        elif gap >= min_gap and phrase_length >= min_ideal:
            should_break = True
        
        # Getting long and decent gap
        elif phrase_length >= max_ideal and gap >= min_gap * 0.5:
            should_break = True
        
        if should_break:
            breaks.append(i + 1)
            current_phrase_start = i + 1
    
    logging.info(f"[PhraseBreaks Fallback] Created {len(breaks)} phrases from {n_words} words")
    
    return breaks


def create_phrases_from_audio(
    aligned_words: List[Dict[str, Any]],
    audio_path: Path,
    *,
    macro_noise_db: float = -30.0,
    macro_min_silence: float = 0.40,
    micro_noise_db: float = -35.0,
    micro_min_silence: float = 0.15,
    merge_threshold: float = 0.10,
    soft_max_chars: int = 120,
    use_fallback_on_failure: bool = True,
    # Legacy params for backwards compatibility
    noise_db: Optional[float] = None,
    min_silence: Optional[float] = None
) -> Tuple[List[int], str, Optional[List[Tuple[float, float]]], Optional[Dict[str, Any]]]:
    """
    High-level function to create phrase breaks and guidance text from audio.
    Uses two-pass silence detection (macro + micro) with gap merging.
    
    Args:
        aligned_words: List of {'word': str, 'start': float, 'end': float}
        audio_path: Path to vocals audio file
        macro_noise_db: Threshold for long pauses (default: -30.0 dB)
        macro_min_silence: Minimum duration for macro pass (default: 0.40s)
        micro_noise_db: Threshold for short pauses (default: -35.0 dB)
        micro_min_silence: Minimum duration for micro pass (default: 0.15s)
        merge_threshold: Merge gaps closer than this (default: 0.10s)
        soft_max_chars: Soft maximum characters per phrase (default: 120)
        use_fallback_on_failure: Use gap-based fallback if silence detection fails
        noise_db: Legacy parameter (ignored if macro/micro params provided)
        min_silence: Legacy parameter (ignored if macro/micro params provided)
        
    Returns:
        Tuple of (phrase_breaks, guidance_text, silence_gaps or None, stats_dict or None)
    """
    if not aligned_words:
        return [0], "", None, None
    
    # Try two-pass FFmpeg silence detection
    silence_gaps = None
    silence_stats = None
    
    try:
        # Use two-pass detection for better macro/micro coverage
        silence_gaps, silence_stats = detect_silence_gaps_twopass(
            audio_path,
            macro_noise_db=macro_noise_db,
            macro_min_silence=macro_min_silence,
            micro_noise_db=micro_noise_db,
            micro_min_silence=micro_min_silence,
            merge_threshold=merge_threshold
        )
        
        if silence_gaps:
            # Lower min_gap_for_break to allow micro gaps to influence phrasing
            min_gap_for_break = max(micro_min_silence, 0.15)
            
            phrase_breaks = compute_phrase_breaks_from_silences(
                aligned_words,
                silence_gaps,
                min_gap_for_break=min_gap_for_break,
                soft_max_chars=soft_max_chars,
                use_punctuation=True
            )
        else:
            logging.warning("[SilenceDetect] No silence gaps found, using fallback")
            phrase_breaks = compute_fallback_phrase_breaks(aligned_words)
            
    except Exception as e:
        logging.error(f"[SilenceDetect] Failed: {e}")
        if use_fallback_on_failure:
            logging.info("[SilenceDetect] Using gap-based fallback")
            phrase_breaks = compute_fallback_phrase_breaks(aligned_words)
        else:
            raise
    
    # Build guidance text
    guidance_text = build_guidance_text(aligned_words, phrase_breaks)
    
    return phrase_breaks, guidance_text, silence_gaps, silence_stats

