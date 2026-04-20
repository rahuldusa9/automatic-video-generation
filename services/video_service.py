"""
Video Assembly Service — Optimized video production engine.
Combines images, narration, subtitles, background music, and transitions
into a final upload-ready video using MoviePy and FFmpeg.

OPTIMIZED: Uses fast resize (BILINEAR), ultrafast preset, and efficient Ken Burns.
"""

import asyncio
import logging
import random
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from moviepy import (
    ImageClip,
    AudioFileClip,
    CompositeVideoClip,
    CompositeAudioClip,
    concatenate_videoclips,
    concatenate_audioclips,
    vfx,
    afx,
)

import config

logger = logging.getLogger(__name__)


class VideoService:
    """
    Assembles the final video from images, audio, subtitles, and music.
    Optimized for speed with efficient Ken Burns, fast encoding, and minimal overhead.
    """

    def __init__(self):
        self.width = config.VIDEO_WIDTH
        self.height = config.VIDEO_HEIGHT
        self.fps = config.VIDEO_FPS
        self.transition_duration = config.TRANSITION_DURATION

    async def assemble_video(
        self,
        scenes: list,
        scene_images: dict,
        scene_audio: dict,
        subtitle_path: str,
        output_dir: Path,
        music_path: str = None,
        progress_callback=None,
    ) -> str:
        """Master assembly method — creates the final video."""
        if progress_callback:
            await progress_callback("Starting video assembly...")

        output_path = output_dir / "final_video.mp4"

        # Run the CPU-intensive assembly in a thread
        await asyncio.to_thread(
            self._assemble_sync,
            scenes,
            scene_images,
            scene_audio,
            subtitle_path,
            str(output_path),
            music_path,
        )

        if progress_callback:
            await progress_callback(f"Video saved: {output_path.name}")

        return str(output_path)

    def _assemble_sync(
        self,
        scenes,
        scene_images,
        scene_audio,
        subtitle_path,
        output_path,
        music_path,
    ):
        """Synchronous video assembly (runs in a thread)."""
        scene_clips = []
        audio_clips = []
        total_duration = 0

        logger.info(f"Assembling {len(scenes)} scenes...")

        for scene in scenes:
            scene_num = (
                scene.scene_number
                if hasattr(scene, "scene_number")
                else scene.get("scene_number", 0)
            )
            display_text = (
                scene.display_text
                if hasattr(scene, "display_text")
                else scene.get("display_text", "")
            )

            # Get audio duration for this scene
            audio_info = scene_audio.get(scene_num, {})
            audio_path = audio_info.get("path")
            scene_duration = audio_info.get("duration", 5.0)

            # Get images for this scene
            images = scene_images.get(scene_num, [])
            if not images:
                logger.warning(f"No images for scene {scene_num}, creating blank")
                images = [self._create_temp_blank(scene_num)]

            # Build the visual clip for this scene
            logger.info(f"Building scene {scene_num}: {scene_duration:.1f}s, {len(images)} images")
            visual_clip = self._build_scene_visual(
                images, scene_duration, display_text
            )

            scene_clips.append(visual_clip)

            # Build audio clip
            if audio_path and Path(audio_path).exists():
                audio_clip = AudioFileClip(audio_path)
                audio_clips.append(audio_clip)
            else:
                from moviepy.audio.AudioClip import AudioClip
                silent = AudioClip(lambda t: [0, 0], duration=scene_duration, fps=44100)
                audio_clips.append(silent)

            total_duration += scene_duration

        # === Concatenate all scene clips ===
        logger.info("Concatenating scene clips...")
        if len(scene_clips) > 1:
            final_visual = concatenate_videoclips(scene_clips, method="compose")
        else:
            final_visual = scene_clips[0]

        # === Concatenate all audio ===
        logger.info("Concatenating audio clips...")
        final_narration = concatenate_audioclips(audio_clips)

        # === Add background music ===
        if music_path and Path(music_path).exists():
            logger.info("Mixing background music...")
            final_audio = self._mix_audio_with_music(
                final_narration, music_path, total_duration
            )
        else:
            final_audio = final_narration

        # === Compose final video ===
        final_video = final_visual.with_audio(final_audio)

        # === Burn subtitles ===
        if subtitle_path and Path(subtitle_path).exists():
            logger.info("Burning subtitles...")
            final_video = self._burn_subtitles(final_video, subtitle_path)

        # === Export ===
        logger.info(f"Rendering final video: {total_duration:.1f}s @ {self.width}x{self.height}")
        logger.info("This may take 1-3 minutes depending on your CPU...")
        
        final_video.write_videofile(
            output_path,
            fps=self.fps,
            codec="libx264",
            audio_codec="aac",
            preset="ultrafast",  # FAST encoding — was 'medium' before
            threads=4,
            logger="bar",  # Show progress bar in console
        )

        # Cleanup
        final_video.close()
        for clip in scene_clips:
            try:
                clip.close()
            except Exception:
                pass
        for clip in audio_clips:
            try:
                clip.close()
            except Exception:
                pass

        logger.info(f"✅ Video exported: {output_path}")

    def _build_scene_visual(
        self,
        image_paths: list[str],
        duration: float,
        display_text: str,
    ):
        """
        Build the visual component for a single scene.
        Uses simple zoom (no per-frame PIL resize) for speed.
        """
        num_images = len(image_paths)
        time_per_image = duration / num_images
        image_clips = []

        for idx, img_path in enumerate(image_paths):
            try:
                # Pre-process the image with PIL (resize once, not per frame)
                processed_path = self._preprocess_image(img_path)
                
                clip = ImageClip(processed_path).with_duration(time_per_image)
                
                # Apply simple Ken Burns using moviepy resize (much faster)
                clip = self._apply_simple_ken_burns(clip, time_per_image, idx)

                # Add fade between images within a scene
                if idx > 0:
                    clip = clip.with_effects([vfx.FadeIn(0.3)])
                if idx < num_images - 1:
                    clip = clip.with_effects([vfx.FadeOut(0.3)])

                image_clips.append(clip)
            except Exception as e:
                logger.error(f"Failed to create clip from {img_path}: {e}")

        if not image_clips:
            blank = ImageClip(
                np.zeros((self.height, self.width, 3), dtype=np.uint8)
            ).with_duration(duration)
            return blank

        # Simple concatenation (no crossfade compose — much faster)
        if len(image_clips) > 1:
            scene_clip = concatenate_videoclips(image_clips)
        else:
            scene_clip = image_clips[0]

        # Add display text overlay if provided
        if display_text and display_text.strip():
            scene_clip = self._add_display_text(scene_clip, display_text, duration)

        return scene_clip

    def _preprocess_image(self, img_path: str) -> str:
        """
        Pre-process image: resize to slightly larger than video resolution
        so Ken Burns zoom has room to work. Done ONCE not per frame.
        """
        try:
            img = Image.open(img_path)
            # Resize to 110% of video resolution (gives room for zoom)
            target_w = int(self.width * 1.1)
            target_h = int(self.height * 1.1)
            
            # Calculate aspect-preserving resize
            img_ratio = img.width / img.height
            target_ratio = target_w / target_h

            if img_ratio > target_ratio:
                new_h = target_h
                new_w = int(target_h * img_ratio)
            else:
                new_w = target_w
                new_h = int(target_w / img_ratio)

            img = img.resize((new_w, new_h), Image.Resampling.BILINEAR)

            # Center crop to target
            left = (new_w - target_w) // 2
            top = (new_h - target_h) // 2
            img = img.crop((left, top, left + target_w, top + target_h))

            # Save back (overwrite)
            img.save(img_path, "JPEG", quality=90)
            return img_path
        except Exception as e:
            logger.warning(f"Image preprocess failed: {e}")
            return img_path

    def _apply_simple_ken_burns(self, clip, duration: float, variant: int = 0):
        """
        Apply a simple Ken Burns effect using moviepy's resized method.
        Much faster than per-frame PIL resize — uses moviepy's internal scaling.
        """
        zoom_start, zoom_end = config.KEN_BURNS_ZOOM_RANGE
        
        # Alternate between zoom in and zoom out
        if variant % 2 == 0:
            s_start, s_end = zoom_start, zoom_end
        else:
            s_start, s_end = zoom_end, zoom_start

        w, h = self.width, self.height

        def zoom_effect(get_frame, t):
            """Simple center-crop zoom — fast numpy operation."""
            progress = t / max(duration, 0.001)
            progress = min(max(progress, 0), 1)
            scale = s_start + (s_end - s_start) * progress

            frame = get_frame(t)
            fh, fw = frame.shape[:2]

            # Calculate crop box for the zoom level
            crop_w = int(fw / scale)
            crop_h = int(fh / scale)
            
            # Ensure we don't crop larger than the frame
            crop_w = min(crop_w, fw)
            crop_h = min(crop_h, fh)

            # Center crop
            x1 = (fw - crop_w) // 2
            y1 = (fh - crop_h) // 2

            cropped = frame[y1:y1+crop_h, x1:x1+crop_w]

            # Resize back to target resolution using fast PIL BILINEAR
            if cropped.shape[0] != h or cropped.shape[1] != w:
                img = Image.fromarray(cropped)
                img = img.resize((w, h), Image.Resampling.BILINEAR)
                return np.array(img)
            
            return cropped

        return clip.transform(zoom_effect)

    def _add_display_text(self, clip, text: str, duration: float):
        """Add a cinematic display text overlay to the scene."""
        try:
            txt_frame = self._render_display_text(text)
            txt_clip = (
                ImageClip(txt_frame)
                .with_duration(min(3.0, duration))
                .with_position(("center", 0.15), relative=True)
                .with_effects([vfx.FadeIn(0.5), vfx.FadeOut(0.5)])
            )
            return CompositeVideoClip([clip, txt_clip], size=(self.width, self.height))
        except Exception as e:
            logger.warning(f"Could not add display text: {e}")
            return clip

    def _render_display_text(self, text: str) -> np.ndarray:
        """Render display text as an RGBA image using PIL."""
        font_size = 56
        padding = 30

        try:
            font = ImageFont.truetype("arial.ttf", font_size)
        except (IOError, OSError):
            try:
                font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
            except (IOError, OSError):
                font = ImageFont.load_default()

        dummy_img = Image.new("RGBA", (1, 1))
        draw = ImageDraw.Draw(dummy_img)
        bbox = draw.textbbox((0, 0), text, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]

        img_width = text_width + padding * 2
        img_height = text_height + padding * 2

        img = Image.new("RGBA", (img_width, img_height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle(
            [0, 0, img_width, img_height], radius=15, fill=(0, 0, 0, 160)
        )
        draw.text((padding, padding), text, font=font, fill=(255, 255, 255, 240))

        return np.array(img)

    def _burn_subtitles(self, video_clip, srt_path: str):
        """Burn subtitles into the video using pre-rendered PIL text clips."""
        import pysrt

        try:
            subs = pysrt.open(srt_path, encoding="utf-8")
        except Exception as e:
            logger.error(f"Failed to load subtitles: {e}")
            return video_clip

        subtitle_clips = [video_clip]

        for sub in subs:
            start_sec = sub.start.ordinal / 1000.0
            end_sec = sub.end.ordinal / 1000.0
            duration = end_sec - start_sec

            if duration <= 0.1:
                continue

            try:
                txt_frame = self._render_subtitle(sub.text)
                txt_clip = (
                    ImageClip(txt_frame)
                    .with_duration(duration)
                    .with_start(start_sec)
                    .with_position(("center", 0.85), relative=True)
                )
                subtitle_clips.append(txt_clip)
            except Exception as e:
                logger.warning(f"Failed to render subtitle: {e}")

        if len(subtitle_clips) > 1:
            return CompositeVideoClip(subtitle_clips, size=(self.width, self.height))
        return video_clip

    def _render_subtitle(self, text: str) -> np.ndarray:
        """Render a subtitle line as an RGBA image."""
        font_size = config.SUBTITLE_FONT_SIZE
        padding_x = 24
        padding_y = 12

        try:
            font = ImageFont.truetype("arial.ttf", font_size)
        except (IOError, OSError):
            try:
                font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", font_size)
            except (IOError, OSError):
                font = ImageFont.load_default()

        dummy_img = Image.new("RGBA", (1, 1))
        draw = ImageDraw.Draw(dummy_img)
        bbox = draw.textbbox((0, 0), text, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]

        img_width = text_width + padding_x * 2
        img_height = text_height + padding_y * 2

        img = Image.new("RGBA", (img_width, img_height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        bg_r, bg_g, bg_b = config.SUBTITLE_BG_COLOR
        bg_alpha = int(config.SUBTITLE_BG_OPACITY * 255)
        draw.rounded_rectangle(
            [0, 0, img_width, img_height], radius=10,
            fill=(bg_r, bg_g, bg_b, bg_alpha),
        )

        # Shadow
        draw.text(
            (padding_x + 2, padding_y + 2), text, font=font, fill=(0, 0, 0, 180)
        )
        # Text
        draw.text(
            (padding_x, padding_y), text, font=font, fill=(255, 255, 255, 255)
        )

        return np.array(img)

    def _mix_audio_with_music(
        self, narration, music_path: str, total_duration: float
    ):
        """Mix narration with background music."""
        try:
            music = AudioFileClip(music_path)

            if music.duration < total_duration:
                loops_needed = math.ceil(total_duration / music.duration)
                music = concatenate_audioclips([music] * loops_needed)

            music = music.subclipped(0, total_duration)
            music = music.with_effects([
                afx.MultiplyVolume(config.MUSIC_VOLUME_REDUCTION),
                afx.AudioFadeIn(config.MUSIC_FADE_DURATION),
                afx.AudioFadeOut(config.MUSIC_FADE_DURATION),
            ])

            return CompositeAudioClip([narration, music])
        except Exception as e:
            logger.error(f"Failed to mix music: {e}")
            return narration

    def _create_temp_blank(self, scene_num: int) -> str:
        """Create a temporary blank dark image."""
        temp_path = config.TEMP_DIR / f"blank_scene_{scene_num}.jpg"
        img = Image.new("RGB", (self.width, self.height), (10, 10, 20))
        img.save(str(temp_path), "JPEG")
        return str(temp_path)

    def get_available_music(self) -> list[dict]:
        """List all available background music files."""
        music_files = []
        if config.MUSIC_DIR.exists():
            for f in config.MUSIC_DIR.iterdir():
                if f.suffix.lower() in [".mp3", ".wav", ".ogg", ".m4a"]:
                    music_files.append({
                        "name": f.stem.replace("_", " ").replace("-", " ").title(),
                        "filename": f.name,
                        "path": str(f),
                    })
        return music_files

    def select_random_music(self) -> str | None:
        """Select a random background music file."""
        music_files = self.get_available_music()
        if music_files:
            selected = random.choice(music_files)
            logger.info(f"Selected music: {selected['name']}")
            return selected["path"]
        return None
