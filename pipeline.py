"""
Pipeline Orchestrator — Manages the entire video generation workflow.
Coordinates all services, handles progress tracking, and manages job state.
"""

import asyncio
import json
import logging
import uuid
import shutil
from datetime import datetime
from pathlib import Path
from enum import Enum

import config
from services.gemini_service import GeminiService
from services.pixabay_service import PixabayService
from services.elevenlabs_service import TTSService
from services.subtitle_service import SubtitleService
from services.video_service import VideoService

logger = logging.getLogger(__name__)


class JobStatus(str, Enum):
    PENDING = "pending"
    GENERATING_SCRIPT = "generating_script"
    DECOMPOSING_SCENES = "decomposing_scenes"
    FETCHING_IMAGES = "fetching_images"
    GENERATING_VOICE = "generating_voice"
    GENERATING_SUBTITLES = "generating_subtitles"
    ASSEMBLING_VIDEO = "assembling_video"
    COMPLETED = "completed"
    FAILED = "failed"


class JobInfo:
    """Tracks the state of a video generation job."""

    def __init__(self, job_id: str, topic: str, style: str, duration: int):
        self.job_id = job_id
        self.topic = topic
        self.style = style
        self.target_duration = duration
        self.status = JobStatus.PENDING
        self.progress = 0
        self.message = "Waiting to start..."
        self.error = None
        self.created_at = datetime.now().isoformat()
        self.completed_at = None
        self.output_path = None
        self.script = None
        self.scenes = None
        self.logs = []

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "topic": self.topic,
            "style": self.style,
            "target_duration": self.target_duration,
            "status": self.status.value,
            "progress": self.progress,
            "message": self.message,
            "error": self.error,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "output_path": self.output_path,
            "logs": self.logs[-20:],  # Keep last 20 log entries
        }


class VideoPipeline:
    """
    Master pipeline that orchestrates the entire video generation process.
    
    Pipeline stages:
    1. Script Generation (Gemini)
    2. Scene Decomposition (Gemini)
    3. Image Fetching (Pixabay) -- parallel with step 4
    4. Voice Synthesis (ElevenLabs/gTTS) -- parallel with step 3
    5. Subtitle Generation
    6. Video Assembly (MoviePy/FFmpeg)
    """

    def __init__(self):
        self.gemini = GeminiService()
        self.pixabay = PixabayService()
        self.tts = TTSService()
        self.subtitles = SubtitleService()
        self.video = VideoService()

        # Job tracking
        self.jobs: dict[str, JobInfo] = {}
        self._ws_connections: dict[str, list] = {}  # job_id -> list of websockets

    def register_ws(self, job_id: str, ws):
        """Register a WebSocket for real-time progress updates."""
        if job_id not in self._ws_connections:
            self._ws_connections[job_id] = []
        self._ws_connections[job_id].append(ws)

    def unregister_ws(self, job_id: str, ws):
        """Remove a WebSocket from tracking."""
        if job_id in self._ws_connections:
            self._ws_connections[job_id] = [
                w for w in self._ws_connections[job_id] if w != ws
            ]

    async def _broadcast(self, job_id: str, data: dict):
        """Broadcast progress update to all connected WebSockets."""
        if job_id in self._ws_connections:
            dead = []
            for ws in self._ws_connections[job_id]:
                try:
                    await ws.send_json(data)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self._ws_connections[job_id].remove(ws)

    async def _update_progress(self, job: JobInfo, status: JobStatus, progress: int, message: str):
        """Update job state and broadcast to WebSockets."""
        job.status = status
        job.progress = progress
        job.message = message
        job.logs.append(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
        logger.info(f"[{job.job_id[:8]}] {message}")

        await self._broadcast(job.job_id, job.to_dict())

    def create_job(self, topic: str, style: str = "educational", duration: int = 60) -> str:
        """Create a new video generation job and return the job ID."""
        job_id = str(uuid.uuid4())
        job = JobInfo(job_id, topic, style, duration)
        self.jobs[job_id] = job
        return job_id

    def get_job(self, job_id: str) -> JobInfo | None:
        """Get job info by ID."""
        return self.jobs.get(job_id)

    def get_all_jobs(self) -> list[dict]:
        """Get all jobs sorted by creation time."""
        return [
            job.to_dict()
            for job in sorted(
                self.jobs.values(),
                key=lambda j: j.created_at,
                reverse=True,
            )
        ]

    async def run(
        self,
        job_id: str,
        voice_id: str = None,
        music_filename: str = None,
    ):
        """
        Execute the full video generation pipeline for a job.
        
        Args:
            job_id: The job ID to execute
            voice_id: Optional voice ID for TTS
            music_filename: Optional specific music file to use
        """
        job = self.jobs.get(job_id)
        if not job:
            raise ValueError(f"Job {job_id} not found")

        # Create output directory for this job
        output_dir = config.OUTPUT_DIR / job_id
        output_dir.mkdir(parents=True, exist_ok=True)

        try:
            # === STAGE 1: Generate Script ===
            await self._update_progress(
                job, JobStatus.GENERATING_SCRIPT, 5, "🎬 Generating video script..."
            )

            async def script_progress(msg):
                await self._update_progress(job, JobStatus.GENERATING_SCRIPT, 10, msg)

            script = await self.gemini.generate_script(
                topic=job.topic,
                style=job.style,
                target_duration=job.target_duration,
                progress_callback=script_progress,
            )
            job.script = script

            # Save script to disk
            script_data = script.model_dump() if hasattr(script, "model_dump") else script.dict()
            with open(output_dir / "script.json", "w", encoding="utf-8") as f:
                json.dump(script_data, f, indent=2, ensure_ascii=False)

            await self._update_progress(
                job, JobStatus.GENERATING_SCRIPT, 15,
                f"✅ Script ready: '{script.title}'"
            )

            # === STAGE 2: Decompose into Scenes ===
            await self._update_progress(
                job, JobStatus.DECOMPOSING_SCENES, 20, "🎞️ Planning visual scenes..."
            )

            async def scene_progress(msg):
                await self._update_progress(job, JobStatus.DECOMPOSING_SCENES, 25, msg)

            scenes = await self.gemini.decompose_into_scenes(
                script=script,
                style=job.style,
                progress_callback=scene_progress,
            )
            job.scenes = scenes

            # Save scenes to disk
            scenes_data = [
                s.model_dump() if hasattr(s, "model_dump") else s.dict()
                for s in scenes
            ]
            with open(output_dir / "scenes.json", "w", encoding="utf-8") as f:
                json.dump(scenes_data, f, indent=2, ensure_ascii=False)

            await self._update_progress(
                job, JobStatus.DECOMPOSING_SCENES, 30,
                f"✅ {len(scenes)} scenes planned"
            )

            # === STAGE 3 & 4: Fetch Images & Generate Voice (PARALLEL) ===
            await self._update_progress(
                job, JobStatus.FETCHING_IMAGES, 35,
                "🖼️ Fetching images & 🎙️ Generating narration (parallel)..."
            )

            async def image_progress(msg):
                current = job.progress
                await self._update_progress(
                    job, JobStatus.FETCHING_IMAGES,
                    min(current + 2, 55), f"🖼️ {msg}"
                )

            async def audio_progress(msg):
                current = job.progress
                await self._update_progress(
                    job, JobStatus.GENERATING_VOICE,
                    min(current + 2, 65), f"🎙️ {msg}"
                )

            # Run image fetching and TTS in parallel
            image_task = asyncio.create_task(
                self.pixabay.fetch_all_scene_images(
                    scenes, output_dir, progress_callback=image_progress
                )
            )
            audio_task = asyncio.create_task(
                self.tts.synthesize_all_scenes(
                    scenes, output_dir, voice_id=voice_id,
                    progress_callback=audio_progress
                )
            )

            scene_images, scene_audio = await asyncio.gather(image_task, audio_task)

            await self._update_progress(
                job, JobStatus.GENERATING_VOICE, 70,
                "✅ Images & narration complete"
            )

            # === STAGE 5: Generate Subtitles ===
            await self._update_progress(
                job, JobStatus.GENERATING_SUBTITLES, 75,
                "📝 Generating synchronized subtitles..."
            )

            subtitle_path = output_dir / "subtitles.srt"
            self.subtitles.generate_subtitles(scenes, scene_audio, subtitle_path)

            await self._update_progress(
                job, JobStatus.GENERATING_SUBTITLES, 80,
                "✅ Subtitles generated"
            )

            # === STAGE 6: Assemble Video ===
            await self._update_progress(
                job, JobStatus.ASSEMBLING_VIDEO, 82,
                "🎬 Assembling final video (this may take a few minutes)..."
            )

            # Select background music
            music_path = None
            if music_filename:
                candidate = config.MUSIC_DIR / music_filename
                if candidate.exists():
                    music_path = str(candidate)
            if not music_path:
                music_path = self.video.select_random_music()

            async def assembly_progress(msg):
                current = job.progress
                await self._update_progress(
                    job, JobStatus.ASSEMBLING_VIDEO,
                    min(current + 3, 95), f"🎬 {msg}"
                )

            output_video = await self.video.assemble_video(
                scenes=scenes,
                scene_images=scene_images,
                scene_audio=scene_audio,
                subtitle_path=str(subtitle_path),
                output_dir=output_dir,
                music_path=music_path,
                progress_callback=assembly_progress,
            )

            # === DONE ===
            job.output_path = output_video
            job.completed_at = datetime.now().isoformat()

            await self._update_progress(
                job, JobStatus.COMPLETED, 100,
                f"🎉 Video complete! Ready to download."
            )

        except Exception as e:
            logger.error(f"Pipeline failed for job {job_id}: {e}", exc_info=True)
            job.error = str(e)
            await self._update_progress(
                job, JobStatus.FAILED, job.progress,
                f"❌ Error: {str(e)}"
            )

    def get_completed_videos(self) -> list[dict]:
        """Get all completed videos with metadata."""
        videos = []
        for job in self.jobs.values():
            if job.status == JobStatus.COMPLETED and job.output_path:
                videos.append({
                    "job_id": job.job_id,
                    "topic": job.topic,
                    "style": job.style,
                    "created_at": job.created_at,
                    "completed_at": job.completed_at,
                    "video_url": f"/api/video/{job.job_id}/final_video.mp4",
                })
        return sorted(videos, key=lambda v: v["created_at"], reverse=True)
