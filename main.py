"""
Auto Video Generator — FastAPI Application
Main entry point: API server with WebSocket progress, static file serving, and REST endpoints.
"""

import asyncio
import logging
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from typing import Optional

import config
from pipeline import VideoPipeline

# === Logging Setup ===
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# === App Init ===
app = FastAPI(
    title="Auto Video Generator",
    description="Generate stunning videos from text prompts using AI",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# === Pipeline Instance ===
pipeline = VideoPipeline()


# === Request/Response Models ===
class GenerateRequest(BaseModel):
    topic: str = Field(..., min_length=3, max_length=500, description="Video topic or prompt")
    style: str = Field(default="educational", description="Video style")
    duration: int = Field(default=60, ge=30, le=300, description="Target duration in seconds")
    voice_id: Optional[str] = Field(default=None, description="Voice ID for TTS")
    music_filename: Optional[str] = Field(default=None, description="Background music filename")

    @field_validator("voice_id", "music_filename", mode="before")
    @classmethod
    def empty_str_to_none(cls, v):
        if v == "" or v == "null":
            return None
        return v


class GenerateResponse(BaseModel):
    job_id: str
    message: str
    status: str


# === API Routes ===

@app.get("/")
async def root():
    """Serve the frontend."""
    return FileResponse(config.FRONTEND_DIR / "index.html")


@app.post("/api/generate", response_model=GenerateResponse)
async def generate_video(request: GenerateRequest, background_tasks: BackgroundTasks):
    """Start a new video generation job."""
    job_id = pipeline.create_job(
        topic=request.topic,
        style=request.style,
        duration=request.duration,
    )

    # Run the pipeline in the background
    background_tasks.add_task(
        pipeline.run,
        job_id=job_id,
        voice_id=request.voice_id,
        music_filename=request.music_filename,
    )

    logger.info(f"Job created: {job_id} — Topic: '{request.topic}'")

    return GenerateResponse(
        job_id=job_id,
        message="Video generation started",
        status="pending",
    )


@app.get("/api/status/{job_id}")
async def get_job_status(job_id: str):
    """Get the current status of a video generation job."""
    job = pipeline.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return JSONResponse(job.to_dict())


@app.get("/api/jobs")
async def list_jobs():
    """List all video generation jobs."""
    return JSONResponse(pipeline.get_all_jobs())


@app.get("/api/videos")
async def list_videos():
    """List all completed videos."""
    return JSONResponse(pipeline.get_completed_videos())


@app.get("/api/voices")
async def list_voices():
    """Get available TTS voices."""
    voices = await pipeline.tts.get_voices()
    return JSONResponse(voices)


@app.get("/api/music")
async def list_music():
    """Get available background music files."""
    music = pipeline.video.get_available_music()
    return JSONResponse(music)


@app.get("/api/styles")
async def list_styles():
    """Get available video styles."""
    return JSONResponse(config.VIDEO_STYLES)


@app.get("/api/video/{job_id}/{filename}")
async def serve_video(job_id: str, filename: str):
    """Serve a generated video file."""
    video_path = config.OUTPUT_DIR / job_id / filename
    if not video_path.exists():
        raise HTTPException(status_code=404, detail="Video not found")
    return FileResponse(
        str(video_path),
        media_type="video/mp4",
        filename=filename,
    )


@app.get("/api/video/{job_id}/script")
async def get_script(job_id: str):
    """Get the generated script for a job."""
    script_path = config.OUTPUT_DIR / job_id / "script.json"
    if not script_path.exists():
        raise HTTPException(status_code=404, detail="Script not found")
    import json
    with open(script_path, "r", encoding="utf-8") as f:
        return JSONResponse(json.load(f))


@app.get("/api/video/{job_id}/subtitles")
async def get_subtitles(job_id: str):
    """Get subtitles data for a job."""
    srt_path = config.OUTPUT_DIR / job_id / "subtitles.srt"
    if not srt_path.exists():
        raise HTTPException(status_code=404, detail="Subtitles not found")
    data = pipeline.subtitles.get_subtitle_data(str(srt_path))
    return JSONResponse(data)


# === WebSocket for Real-Time Progress ===

@app.websocket("/ws/{job_id}")
async def websocket_progress(websocket: WebSocket, job_id: str):
    """WebSocket endpoint for real-time job progress updates."""
    await websocket.accept()

    pipeline.register_ws(job_id, websocket)
    logger.info(f"WebSocket connected for job {job_id[:8]}")

    try:
        # Send current status immediately
        job = pipeline.get_job(job_id)
        if job:
            await websocket.send_json(job.to_dict())

        # Keep connection alive until client disconnects
        while True:
            try:
                # Wait for ping/pong or close
                data = await asyncio.wait_for(websocket.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                # Send heartbeat
                try:
                    job = pipeline.get_job(job_id)
                    if job:
                        await websocket.send_json(job.to_dict())
                except Exception:
                    break
    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected for job {job_id[:8]}")
    finally:
        pipeline.unregister_ws(job_id, websocket)


# === Static Files (must be last) ===
app.mount("/static", StaticFiles(directory=str(config.FRONTEND_DIR)), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
