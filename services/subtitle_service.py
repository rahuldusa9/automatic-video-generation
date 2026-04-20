"""
Subtitle Service — Generates SRT subtitle files with word-level timing.
Supports chunked subtitle display for readability.
"""

import logging
import math
import re
from pathlib import Path

import pysrt

logger = logging.getLogger(__name__)


class SubtitleService:
    """Generates and manages SRT subtitle files for video narration."""

    MAX_WORDS_PER_LINE = 8  # Maximum words per subtitle line
    MAX_CHARS_PER_LINE = 45  # Maximum characters per subtitle line
    MIN_DISPLAY_TIME = 1.0  # Minimum seconds a subtitle is displayed
    PADDING_MS = 50  # Small gap between consecutive subtitles

    def generate_subtitles(
        self,
        scenes: list,
        scene_audio: dict,
        output_path: Path,
    ) -> str:
        """
        Generate an SRT subtitle file from scene narrations and audio durations.
        
        Each scene's narration is split into readable chunks, timed to match
        the actual audio duration of that scene.
        
        Args:
            scenes: List of Scene objects with narration_text
            scene_audio: Dict mapping scene_number -> {"path", "duration"}
            output_path: Path to save the .srt file
        
        Returns:
            Path to the generated SRT file
        """
        subs = pysrt.SubRipFile()
        subtitle_index = 1
        current_time_ms = 0  # Track absolute position in the video

        for scene in scenes:
            scene_num = (
                scene.scene_number
                if hasattr(scene, "scene_number")
                else scene.get("scene_number", 0)
            )
            narration = (
                scene.narration_text
                if hasattr(scene, "narration_text")
                else scene.get("narration_text", "")
            )

            audio_info = scene_audio.get(scene_num, {})
            scene_duration_ms = int(audio_info.get("duration", 5) * 1000)

            if not narration.strip():
                current_time_ms += scene_duration_ms
                continue

            # Split narration into display chunks
            chunks = self._split_into_chunks(narration)

            if not chunks:
                current_time_ms += scene_duration_ms
                continue

            # Calculate timing for each chunk based on word count proportions
            total_words = sum(len(c.split()) for c in chunks)
            if total_words == 0:
                current_time_ms += scene_duration_ms
                continue

            chunk_start_ms = current_time_ms

            for chunk in chunks:
                chunk_words = len(chunk.split())
                # Duration proportional to word count
                chunk_duration_ms = int(
                    (chunk_words / total_words) * scene_duration_ms
                )
                chunk_duration_ms = max(
                    chunk_duration_ms, int(self.MIN_DISPLAY_TIME * 1000)
                )

                chunk_end_ms = chunk_start_ms + chunk_duration_ms

                # Don't exceed scene boundary
                scene_end_ms = current_time_ms + scene_duration_ms
                chunk_end_ms = min(chunk_end_ms, scene_end_ms)

                sub = pysrt.SubRipItem(
                    index=subtitle_index,
                    start=pysrt.SubRipTime(milliseconds=chunk_start_ms),
                    end=pysrt.SubRipTime(milliseconds=chunk_end_ms - self.PADDING_MS),
                    text=chunk,
                )
                subs.append(sub)
                subtitle_index += 1
                chunk_start_ms = chunk_end_ms

            current_time_ms += scene_duration_ms

        # Save the SRT file
        output_path.parent.mkdir(parents=True, exist_ok=True)
        subs.save(str(output_path), encoding="utf-8")
        logger.info(f"Generated {len(subs)} subtitles -> {output_path.name}")

        return str(output_path)

    def _split_into_chunks(self, text: str) -> list[str]:
        """
        Split narration text into readable subtitle chunks.
        Tries to break at sentence boundaries first, then at word limits.
        """
        # First, split into sentences
        sentences = re.split(r'(?<=[.!?])\s+', text.strip())
        chunks = []

        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue

            words = sentence.split()

            if len(words) <= self.MAX_WORDS_PER_LINE:
                chunks.append(sentence)
            else:
                # Split long sentences into smaller chunks
                for i in range(0, len(words), self.MAX_WORDS_PER_LINE):
                    chunk_words = words[i: i + self.MAX_WORDS_PER_LINE]
                    chunks.append(" ".join(chunk_words))

        return chunks

    def get_subtitle_data(self, srt_path: str) -> list[dict]:
        """
        Parse an SRT file and return structured subtitle data.
        Useful for frontend display or custom rendering.
        
        Returns:
            List of dicts with start_ms, end_ms, text
        """
        try:
            subs = pysrt.open(srt_path, encoding="utf-8")
            return [
                {
                    "index": sub.index,
                    "start_ms": sub.start.ordinal,
                    "end_ms": sub.end.ordinal,
                    "start_time": str(sub.start),
                    "end_time": str(sub.end),
                    "text": sub.text,
                }
                for sub in subs
            ]
        except Exception as e:
            logger.error(f"Failed to parse SRT: {e}")
            return []
