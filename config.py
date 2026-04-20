"""
Centralized configuration for the Auto Video Generator.
Loads environment variables and provides typed config access.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# === Base Paths ===
BASE_DIR = Path(__file__).parent.resolve()
OUTPUT_DIR = BASE_DIR / "output"
TEMP_DIR = BASE_DIR / "temp"
ASSETS_DIR = BASE_DIR / "assets"
MUSIC_DIR = ASSETS_DIR / "music"
FONTS_DIR = ASSETS_DIR / "fonts"
FRONTEND_DIR = BASE_DIR / "frontend"

# Ensure directories exist
for d in [OUTPUT_DIR, TEMP_DIR, MUSIC_DIR, FONTS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# === API Keys ===
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")

# === TTS Provider ===
TTS_PROVIDER = os.getenv("TTS_PROVIDER", "edge-tts")  # "edge-tts" (free) or "elevenlabs" (premium)

# === Video Settings ===
VIDEO_WIDTH = int(os.getenv("VIDEO_WIDTH", "1920"))
VIDEO_HEIGHT = int(os.getenv("VIDEO_HEIGHT", "1080"))
VIDEO_FPS = int(os.getenv("VIDEO_FPS", "30"))
VIDEO_RESOLUTION = (VIDEO_WIDTH, VIDEO_HEIGHT)

# === ElevenLabs Settings ===
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb")
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2")

# === Pixabay Settings ===
PIXABAY_BASE_URL = "https://pixabay.com/api/"
PIXABAY_IMAGES_PER_SCENE = 3  # Multiple images per scene for variety
PIXABAY_MIN_WIDTH = 1920
PIXABAY_ORIENTATION = "horizontal"

# === Video Assembly Settings ===
TRANSITION_DURATION = 1.0  # seconds
KEN_BURNS_ZOOM_RANGE = (1.0, 1.2)  # Start/end zoom factor
SUBTITLE_FONT_SIZE = 42
SUBTITLE_FONT_COLOR = "white"
SUBTITLE_BG_COLOR = (0, 0, 0)  # Black background
SUBTITLE_BG_OPACITY = 0.65
MUSIC_VOLUME_REDUCTION = 0.12  # Music plays at 12% volume during narration
MUSIC_FADE_DURATION = 3.0  # Fade in/out duration for music

# === Available Transitions ===
TRANSITIONS = [
    "crossfade",
    "slide_left",
    "slide_right",
    "slide_up",
    "zoom_in",
    "fade_through_black",
]

# === Video Styles ===
VIDEO_STYLES = {
    "educational": {
        "description": "Clear, informative style with structured content",
        "tone": "Professional and clear",
        "images_per_scene": 3,
    },
    "motivational": {
        "description": "Uplifting and inspiring content",
        "tone": "Inspiring and energetic",
        "images_per_scene": 2,
    },
    "documentary": {
        "description": "In-depth, narrative-driven exploration",
        "tone": "Authoritative and engaging",
        "images_per_scene": 4,
    },
    "story": {
        "description": "Narrative storytelling format",
        "tone": "Warm and captivating",
        "images_per_scene": 3,
    },
    "news": {
        "description": "News bulletin style, factual and concise",
        "tone": "Formal and factual",
        "images_per_scene": 2,
    },
}

# === Gemini Settings ===
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite")  # GA: gemini-2.5-flash, gemini-2.5-pro
