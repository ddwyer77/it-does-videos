"""
Brat-style lyrics layout algorithm.
Deterministic layout with fewer words => bigger text, more words => smaller text.
"""
from typing import List, Tuple
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QApplication

from .lyrics_models import WordToken, Phrase, PhraseLayout, LayoutInfo


def compute_best_layout(
    words: List[WordToken],
    phrases: List[Phrase],
    target_w: int,
    target_h: int,
    margin_l: int = 120,
    margin_t: int = 180,
    margin_r: int = 120,
    margin_b: int = 180,
    font_name: str = "Arial Narrow",
    scale_x: int = 90
) -> LayoutInfo:
    """
    Compute optimal layout for all phrases using Qt font metrics.
    
    Strategy:
    - Fewer words in phrase => bigger font size
    - More words in phrase => smaller font size
    - Binary search for max font size that fits within margins
    - Multi-line wrapping as needed
    - Store line breaks by word IDs (bulletproof mapping)
    
    Returns:
        LayoutInfo with computed layouts for all phrases
    """
    # Ensure QApplication exists for font metrics
    if not QApplication.instance():
        app = QApplication([])
    
    available_w = target_w - margin_l - margin_r
    available_h = target_h - margin_t - margin_b
    
    phrase_layouts = []
    
    for phrase in phrases:
        # Get words for this phrase (in order)
        phrase_words = [w for w in words if w.id in phrase.word_ids]
        phrase_words.sort(key=lambda w: w.id)  # Ensure order
        
        # Binary search for optimal font size
        min_size = 30
        max_size = 200
        best_size = min_size
        best_lines_word_ids = []
        best_lines_text = []
        
        while min_size <= max_size:
            test_size = (min_size + max_size) // 2
            
            # Test if this size fits
            lines_word_ids, lines_text, fits = test_layout_with_word_ids(
                phrase_words,
                test_size,
                font_name,
                scale_x,
                available_w,
                available_h
            )
            
            if fits:
                best_size = test_size
                best_lines_word_ids = lines_word_ids
                best_lines_text = lines_text
                min_size = test_size + 1  # Try larger
            else:
                max_size = test_size - 1  # Try smaller
        
        # Compute vertical centering
        font = QFont(font_name, best_size)
        font.setStretch(scale_x)
        metrics = QFontMetrics(font)
        
        line_height = metrics.height()
        total_text_height = line_height * len(best_lines_text)
        
        # Center vertically in available space
        y_offset = margin_t + (available_h - total_text_height) // 2
        
        layout = PhraseLayout(
            phrase_id=phrase.id,
            lines_word_ids=best_lines_word_ids,  # Store word IDs
            font_size=best_size,
            x=margin_l,
            y=y_offset,
            w=available_w,
            h=total_text_height,
            lines=best_lines_text  # Convenience text
        )
        phrase_layouts.append(layout)
    
    return LayoutInfo(
        target={"w": target_w, "h": target_h},
        margins={"l": margin_l, "t": margin_t, "r": margin_r, "b": margin_b},
        phrases=phrase_layouts
    )


def test_layout_with_word_ids(
    phrase_words: List[WordToken],
    font_size: int,
    font_name: str,
    scale_x: int,
    max_width: int,
    max_height: int
) -> Tuple[List[List[int]], List[str], bool]:
    """
    Test if phrase fits at given font size within bounds.
    Uses word IDs for deterministic line break mapping.
    
    Returns:
        (lines_word_ids, lines_text, fits)
    """
    font = QFont(font_name, font_size)
    font.setStretch(scale_x)
    metrics = QFontMetrics(font)
    
    # Word-wrap algorithm tracking word IDs
    lines_word_ids = []
    lines_text = []
    current_line_word_ids = []
    current_line_words = []
    
    for word_token in phrase_words:
        # Try adding this word to current line
        test_words = current_line_words + [word_token]
        test_text = " ".join([w.text for w in test_words])
        line_width = metrics.horizontalAdvance(test_text)
        
        if line_width <= max_width or not current_line_words:  # Always add if line empty
            current_line_words.append(word_token)
            current_line_word_ids.append(word_token.id)
        else:
            # Finish current line and start new one
            if current_line_words:
                lines_word_ids.append(current_line_word_ids)
                lines_text.append(" ".join([w.text for w in current_line_words]))
            current_line_words = [word_token]
            current_line_word_ids = [word_token.id]
    
    # Add last line
    if current_line_words:
        lines_word_ids.append(current_line_word_ids)
        lines_text.append(" ".join([w.text for w in current_line_words]))
    
    # Check if all lines fit vertically
    line_height = metrics.height()
    total_height = line_height * len(lines_text)
    
    fits = total_height <= max_height
    
    return lines_word_ids, lines_text, fits


def test_layout(
    text: str,
    font_size: int,
    font_name: str,
    scale_x: int,
    max_width: int,
    max_height: int
) -> Tuple[List[str], bool]:
    """
    Legacy test_layout for backward compatibility.
    
    Returns:
        (lines, fits)
    """
    font = QFont(font_name, font_size)
    font.setStretch(scale_x)
    metrics = QFontMetrics(font)
    
    # Word-wrap algorithm
    words = text.split()
    lines = []
    current_line = []
    
    for word in words:
        test_line = " ".join(current_line + [word])
        line_width = metrics.horizontalAdvance(test_line)
        
        if line_width <= max_width:
            current_line.append(word)
        else:
            if current_line:
                lines.append(" ".join(current_line))
            current_line = [word]
    
    if current_line:
        lines.append(" ".join(current_line))
    
    # Check if all lines fit vertically
    line_height = metrics.height()
    total_height = line_height * len(lines)
    
    fits = total_height <= max_height
    
    return lines, fits

