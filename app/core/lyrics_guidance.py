"""Guidance lyrics processing and forced alignment integration."""

import re
from typing import List, Tuple, Optional
from dataclasses import dataclass
from difflib import SequenceMatcher

from .lyrics_models import WordToken, Phrase


@dataclass
class AlignedWord:
    """Word with alignment timing from forced-alignment model."""
    text: str
    start: float
    end: float
    probability: Optional[float] = None


def normalize_guidance_text(text: str) -> List[str]:
    """
    Normalize guidance text into phrase lines.
    
    Args:
        text: Raw guidance text with newlines separating phrases
        
    Returns:
        List of phrase lines (non-empty, stripped)
    """
    lines = text.split('\n')
    # Strip whitespace and filter empty lines
    normalized = [line.strip() for line in lines if line.strip()]
    return normalized


def tokenize_phrase(phrase_line: str) -> List[str]:
    """
    Tokenize a phrase line into words, keeping punctuation attached.
    
    Handles:
    - Apostrophes within words (can't, don't, I'm)
    - Asterisks for censorship (f*cking, sh*t, d*mn)
    - Trailing punctuation attached to words
    
    Args:
        phrase_line: Single line of lyrics
        
    Returns:
        List of word tokens
    """
    # Regex to match words with internal apostrophes and asterisks, plus trailing punctuation
    # Matches: letters/digits/apostrophes/asterisks, followed by optional trailing punctuation
    pattern = r"[\w'*]+[^\w\s'*]*"
    tokens = re.findall(pattern, phrase_line)
    
    # Filter out empty or whitespace-only tokens
    tokens = [t for t in tokens if t.strip()]
    
    return tokens


def normalize_word_for_matching(word: str) -> str:
    """
    Normalize a word for matching (lowercase, strip punctuation).
    
    Handles apostrophes and asterisks as part of the word.
    
    Args:
        word: Word token
        
    Returns:
        Normalized word for matching
    """
    # Remove all non-word characters except apostrophes and asterisks
    normalized = re.sub(r"[^\w'*]", "", word)
    return normalized.lower()


def build_phrases_from_guidance_lines(
    lines: List[str],
    aligned_words: List[AlignedWord]
) -> Tuple[List[WordToken], List[Phrase]]:
    """
    Build WordTokens and Phrases from guidance lines and aligned words.
    
    This is the core alignment logic:
    1. Tokenize guidance lines into expected words
    2. Match them to aligned words from the model
    3. Interpolate timing for unmatched guidance words
    4. Build phrase boundaries based on line breaks
    
    Args:
        lines: Guidance phrase lines (from normalize_guidance_text)
        aligned_words: Aligned words from forced-alignment model
        
    Returns:
        (word_tokens, phrases) where word_tokens cover all guidance words
        and phrases group them by line
    """
    # Step 1: Tokenize all guidance lines and track which line each word belongs to
    guidance_tokens = []  # List of (word_text, line_idx)
    for line_idx, line in enumerate(lines):
        tokens = tokenize_phrase(line)
        for token in tokens:
            guidance_tokens.append((token, line_idx))
    
    # Step 2: Create normalized sequences for matching
    guidance_normalized = [normalize_word_for_matching(word) for word, _ in guidance_tokens]
    aligned_normalized = [normalize_word_for_matching(aw.text) for aw in aligned_words]
    
    # Step 3: Use SequenceMatcher to align the two sequences
    matcher = SequenceMatcher(None, guidance_normalized, aligned_normalized)
    opcodes = matcher.get_opcodes()
    
    # Step 4: Build WordTokens with timing
    word_tokens: List[WordToken] = []
    word_id = 0
    
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == 'equal' or tag == 'replace':
            # Matched region: guidance[i1:i2] aligns with aligned[j1:j2]
            # Assign timing from aligned words
            guidance_chunk = guidance_tokens[i1:i2]
            aligned_chunk = aligned_words[j1:j2]
            
            # Best effort: pair them up (may not be 1:1 if replace)
            for idx, (guidance_word, line_idx) in enumerate(guidance_chunk):
                if idx < len(aligned_chunk):
                    # Use aligned timing
                    aligned_word = aligned_chunk[idx]
                    word_tokens.append(WordToken(
                        id=word_id,
                        text=guidance_word,  # Use guidance text (preserves punctuation/casing)
                        start=aligned_word.start,
                        end=aligned_word.end,
                        confidence=aligned_word.probability
                    ))
                else:
                    # More guidance words than aligned: interpolate within last aligned word
                    if aligned_chunk:
                        last_aligned = aligned_chunk[-1]
                        # Create tiny gap at end of last aligned word
                        start = last_aligned.end
                        end = start + 0.05
                        word_tokens.append(WordToken(
                            id=word_id,
                            text=guidance_word,
                            start=start,
                            end=end,
                            confidence=None
                        ))
                    else:
                        # No aligned words at all: fallback to 0
                        word_tokens.append(WordToken(
                            id=word_id,
                            text=guidance_word,
                            start=0.0,
                            end=0.05,
                            confidence=None
                        ))
                word_id += 1
        
        elif tag == 'insert':
            # Guidance words not in aligned output: interpolate timing
            guidance_chunk = guidance_tokens[i1:i2]
            
            # Find timing boundaries
            if word_tokens:
                # Interpolate after last word
                last_word = word_tokens[-1]
                gap_start = last_word.end
            else:
                # Start from 0
                gap_start = 0.0
            
            # Find next matched word (if any) to determine gap end
            gap_end = gap_start + 0.1 * len(guidance_chunk)  # Default gap
            for future_tag, future_i1, future_i2, future_j1, future_j2 in opcodes:
                if future_i1 >= i2 and future_j1 < len(aligned_words):
                    # Next matched aligned word
                    gap_end = aligned_words[future_j1].start
                    break
            
            # Distribute timing evenly across inserted words
            num_words = len(guidance_chunk)
            duration_per_word = (gap_end - gap_start) / num_words if num_words > 0 else 0.05
            
            for idx, (guidance_word, line_idx) in enumerate(guidance_chunk):
                start = gap_start + idx * duration_per_word
                end = start + duration_per_word
                word_tokens.append(WordToken(
                    id=word_id,
                    text=guidance_word,
                    start=start,
                    end=end,
                    confidence=None
                ))
                word_id += 1
        
        # tag == 'delete': aligned words not in guidance, ignore them (trust guidance text)
    
    # Step 5: Ensure minimum duration and monotonic timing
    for i, word in enumerate(word_tokens):
        if word.end <= word.start:
            word.end = word.start + 0.05
        if i > 0:
            prev_word = word_tokens[i - 1]
            if word.start < prev_word.end:
                word.start = prev_word.end
                word.end = max(word.end, word.start + 0.05)
    
    # Step 6: Build phrases based on line boundaries
    phrases: List[Phrase] = []
    phrase_id = 0
    current_line_idx = 0
    current_phrase_word_ids = []
    
    for word_idx, (word_text, line_idx) in enumerate(guidance_tokens):
        if line_idx != current_line_idx:
            # New line: finish current phrase
            if current_phrase_word_ids:
                phrase_words = [word_tokens[wid] for wid in current_phrase_word_ids]
                phrases.append(Phrase(
                    id=phrase_id,
                    word_ids=current_phrase_word_ids,
                    start=phrase_words[0].start,
                    end=phrase_words[-1].end
                ))
                phrase_id += 1
            current_phrase_word_ids = []
            current_line_idx = line_idx
        
        current_phrase_word_ids.append(word_idx)
    
    # Finish last phrase
    if current_phrase_word_ids:
        phrase_words = [word_tokens[wid] for wid in current_phrase_word_ids]
        phrases.append(Phrase(
            id=phrase_id,
            word_ids=current_phrase_word_ids,
            start=phrase_words[0].start,
            end=phrase_words[-1].end
        ))
    
    return word_tokens, phrases


def extract_aligned_word_items(raw: any) -> List[dict]:
    """
    Robustly extract word item list from Replicate force-align output.
    
    Handles multiple possible output formats:
    - raw is list -> return raw
    - raw is dict with "wordstamps" key -> return raw["wordstamps"]  (cureau/force-align model)
    - raw is dict with "output" key -> return raw["output"]
    - raw is dict with "words" key -> return raw["words"]
    - raw is dict with nested "data.output" or "data.wordstamps" -> return it
    - raw is dict with nested "result.output" or "result.wordstamps" -> return it
    
    Args:
        raw: Raw output from Replicate force-align model
        
    Returns:
        List of word item dicts, or [] if none found
    """
    # Case 1: raw is already a list
    if isinstance(raw, list):
        return raw
    
    # Case 2: raw is not a dict
    if not isinstance(raw, dict):
        return []
    
    # Case 3: Check common dict keys
    # Try "wordstamps" key (cureau/force-align-wordstamps model)
    if "wordstamps" in raw and isinstance(raw["wordstamps"], list):
        return raw["wordstamps"]
    
    # Try "output" key
    if "output" in raw and isinstance(raw["output"], list):
        return raw["output"]
    
    # Try "words" key
    if "words" in raw and isinstance(raw["words"], list):
        return raw["words"]
    
    # Try nested "data.output"
    if "data" in raw and isinstance(raw["data"], dict):
        if "output" in raw["data"] and isinstance(raw["data"]["output"], list):
            return raw["data"]["output"]
        if "words" in raw["data"] and isinstance(raw["data"]["words"], list):
            return raw["data"]["words"]
        if "wordstamps" in raw["data"] and isinstance(raw["data"]["wordstamps"], list):
            return raw["data"]["wordstamps"]
    
    # Try "result" key
    if "result" in raw and isinstance(raw["result"], list):
        return raw["result"]
    
    # Try nested "result.output"
    if "result" in raw and isinstance(raw["result"], dict):
        if "output" in raw["result"] and isinstance(raw["result"]["output"], list):
            return raw["result"]["output"]
        if "wordstamps" in raw["result"] and isinstance(raw["result"]["wordstamps"], list):
            return raw["result"]["wordstamps"]
    
    # No valid list found
    return []


def parse_aligned_words(items: List[dict], use_probabilities: bool = False) -> List[AlignedWord]:
    """
    Parse aligned words from extracted word item list.
    
    Args:
        items: List of word item dicts from extract_aligned_word_items()
        use_probabilities: Whether to extract probability/confidence scores
        
    Returns:
        List of AlignedWord objects
    """
    aligned_words = []
    
    for item in items:
        if not isinstance(item, dict):
            continue
        
        # Extract word text (try "word" then "text")
        word_text = item.get("word", item.get("text", "")).strip()
        if not word_text:
            continue
        
        # Extract timing (must be numeric)
        try:
            start = float(item.get("start", 0))
            end = float(item.get("end", 0))
        except (ValueError, TypeError):
            continue
        
        # Fix invalid timing: end must be after start
        if end <= start:
            end = start + 0.05
        
        # Extract probability if requested
        probability = None
        if use_probabilities:
            prob_value = item.get("probability", item.get("prob", item.get("confidence")))
            if prob_value is not None:
                try:
                    probability = float(prob_value)
                except (ValueError, TypeError):
                    pass
        
        aligned_words.append(AlignedWord(
            text=word_text,
            start=start,
            end=end,
            probability=probability
        ))
    
    return aligned_words


def parse_aligned_words_from_output(output: any, use_probabilities: bool = False) -> List[AlignedWord]:
    """
    Parse aligned words from force-align model output (LEGACY WRAPPER).
    
    This is a convenience wrapper around extract_aligned_word_items + parse_aligned_words.
    
    Args:
        output: Raw output from force-align model
        use_probabilities: Whether to extract probability scores
        
    Returns:
        List of AlignedWord objects
    """
    items = extract_aligned_word_items(output)
    return parse_aligned_words(items, use_probabilities)


