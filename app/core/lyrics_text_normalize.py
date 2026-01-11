"""
Text normalization utilities for lyrics processing.
Handles contraction merging and text cleanup.
"""
from typing import List
import logging
from .lyrics_models import WordToken


def normalize_and_merge_contractions(words: List) -> List:
    """
    Merge split contractions back into single tokens.
    
    Handles patterns like:
    - "can'" + "t" → "can't"
    - "I'" + "m" → "I'm"
    - "you'" + "re" → "you're"
    - "can" + "'" + "t" → "can't" (standalone apostrophe)
    
    Works with both WordToken and AlignedWord objects.
    
    Args:
        words: List of word objects (WordToken or AlignedWord) from alignment
        
    Returns:
        New list with contractions merged
    """
    if not words:
        return words
    
    original_count = len(words)
    merged = []
    i = 0
    merge_count = 0
    
    # Helper to get confidence/probability from either type
    def get_confidence(word):
        """Get confidence or probability value, preferring whichever exists."""
        return getattr(word, 'confidence', None) or getattr(word, 'probability', None)
    
    # Detect word type
    word_type = type(words[0])
    
    while i < len(words):
        current = words[i]
        
        # Check for pattern: "word'" + "suffix"
        if i + 1 < len(words) and current.text.endswith("'"):
            next_word = words[i + 1]
            next_text = next_word.text.strip()
            
            # Check if next token is a contraction suffix (purely alphabetic, short)
            if next_text and next_text.isalpha() and len(next_text) <= 3:
                # Merge
                merged_text = current.text + next_text
                
                # Get confidence values
                curr_conf = get_confidence(current)
                next_conf = get_confidence(next_word)
                merged_conf = None
                if curr_conf is not None and next_conf is not None:
                    merged_conf = min(curr_conf, next_conf)
                elif curr_conf is not None:
                    merged_conf = curr_conf
                elif next_conf is not None:
                    merged_conf = next_conf
                
                # Create merged token of the same type
                if word_type.__name__ == 'WordToken':
                    merged_token = WordToken(
                        id=len(merged),
                        text=merged_text,
                        start=current.start,
                        end=next_word.end,
                        confidence=merged_conf
                    )
                else:  # AlignedWord
                    from .lyrics_guidance import AlignedWord
                    merged_token = AlignedWord(
                        text=merged_text,
                        start=current.start,
                        end=next_word.end,
                        probability=merged_conf
                    )
                
                merged.append(merged_token)
                merge_count += 1
                logging.debug(f"[Normalize] Merged '{current.text}' + '{next_text}' → '{merged_text}'")
                i += 2
                continue
        
        # Check for pattern: "word" + "'" + "suffix"
        if i + 2 < len(words):
            next_word = words[i + 1]
            after_next = words[i + 2]
            
            if next_word.text.strip() == "'" and after_next.text.strip().isalpha() and len(after_next.text.strip()) <= 3:
                # Merge all three
                merged_text = current.text + "'" + after_next.text.strip()
                curr_conf = get_confidence(current)
                
                # Create merged token of the same type
                if word_type.__name__ == 'WordToken':
                    merged_token = WordToken(
                        id=len(merged),
                        text=merged_text,
                        start=current.start,
                        end=after_next.end,
                        confidence=curr_conf
                    )
                else:  # AlignedWord
                    from .lyrics_guidance import AlignedWord
                    merged_token = AlignedWord(
                        text=merged_text,
                        start=current.start,
                        end=after_next.end,
                        probability=curr_conf
                    )
                
                merged.append(merged_token)
                merge_count += 1
                logging.debug(f"[Normalize] Merged '{current.text}' + ' + '{after_next.text}' → '{merged_text}'")
                i += 3
                continue
        
        # No merge, keep as-is
        merged.append(current)
        i += 1
    
    # Reassign IDs for WordToken objects only
    if word_type.__name__ == 'WordToken':
        for new_id, token in enumerate(merged):
            token.id = new_id
    
    final_count = len(merged)
    if merge_count > 0:
        logging.info(f"[Normalize] Merged {merge_count} contractions: {original_count} words → {final_count} words")
        
        # Log sample of changes
        samples = []
        for token in merged[:10]:
            if "'" in token.text:
                samples.append(token.text)
        if samples:
            logging.info(f"[Normalize] Sample contractions: {', '.join(samples[:5])}")
    
    return merged


def clean_text_spacing(text: str) -> str:
    """
    Clean up spacing around punctuation and apostrophes.
    
    Rules:
    - Remove spaces before punctuation: " ?" → "?"
    - Remove spaces around apostrophes: " ' " → "'"
    - Normalize multiple spaces to single space
    
    Args:
        text: Input text
        
    Returns:
        Cleaned text
    """
    import re
    
    # Remove spaces before punctuation
    text = re.sub(r'\s+([.,!?;:])', r'\1', text)
    
    # Remove spaces around apostrophes
    text = re.sub(r"\s+'\s+", "'", text)
    text = re.sub(r"\s+'", "'", text)
    text = re.sub(r"'\s+", "'", text)
    
    # Normalize multiple spaces
    text = re.sub(r'\s+', ' ', text)
    
    return text.strip()


def is_strong_punct_boundary(word_text: str) -> bool:
    """
    Check if a word ends with strong punctuation that indicates phrase boundary.
    
    Strong punctuation: . ! ? … (ellipsis)
    
    Args:
        word_text: Word text to check
        
    Returns:
        True if ends with strong punctuation
    """
    if not word_text:
        return False
    
    # Strip trailing quotes/parens/brackets to get actual punctuation
    # Be careful with escaping: use simple string of chars to strip
    strip_chars = "\"'""')]}"
    text = word_text.rstrip(strip_chars)
    
    if not text:
        return False
    
    # Check last character for single-char punctuation
    if text[-1] in '.!?':
        return True
    
    # Check for ellipsis (unicode or three dots)
    if text.endswith('…') or text.endswith('...'):
        return True
    
    return False


def is_medium_punct_boundary(word_text: str) -> bool:
    """
    Check if a word ends with medium punctuation (comma, semicolon, colon).
    
    Args:
        word_text: Word text to check
        
    Returns:
        True if ends with medium punctuation
    """
    if not word_text:
        return False
    
    # Strip trailing quotes/parens
    text = word_text.rstrip('"\')]}')
    
    if not text:
        return False
    
    return text[-1] in ',;:'

