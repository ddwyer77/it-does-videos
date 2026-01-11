"""
ASS subtitle generation for lyrics with karaoke timing.
Brat-style formatting with precise word-level timing.
"""
from typing import List
from pathlib import Path

from .lyrics_models import WordToken, Phrase, PhraseLayout, LayoutInfo


def generate_ass_file(
    output_path: Path,
    words: List[WordToken],
    phrases: List[Phrase],
    layout: LayoutInfo,
    font_name: str = "Arial Narrow",
    scale_x: int = 90,
    blur: float = 0.9,
    primary_color: str = "&H000000",  # Black (revealed words)
    outline_color: str = "&H000000",   # Black
    back_color: str = "&H00000000",    # Transparent
    secondary_color: str = "&H00FFFFFF",  # White (unrevealed words) - or transparent for overlay
    alignment: int = 7,  # Top-left (ASS alignment)
    target_w: int = 1080,
    target_h: int = 1920
) -> bool:
    """
    Generate ASS subtitle file with karaoke timing.
    
    Args:
        output_path: Where to save .ass file
        words: List of all word tokens
        phrases: List of phrase groupings
        layout: Pre-computed layout information
        font_name: Font to use
        scale_x: Horizontal scale percentage
        blur: Blur amount
        primary_color: Text color (ASS format &HAABBGGRR)
        outline_color: Outline color
        back_color: Background color (with alpha)
        alignment: ASS alignment code (7 = top-left, 5 = center)
        target_w: Target width
        target_h: Target height
        
    Returns:
        True if successful
    """
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w', encoding='utf-8') as f:
            # Write ASS header
            f.write("[Script Info]\n")
            f.write("Title: Brat-style Lyrics\n")
            f.write("ScriptType: v4.00+\n")
            f.write(f"PlayResX: {target_w}\n")
            f.write(f"PlayResY: {target_h}\n")
            f.write("WrapStyle: 0\n")
            f.write("ScaledBorderAndShadow: yes\n")
            f.write("\n")
            
            # Get margins from layout
            margins = layout.margins
            margin_l = margins.get('l', 120)
            margin_r = margins.get('r', 120)
            
            # For center alignment (5), MarginV should be 0 for true centering
            # For top/bottom alignments (1-3, 7-9), use the layout margin
            if alignment == 5:  # Middle-center
                margin_v = 0
            else:
                margin_v = margins.get('t', 180)  # Vertical margin
            
            # Write styles
            f.write("[V4+ Styles]\n")
            f.write("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n")
            
            # CRITICAL: For center alignment, all phrases must use IDENTICAL style settings
            # except font size. We use ONE base style and override font size per event.
            # This ensures consistent centering.
            
            # Create a single "Default" style
            # Use median font size as base (will be overridden per phrase)
            font_sizes = [pl.font_size for pl in layout.phrases]
            base_font_size = sorted(font_sizes)[len(font_sizes)//2] if font_sizes else 60
            
            f.write(
                f"Style: Default,{font_name},{base_font_size},"
                f"{primary_color},{secondary_color},{outline_color},{back_color},"
                f"0,0,0,0,{scale_x},100,0,0,1,0,0,{alignment},"
                f"{margin_l},{margin_r},{margin_v},1\n"
            )
            
            f.write("\n")
            
            # Write events
            f.write("[Events]\n")
            f.write("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
            
            # Generate ONE Dialogue event per phrase with karaoke timing
            # This ensures the layout is stable and words simply reveal in place
            for phrase in phrases:
                phrase_layout = next((pl for pl in layout.phrases if pl.phrase_id == phrase.id), None)
                if not phrase_layout:
                    continue
                
                # Use "Default" style for ALL phrases to ensure consistent centering
                style_name = "Default"
                
                # Get words for this phrase (in order)
                phrase_words = [w for w in words if w.id in phrase.word_ids]
                if not phrase_words:
                    continue
                
                # Build word lookup by ID
                word_by_id = {w.id: w for w in words}
                
                # Build the FULL phrase text with karaoke timing
                # Override font size for this specific phrase using \fs tag
                # CRITICAL: Add explicit \pos tag to force all phrases to same center position
                center_x = target_w // 2
                center_y = target_h // 2
                karaoke_text = build_karaoke_text_with_overrides(
                    words,
                    phrase_layout.lines_word_ids,
                    blur,
                    scale_x,
                    phrase_layout.font_size,  # Pass phrase-specific font size
                    center_x,
                    center_y
                )
                
                # Start time = phrase start
                start_time = format_ass_time(phrase.start)
                # End time = phrase end (no padding to avoid overlap)
                end_time = format_ass_time(phrase.end)
                
                # Write ONE dialogue event containing the full phrase
                # All use "Default" style for consistent centering
                f.write(
                    f"Dialogue: 0,{start_time},{end_time},{style_name},,0,0,0,,"
                    f"{karaoke_text}\n"
                )
        
        return True
        
    except Exception as e:
        print(f"Error generating ASS file: {e}")
        return False


def build_karaoke_text_with_overrides(
    all_words: List[WordToken],
    lines_word_ids: List[List[int]],
    blur: float,
    scale_x: int,
    font_size: int = None,
    center_x: int = None,
    center_y: int = None
) -> str:
    r"""
    Build ASS karaoke text with \k tags using word IDs (bulletproof).
    
    This generates the FULL phrase text with karaoke timing tags.
    The layout is computed once based on the complete text.
    Karaoke tags control reveal timing without changing layout.
    
    Args:
        all_words: Complete list of all word tokens
        lines_word_ids: List of word ID lists (one per line)
        blur: Blur amount for override tag
        scale_x: Horizontal scale percentage for override tag
        font_size: Optional font size override for this phrase
        center_x: Explicit X position (for \pos tag)
        center_y: Explicit Y position (for \pos tag)
        
    Returns:
        ASS formatted text with karaoke tags and \N line breaks
    """
    # Build word lookup by ID
    word_by_id = {w.id: w for w in all_words}
    
    karaoke_lines = []
    
    for line_word_ids in lines_word_ids:
        line_parts = []
        
        for word_id in line_word_ids:
            word = word_by_id.get(word_id)
            if word:
                # Calculate duration in centiseconds (1/100 second)
                duration_cs = max(1, int(word.duration() * 100))  # Minimum 1cs
                # Escape ASS special characters
                word_text = escape_ass_text(word.text)
                # Add karaoke tag: {\kDURATION}word
                line_parts.append(f"{{\\k{duration_cs}}}{word_text}")
        
        if line_parts:
            # Join words in this line with spaces
            karaoke_lines.append(" ".join(line_parts))
    
    # Join lines with \N (ASS line break)
    full_text = "\\N".join(karaoke_lines)
    
    # Build override tags
    # CRITICAL: Use \pos(x,y) to explicitly position all phrases at same center point
    override_parts = []
    
    if center_x is not None and center_y is not None:
        override_parts.append(f"\\pos({center_x},{center_y})")
    
    override_parts.append(f"\\blur{blur}")
    override_parts.append(f"\\fscx{scale_x}")
    
    if font_size:
        override_parts.append(f"\\fs{font_size}")
    
    prefix = "{" + "".join(override_parts) + "}"
    
    return prefix + full_text


def build_karaoke_text_from_word_ids(
    all_words: List[WordToken],
    lines_word_ids: List[List[int]]
) -> str:
    r"""
    Build ASS karaoke text with \k tags using word IDs (legacy wrapper).
    
    Args:
        all_words: Complete list of all word tokens
        lines_word_ids: List of word ID lists (one per line)
        
    Returns:
        ASS formatted text with karaoke tags and \N line breaks
    """
    return build_karaoke_text_with_overrides(all_words, lines_word_ids, 0.9, 90, None, None, None)


def escape_ass_text(text: str) -> str:
    """
    Escape special characters for ASS format.
    
    Args:
        text: Raw text
        
    Returns:
        Escaped text safe for ASS
    """
    # ASS uses backslash for commands, so we need to escape some characters
    # Curly braces are used for override blocks
    replacements = {
        '{': '\\{',
        '}': '\\}',
        '\\': '\\\\',  # Escape backslashes
    }
    
    for old, new in replacements.items():
        text = text.replace(old, new)
    
    return text


def build_karaoke_text(words: List[WordToken], lines: List[str]) -> str:
    r"""
    Build ASS karaoke text with \k tags for word-level timing.
    (Legacy function for backward compatibility)
    
    Args:
        words: List of word tokens for this phrase
        lines: Pre-computed line breaks
        
    Returns:
        ASS formatted text with karaoke tags
    """
    # Build a map of word text to word objects
    word_map = {w.text: w for w in words}
    
    karaoke_parts = []
    
    for line_idx, line in enumerate(lines):
        line_words = line.split()
        line_parts = []
        
        for word_text in line_words:
            # Find matching word token
            word = word_map.get(word_text)
            if word:
                # Calculate duration in centiseconds (1/100 second)
                duration_cs = int(word.duration() * 100)
                line_parts.append(f"{{\\k{duration_cs}}}{word_text}")
            else:
                # Fallback if word not found (shouldn't happen)
                line_parts.append(word_text)
        
        karaoke_parts.append(" ".join(line_parts))
    
    # Join lines with \N (ASS line break)
    return "\\N".join(karaoke_parts)


def format_ass_time(seconds: float) -> str:
    """
    Format time in seconds to ASS time format (H:MM:SS.CC).
    
    Args:
        seconds: Time in seconds
        
    Returns:
        ASS formatted time string
    """
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    centiseconds = int((seconds % 1) * 100)
    
    return f"{hours}:{minutes:02d}:{secs:02d}.{centiseconds:02d}"

