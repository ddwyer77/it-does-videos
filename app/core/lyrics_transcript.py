"""
Transcript normalization for Lyrics mode.
Converts raw Whisper outputs to canonical WordToken format.
"""
import re
from typing import List, Dict, Any, Optional
from .lyrics_models import WordToken


def normalize_whisper_timestamped(raw_json: Dict[str, Any]) -> List[WordToken]:
    """
    Normalize whisper-timestamped output to WordToken list.
    Handles various output formats from word-level timestamp models.
    
    Args:
        raw_json: Raw output from whisper-timestamped model
        
    Returns:
        List of WordToken with true per-word timing
    """
    words = []
    word_id = 0
    
    # Check if this is incredibly-fast-whisper format (chunks with segment-level timing)
    # If so, use fallback distribution instead
    if "chunks" in raw_json and isinstance(raw_json["chunks"], list):
        chunks = raw_json["chunks"]
        if chunks and isinstance(chunks[0], dict):
            # Check if timestamp is a list [start, end] (segment-level)
            first_chunk = chunks[0]
            if "timestamp" in first_chunk and isinstance(first_chunk["timestamp"], list):
                # This is segment-level, use fallback distribution
                return fallback_even_distribution(raw_json)
    
    # Try common patterns for word-level data
    word_list = None
    
    # Pattern 1: Direct "words" key
    if "words" in raw_json and isinstance(raw_json["words"], list):
        word_list = raw_json["words"]
    
    # Pattern 2: "segments" with "words" in each segment
    elif "segments" in raw_json and isinstance(raw_json["segments"], list):
        for segment in raw_json["segments"]:
            if "words" in segment and isinstance(segment["words"], list):
                if word_list is None:
                    word_list = []
                word_list.extend(segment["words"])
    
    # Pattern 3: "result" -> "words"
    elif "result" in raw_json and "words" in raw_json["result"]:
        word_list = raw_json["result"]["words"]
    
    if not word_list:
        return []
    
    # Normalize each word entry
    prev_end = 0.0
    for item in word_list:
        if not isinstance(item, dict):
            continue
        
        # Extract text (try common key names)
        text = (item.get("word") or item.get("text") or item.get("token") or "").strip()
        if not text:
            continue
        
        # Clean text
        text = clean_word_text(text)
        if not text:
            continue
        
        # Extract timing - handle various formats
        start_val = item.get("start", item.get("timestamp", item.get("time", 0)))
        end_val = item.get("end", item.get("end_time", None))
        
        # Handle timestamp as list [start, end]
        if isinstance(start_val, list) and len(start_val) >= 2:
            start = float(start_val[0])
            end = float(start_val[1])
        else:
            start = float(start_val) if start_val is not None else 0.0
            end = float(end_val) if end_val is not None else start + 0.1
        
        # Ensure valid timing
        start = max(0.0, start)
        end = max(start + 0.01, end)  # Minimum 10ms duration
        
        # Ensure monotonic (words don't overlap)
        if start < prev_end:
            start = prev_end
        if end <= start:
            end = start + 0.1
        
        # Extract confidence if available
        confidence = item.get("confidence", item.get("score", item.get("prob")))
        if confidence is not None:
            confidence = float(confidence)
        
        words.append(WordToken(
            id=word_id,
            text=text,
            start=start,
            end=end,
            confidence=confidence
        ))
        word_id += 1
        prev_end = end
    
    # Handle punctuation attachment
    words = attach_punctuation(words)
    
    return words


def fallback_even_distribution(openai_whisper_raw_json: Dict[str, Any]) -> List[WordToken]:
    """
    Fallback for segment-only timestamps (e.g., OpenAI Whisper, incredibly-fast-whisper).
    Splits segments into words with evenly distributed timing.
    
    Args:
        openai_whisper_raw_json: Raw output from segment-based Whisper models
        
    Returns:
        List of WordToken with distributed timing
    """
    words = []
    word_id = 0
    
    # Handle "chunks" format (incredibly-fast-whisper)
    if "chunks" in openai_whisper_raw_json:
        chunks = openai_whisper_raw_json.get("chunks", [])
        for chunk in chunks:
            text = chunk.get("text", "").strip()
            timestamp = chunk.get("timestamp", [0, 0])
            
            # timestamp is [start, end]
            if isinstance(timestamp, list) and len(timestamp) >= 2:
                start = max(0.0, float(timestamp[0]))
                end = max(0.0, float(timestamp[1]))
            else:
                start = 0.0
                end = 0.0
            
            if not text or end <= start:
                continue
            
            # Tokenize with punctuation handling
            segment_tokens = tokenize_with_punctuation(text)
            
            if not segment_tokens:
                continue
            
            # Distribute timing evenly
            duration = end - start
            token_duration = duration / len(segment_tokens)
            
            for i, token_text in enumerate(segment_tokens):
                token_start = start + (i * token_duration)
                token_end = token_start + token_duration
                
                words.append(WordToken(
                    id=word_id,
                    text=token_text,
                    start=token_start,
                    end=token_end,
                    confidence=None
                ))
                word_id += 1
        
        # Handle punctuation attachment
        words = attach_punctuation(words)
        return words
    
    # Handle "segments" format (OpenAI Whisper)
    segments = openai_whisper_raw_json.get("segments", [])
    
    for segment in segments:
        text = segment.get("text", "").strip()
        start = max(0.0, float(segment.get("start", 0)))
        end = max(0.0, float(segment.get("end", 0)))
        
        if not text or end <= start:
            continue
        
        # Tokenize with punctuation handling
        segment_tokens = tokenize_with_punctuation(text)
        
        if not segment_tokens:
            continue
        
        # Distribute timing evenly
        duration = end - start
        token_duration = duration / len(segment_tokens)
        
        for i, token_text in enumerate(segment_tokens):
            token_start = start + (i * token_duration)
            token_end = token_start + token_duration
            
            words.append(WordToken(
                id=word_id,
                text=token_text,
                start=token_start,
                end=token_end,
                confidence=None
            ))
            word_id += 1
    
    # Handle punctuation attachment
    words = attach_punctuation(words)
    
    return words


def tokenize_with_punctuation(text: str) -> List[str]:
    """
    Tokenize text into words, keeping punctuation attached appropriately.
    
    Examples:
        "Hello, world!" -> ["Hello,", "world!"]
        "can't stop" -> ["can't", "stop"]
        "It's great." -> ["It's", "great."]
    """
    # Pattern: word characters (including apostrophes mid-word) OR punctuation
    # This keeps contractions together but separates standalone punctuation
    pattern = r"\w+(?:['']\\w+)?|[^\w\s]+"
    tokens = re.findall(pattern, text, re.UNICODE)
    
    # Clean and filter
    tokens = [t.strip() for t in tokens if t.strip()]
    
    return tokens


def attach_punctuation(words: List[WordToken]) -> List[WordToken]:
    """
    Attach standalone punctuation tokens to previous word.
    
    Args:
        words: List of word tokens (may include standalone punctuation)
        
    Returns:
        Updated list with punctuation attached
    """
    if not words:
        return words
    
    result = []
    i = 0
    
    while i < len(words):
        current = words[i]
        
        # Check if current word is standalone punctuation
        if is_punctuation_only(current.text):
            # Attach to previous word if exists
            if result:
                prev = result[-1]
                # Merge: update text and extend timing
                prev.text = prev.text + current.text
                prev.end = current.end
            else:
                # No previous word, keep as-is
                result.append(current)
        else:
            # Check if next token is punctuation
            if i + 1 < len(words) and is_punctuation_only(words[i + 1].text):
                next_token = words[i + 1]
                # Attach punctuation to current word
                current.text = current.text + next_token.text
                current.end = next_token.end
                result.append(current)
                i += 1  # Skip next token (already merged)
            else:
                result.append(current)
        
        i += 1
    
    # Re-assign IDs
    for idx, word in enumerate(result):
        word.id = idx
    
    return result


def is_punctuation_only(text: str) -> bool:
    """Check if text consists only of punctuation."""
    return bool(re.match(r'^[^\w\s]+$', text, re.UNICODE))


def clean_word_text(text: str) -> str:
    """
    Clean and normalize word text.
    
    - Normalize quotes and apostrophes
    - Strip whitespace
    - Remove empty strings
    """
    # Normalize fancy quotes/apostrophes
    replacements = {
        '\u2018': "'",  # Left single quote
        '\u2019': "'",  # Right single quote
        '\u201C': '"',  # Left double quote
        '\u201D': '"',  # Right double quote
        '\u2032': "'",  # Prime
        '\u02BC': "'",  # Modifier letter apostrophe
    }
    
    for old, new in replacements.items():
        text = text.replace(old, new)
    
    # Strip whitespace
    text = text.strip()
    
    return text


def save_words_json(path, words: List[WordToken], metadata: Optional[Dict[str, Any]] = None):
    """
    Save words to JSON file with metadata.
    
    Args:
        path: Output path
        words: List of WordToken
        metadata: Optional metadata (source, language, etc.)
    """
    import json
    from datetime import datetime
    
    data = {
        "words": [w.to_dict() for w in words],
        "count": len(words),
        "created_at": datetime.now().isoformat()
    }
    
    if metadata:
        data["source"] = metadata.get("source", "unknown")
        data["language"] = metadata.get("language", "auto")
        data["model"] = metadata.get("model")
    
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def load_words_json(path) -> List[WordToken]:
    """Load words from JSON file."""
    import json
    
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    words_data = data.get("words", [])
    return [WordToken.from_dict(w) for w in words_data]

