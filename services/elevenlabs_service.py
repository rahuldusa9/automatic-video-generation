"""
TTS Service — Dual provider: Edge TTS (free, no API key) + ElevenLabs (premium).
Edge TTS uses Microsoft Edge's neural voices — high quality, many languages, completely free.
ElevenLabs offers premium AI voices but requires an API key and paid plan.
"""

import asyncio
import logging
import json
from pathlib import Path
from mutagen.mp3 import MP3

import edge_tts

import config

logger = logging.getLogger(__name__)


class TTSService:
    """
    Text-to-speech service with dual provider support.
    - Edge TTS: Free Microsoft neural voices (400+ voices, 100+ languages, no API key)
    - ElevenLabs: Premium AI voices (requires API key & paid plan)
    """

    def __init__(self):
        self.provider = config.TTS_PROVIDER
        self._elevenlabs_client = None
        self._edge_voices_cache = None

        if self.provider == "elevenlabs":
            if not config.ELEVENLABS_API_KEY:
                logger.warning("ElevenLabs API key not set, falling back to edge-tts")
                self.provider = "edge-tts"
            else:
                try:
                    from elevenlabs.client import ElevenLabs
                    self._elevenlabs_client = ElevenLabs(api_key=config.ELEVENLABS_API_KEY)
                    logger.info("ElevenLabs TTS initialized")
                except Exception as e:
                    logger.warning(f"ElevenLabs init failed: {e}, falling back to edge-tts")
                    self.provider = "edge-tts"

        logger.info(f"TTS Provider: {self.provider}")

    # ========================
    # Voice Listing
    # ========================

    async def get_voices(self) -> list[dict]:
        """
        Get all available voices for the current provider.
        Returns a unified format: {voice_id, name, language, gender, provider}
        """
        if self.provider == "elevenlabs":
            return await self._get_elevenlabs_voices()
        else:
            return await self._get_edge_voices()

    async def _get_edge_voices(self) -> list[dict]:
        """Fetch all available Edge TTS voices (400+ neural voices)."""
        if self._edge_voices_cache is not None:
            return self._edge_voices_cache

        try:
            voices_raw = await edge_tts.list_voices()

            voices = []
            for v in voices_raw:
                short_name = v.get("ShortName", "")
                friendly_name = v.get("FriendlyName", short_name)
                locale = v.get("Locale", "")
                gender = v.get("Gender", "Unknown")
                language = v.get("Locale", "")

                # Parse language name from locale
                # e.g., "en-US" -> "English (US)"
                lang_display = self._locale_to_display(locale, friendly_name)

                voices.append({
                    "voice_id": short_name,
                    "name": friendly_name,
                    "language": lang_display,
                    "locale": locale,
                    "gender": gender,
                    "provider": "edge-tts",
                })

            # Sort by locale then gender
            voices.sort(key=lambda v: (v["locale"], v["gender"], v["name"]))
            self._edge_voices_cache = voices
            logger.info(f"Loaded {len(voices)} Edge TTS voices")
            return voices

        except Exception as e:
            logger.error(f"Failed to fetch Edge TTS voices: {e}")
            # Return a small default set
            return [
                {"voice_id": "en-US-JennyNeural", "name": "Jenny (US Female)", "language": "English (US)", "locale": "en-US", "gender": "Female", "provider": "edge-tts"},
                {"voice_id": "en-US-GuyNeural", "name": "Guy (US Male)", "language": "English (US)", "locale": "en-US", "gender": "Male", "provider": "edge-tts"},
                {"voice_id": "en-GB-SoniaNeural", "name": "Sonia (UK Female)", "language": "English (UK)", "locale": "en-GB", "gender": "Female", "provider": "edge-tts"},
                {"voice_id": "en-IN-NeerjaNeural", "name": "Neerja (India Female)", "language": "English (India)", "locale": "en-IN", "gender": "Female", "provider": "edge-tts"},
                {"voice_id": "hi-IN-SwaraNeural", "name": "Swara (Hindi Female)", "language": "Hindi (India)", "locale": "hi-IN", "gender": "Female", "provider": "edge-tts"},
            ]

    async def _get_elevenlabs_voices(self) -> list[dict]:
        """Fetch available ElevenLabs voices."""
        if not self._elevenlabs_client:
            return []

        try:
            response = await asyncio.to_thread(
                self._elevenlabs_client.voices.get_all
            )
            voices = [
                {
                    "voice_id": v.voice_id,
                    "name": v.name,
                    "language": "Multilingual",
                    "locale": "multi",
                    "gender": getattr(v, "labels", {}).get("gender", "Unknown") if hasattr(v, "labels") and isinstance(getattr(v, "labels", None), dict) else "Unknown",
                    "provider": "elevenlabs",
                }
                for v in response.voices
            ]
            return voices
        except Exception as e:
            logger.error(f"Failed to fetch ElevenLabs voices: {e}")
            return []

    def _locale_to_display(self, locale: str, friendly_name: str) -> str:
        """Convert locale code to a human-readable language name."""
        lang_map = {
            "af": "Afrikaans", "am": "Amharic", "ar": "Arabic", "az": "Azerbaijani",
            "bg": "Bulgarian", "bn": "Bengali", "bs": "Bosnian", "ca": "Catalan",
            "cs": "Czech", "cy": "Welsh", "da": "Danish", "de": "German",
            "el": "Greek", "en": "English", "es": "Spanish", "et": "Estonian",
            "eu": "Basque", "fa": "Persian", "fi": "Finnish", "fil": "Filipino",
            "fr": "French", "ga": "Irish", "gl": "Galician", "gu": "Gujarati",
            "he": "Hebrew", "hi": "Hindi", "hr": "Croatian", "hu": "Hungarian",
            "hy": "Armenian", "id": "Indonesian", "is": "Icelandic", "it": "Italian",
            "ja": "Japanese", "jv": "Javanese", "ka": "Georgian", "kk": "Kazakh",
            "km": "Khmer", "kn": "Kannada", "ko": "Korean", "lo": "Lao",
            "lt": "Lithuanian", "lv": "Latvian", "mk": "Macedonian", "ml": "Malayalam",
            "mn": "Mongolian", "mr": "Marathi", "ms": "Malay", "mt": "Maltese",
            "my": "Myanmar", "nb": "Norwegian", "ne": "Nepali", "nl": "Dutch",
            "or": "Odia", "pa": "Punjabi", "pl": "Polish", "ps": "Pashto",
            "pt": "Portuguese", "ro": "Romanian", "ru": "Russian", "si": "Sinhala",
            "sk": "Slovak", "sl": "Slovenian", "so": "Somali", "sq": "Albanian",
            "sr": "Serbian", "su": "Sundanese", "sv": "Swedish", "sw": "Swahili",
            "ta": "Tamil", "te": "Telugu", "th": "Thai", "tr": "Turkish",
            "uk": "Ukrainian", "ur": "Urdu", "uz": "Uzbek", "vi": "Vietnamese",
            "wuu": "Wu Chinese", "yue": "Cantonese", "zh": "Chinese", "zu": "Zulu",
        }

        parts = locale.split("-")
        lang_code = parts[0] if parts else ""
        region = parts[1] if len(parts) > 1 else ""

        lang_name = lang_map.get(lang_code, lang_code.upper())
        if region:
            return f"{lang_name} ({region})"
        return lang_name

    # ========================
    # Speech Synthesis
    # ========================

    async def synthesize_speech(
        self,
        text: str,
        output_path: Path,
        voice_id: str = None,
    ) -> float:
        """
        Convert text to speech and save as MP3.
        
        Args:
            text: Text to convert to speech
            output_path: Path to save the MP3 file
            voice_id: Voice ID (Edge TTS ShortName or ElevenLabs voice_id)
        
        Returns:
            Duration of the generated audio in seconds
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if self.provider == "elevenlabs":
            return await self._synthesize_elevenlabs(text, output_path, voice_id)
        else:
            return await self._synthesize_edge(text, output_path, voice_id)

    async def _synthesize_edge(
        self, text: str, output_path: Path, voice_id: str = None
    ) -> float:
        """Synthesize using Edge TTS (free, high-quality neural voices)."""
        voice = voice_id or "en-US-JennyNeural"

        try:
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(str(output_path))

            duration = self._get_audio_duration(output_path)
            logger.info(f"Edge TTS [{voice}]: {len(text)} chars -> {duration:.1f}s -> {output_path.name}")
            return duration

        except Exception as e:
            logger.error(f"Edge TTS synthesis failed: {e}")
            raise RuntimeError(f"Edge TTS synthesis failed: {e}")

    async def _synthesize_elevenlabs(
        self, text: str, output_path: Path, voice_id: str = None
    ) -> float:
        """Synthesize using ElevenLabs API (premium voices)."""
        voice = voice_id or config.ELEVENLABS_VOICE_ID

        try:
            audio_generator = await asyncio.to_thread(
                self._elevenlabs_client.text_to_speech.convert,
                text=text,
                voice_id=voice,
                model_id=config.ELEVENLABS_MODEL,
                output_format="mp3_44100_128",
            )

            # Collect all chunks from the generator
            audio_bytes = b""
            for chunk in audio_generator:
                audio_bytes += chunk

            with open(output_path, "wb") as f:
                f.write(audio_bytes)

            duration = self._get_audio_duration(output_path)
            logger.info(f"ElevenLabs [{voice}]: {len(text)} chars -> {duration:.1f}s -> {output_path.name}")
            return duration

        except Exception as e:
            logger.error(f"ElevenLabs synthesis failed: {e}")
            # Fallback to Edge TTS
            logger.info("Falling back to Edge TTS for this segment")
            return await self._synthesize_edge(text, output_path, "en-US-JennyNeural")

    def _get_audio_duration(self, audio_path: Path) -> float:
        """Get the duration of an MP3 file in seconds."""
        try:
            audio = MP3(str(audio_path))
            return audio.info.length
        except Exception:
            # Fallback: estimate from file size (128kbps = 16KB/s)
            file_size = audio_path.stat().st_size
            return file_size / 16000

    # ========================
    # Batch Synthesis
    # ========================

    async def synthesize_all_scenes(
        self,
        scenes: list,
        output_dir: Path,
        voice_id: str = None,
        progress_callback=None,
    ) -> dict[int, dict]:
        """
        Generate speech for all scenes.
        
        Args:
            scenes: List of Scene objects
            output_dir: Base output directory
            voice_id: Voice to use
            progress_callback: Optional progress callback
        
        Returns:
            Dict mapping scene_number -> {"path": str, "duration": float}
        """
        if progress_callback:
            await progress_callback(f"Generating narration for {len(scenes)} scenes ({self.provider})...")

        audio_dir = output_dir / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)

        scene_audio = {}

        for scene in scenes:
            scene_num = scene.scene_number if hasattr(scene, "scene_number") else scene.get("scene_number", 0)
            narration = scene.narration_text if hasattr(scene, "narration_text") else scene.get("narration_text", "")

            audio_path = audio_dir / f"scene_{scene_num:02d}.mp3"

            try:
                duration = await self.synthesize_speech(narration, audio_path, voice_id)
                scene_audio[scene_num] = {
                    "path": str(audio_path),
                    "duration": duration,
                }

                if progress_callback:
                    await progress_callback(
                        f"Scene {scene_num} narration: {duration:.1f}s"
                    )
            except Exception as e:
                logger.error(f"TTS failed for scene {scene_num}: {e}")
                scene_audio[scene_num] = {"path": None, "duration": 0}

            # Small delay between requests
            await asyncio.sleep(0.2)

        total_duration = sum(a["duration"] for a in scene_audio.values())
        if progress_callback:
            await progress_callback(
                f"All narration generated: {total_duration:.1f}s total"
            )

        return scene_audio
