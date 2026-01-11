"""
Constants for Lyrics mode models and configuration.
Centralized model slugs for easy switching and fallback management.
"""

# Vocal Separation Models
DEMUCS_MODEL_SLUG = "ryan5453/demucs:5a7041cc9b82e5a558fea6b3d7b12dea89625e89da33f0447bd727c2d0ab9e77"
SPLEETER_MODEL_SLUG = "soykertje/spleeter:cd128044253523c86abfd743dea680c88559ad975ccd72378c8433f067ab5d0a"

# Transcription Models
# Note: incredibly-fast-whisper provides segment-level timing (uses fallback distribution)
WHISPER_TIMESTAMPED_MODEL_SLUG = "vaibhavs10/incredibly-fast-whisper:3ab86df6c8f54c11309d4d1f930ac292bad43ace52d10c80d87eb258b3c9f79c"
# OpenAI Whisper is reliable and works well with even distribution (default)
OPENAI_WHISPER_MODEL_SLUG = "openai/whisper:4d50797290df275329f202e48c76360b3f22b08d28c196cbc54600319435f8d2"

# Model display names for UI
SEPARATOR_MODELS = {
    "demucs": "Demucs (Default)",
    "spleeter": "Spleeter (Fallback)"
}

TRANSCRIPTION_MODELS = {
    "openai_whisper": "OpenAI Whisper (Default - Reliable)",
    "whisper_timestamped": "Fast Whisper (Alternative)"
}

# Audio source options
AUDIO_SOURCES = {
    "input_audio": "Original Audio (Full Mix)",
    "vocals_audio": "Vocals Only"
}

