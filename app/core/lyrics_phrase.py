"""
Phrase segmentation for Lyrics mode.
Groups words into phrases based on pauses, word count, and punctuation.
"""
from typing import List
from .lyrics_models import WordToken, Phrase


def auto_phrase_words(
    words: List[WordToken],
    pause_gap_threshold: float = 0.6,
    max_words_per_phrase: int = 7,
    punctuation_breaks: bool = True
) -> List[Phrase]:
    """
    Automatically group words into phrases.
    
    Rules for phrase boundaries:
    1. Gap between words > pause_gap_threshold
    2. Current phrase has >= max_words_per_phrase
    3. (Optional) Current word ends with strong punctuation: . ! ?
    4. (Optional) Current word ends with medium punctuation: , ; : AND phrase >= 3 words
    
    Args:
        words: List of WordToken
        pause_gap_threshold: Minimum gap (seconds) to start new phrase
        max_words_per_phrase: Maximum words per phrase
        punctuation_breaks: Enable punctuation-based breaks
        
    Returns:
        List of Phrase
    """
    if not words:
        return []
    
    phrases = []
    current_phrase_words = []
    phrase_id = 0
    
    for i, word in enumerate(words):
        current_phrase_words.append(word.id)
        
        # Determine if we should break here
        should_break = False
        
        # Check if this is the last word
        if i == len(words) - 1:
            should_break = True
        else:
            next_word = words[i + 1]
            gap = next_word.start - word.end
            
            # Rule 1: Large gap
            if gap > pause_gap_threshold:
                should_break = True
            
            # Rule 2: Max words reached
            elif len(current_phrase_words) >= max_words_per_phrase:
                should_break = True
            
            # Rule 3 & 4: Punctuation breaks
            elif punctuation_breaks:
                # Strong punctuation: always break
                if ends_with_strong_punctuation(word.text):
                    should_break = True
                # Medium punctuation: break if phrase has enough words
                elif ends_with_medium_punctuation(word.text) and len(current_phrase_words) >= 3:
                    should_break = True
        
        # Create phrase if breaking
        if should_break and current_phrase_words:
            phrase_start = words[current_phrase_words[0]].start
            phrase_end = words[current_phrase_words[-1]].end
            
            phrases.append(Phrase(
                id=phrase_id,
                word_ids=current_phrase_words,
                start=phrase_start,
                end=phrase_end
            ))
            
            phrase_id += 1
            current_phrase_words = []
    
    return phrases


def reflow_phrases_from_index(
    words: List[WordToken],
    start_word_id: int,
    existing_phrases: List[Phrase],
    pause_gap_threshold: float = 0.6,
    max_words_per_phrase: int = 7,
    punctuation_breaks: bool = True
) -> List[Phrase]:
    """
    Reflow phrases starting from a specific word ID.
    Keeps phrases before start_word_id unchanged.
    
    Args:
        words: List of all words
        start_word_id: Word ID to start reflowing from
        existing_phrases: Current phrase list
        pause_gap_threshold: Gap threshold for new phrases
        max_words_per_phrase: Max words for new phrases
        punctuation_breaks: Enable punctuation breaks
        
    Returns:
        New complete phrase list
    """
    # Keep phrases that end before start_word_id
    kept_phrases = []
    reflow_word_ids = set()
    
    for phrase in existing_phrases:
        # If all words in phrase are before start_word_id, keep it
        if all(wid < start_word_id for wid in phrase.word_ids):
            kept_phrases.append(phrase)
        else:
            # Mark these words for reflowing
            reflow_word_ids.update(phrase.word_ids)
    
    # Also include all words from start_word_id onward
    for word in words:
        if word.id >= start_word_id:
            reflow_word_ids.add(word.id)
    
    # Get words to reflow (in order)
    reflow_words = [w for w in words if w.id in reflow_word_ids]
    reflow_words.sort(key=lambda w: w.id)
    
    if not reflow_words:
        return kept_phrases
    
    # Generate new phrases for these words
    new_phrases = auto_phrase_words(
        reflow_words,
        pause_gap_threshold,
        max_words_per_phrase,
        punctuation_breaks
    )
    
    # Reassign phrase IDs sequentially
    next_phrase_id = len(kept_phrases)
    for phrase in new_phrases:
        phrase.id = next_phrase_id
        next_phrase_id += 1
    
    return kept_phrases + new_phrases


def ends_with_strong_punctuation(text: str) -> bool:
    """Check if text ends with strong phrase-ending punctuation."""
    return text.rstrip().endswith(('.', '!', '?'))


def ends_with_medium_punctuation(text: str) -> bool:
    """Check if text ends with medium punctuation (comma, semicolon, colon)."""
    return text.rstrip().endswith((',', ';', ':'))


def get_phrase_for_word(word_id: int, phrases: List[Phrase]) -> int:
    """
    Get phrase ID containing a word ID.
    
    Args:
        word_id: Word ID to search for
        phrases: List of phrases
        
    Returns:
        Phrase ID, or -1 if not found
    """
    for phrase in phrases:
        if word_id in phrase.word_ids:
            return phrase.id
    return -1


def split_phrase_at_word(
    phrase: Phrase,
    split_word_id: int,
    words: List[WordToken]
) -> tuple[Phrase, Phrase]:
    """
    Split a phrase into two at a specific word.
    
    Args:
        phrase: Phrase to split
        split_word_id: Word ID where split occurs (becomes first word of second phrase)
        words: All words (for timing lookup)
        
    Returns:
        Tuple of (first_phrase, second_phrase)
    """
    split_index = phrase.word_ids.index(split_word_id)
    
    # First phrase: words before split
    first_word_ids = phrase.word_ids[:split_index]
    first_start = words[first_word_ids[0]].start if first_word_ids else phrase.start
    first_end = words[first_word_ids[-1]].end if first_word_ids else phrase.start
    
    first_phrase = Phrase(
        id=phrase.id,
        word_ids=first_word_ids,
        start=first_start,
        end=first_end
    )
    
    # Second phrase: words from split onward
    second_word_ids = phrase.word_ids[split_index:]
    second_start = words[second_word_ids[0]].start if second_word_ids else phrase.end
    second_end = words[second_word_ids[-1]].end if second_word_ids else phrase.end
    
    second_phrase = Phrase(
        id=phrase.id + 1,  # Will be reassigned later
        word_ids=second_word_ids,
        start=second_start,
        end=second_end
    )
    
    return first_phrase, second_phrase


def merge_phrases(
    phrase1: Phrase,
    phrase2: Phrase,
    words: List[WordToken]
) -> Phrase:
    """
    Merge two adjacent phrases into one.
    
    Args:
        phrase1: First phrase
        phrase2: Second phrase
        words: All words (for timing lookup)
        
    Returns:
        Merged phrase
    """
    merged_word_ids = phrase1.word_ids + phrase2.word_ids
    merged_start = words[merged_word_ids[0]].start
    merged_end = words[merged_word_ids[-1]].end
    
    return Phrase(
        id=phrase1.id,
        word_ids=merged_word_ids,
        start=merged_start,
        end=merged_end
    )


