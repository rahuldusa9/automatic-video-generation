"""
Pixabay Service — Intelligent image fetching with fallbacks and deduplication.
Downloads high-resolution, landscape-oriented images for video scenes.
"""

import asyncio
import logging
import hashlib
from pathlib import Path
from io import BytesIO

import aiohttp
from PIL import Image

import config

logger = logging.getLogger(__name__)


class PixabayService:
    """Fetches and processes images from Pixabay for video scenes."""

    def __init__(self):
        if not config.PIXABAY_API_KEY:
            raise ValueError("PIXABAY_API_KEY not set in environment variables")
        self.api_key = config.PIXABAY_API_KEY
        self.base_url = config.PIXABAY_BASE_URL
        self.used_image_ids = set()  # Track used images to avoid duplicates

    async def search_images(
        self,
        query: str,
        per_page: int = 10,
        image_type: str = "photo",
        session: aiohttp.ClientSession = None,
    ) -> list[dict]:
        """
        Search Pixabay for images matching the query.
        
        Args:
            query: Search keywords
            per_page: Number of results (max 200)
            image_type: 'photo', 'illustration', or 'vector'
            session: Optional aiohttp session for connection reuse
        
        Returns:
            List of image result dicts from Pixabay API
        """
        params = {
            "key": self.api_key,
            "q": query,
            "image_type": image_type,
            "orientation": config.PIXABAY_ORIENTATION,
            "per_page": per_page,
            "safesearch": "true",
            "min_width": config.PIXABAY_MIN_WIDTH,
            "order": "popular",
        }

        close_session = False
        if session is None:
            session = aiohttp.ClientSession()
            close_session = True

        try:
            async with session.get(self.base_url, params=params) as response:
                if response.status != 200:
                    logger.warning(f"Pixabay API returned {response.status} for query '{query}'")
                    return []
                data = await response.json()
                return data.get("hits", [])
        except Exception as e:
            logger.error(f"Pixabay search failed for '{query}': {e}")
            return []
        finally:
            if close_session:
                await session.close()

    async def download_image(
        self,
        url: str,
        save_path: Path,
        session: aiohttp.ClientSession = None,
    ) -> bool:
        """
        Download an image and resize/crop it to the target video resolution.
        
        Args:
            url: Image URL to download
            save_path: Local path to save the processed image
            session: Optional aiohttp session
        
        Returns:
            True if successful, False otherwise
        """
        close_session = False
        if session is None:
            session = aiohttp.ClientSession()
            close_session = True

        try:
            async with session.get(url) as response:
                if response.status != 200:
                    logger.warning(f"Failed to download image: {response.status}")
                    return False
                image_data = await response.read()

            # Process image: resize and crop to cover target resolution
            img = Image.open(BytesIO(image_data))
            img = self._resize_and_crop(img, config.VIDEO_WIDTH, config.VIDEO_HEIGHT)

            # Save as high-quality JPEG
            save_path.parent.mkdir(parents=True, exist_ok=True)
            img.save(str(save_path), "JPEG", quality=95)
            logger.info(f"Image saved: {save_path.name}")
            return True

        except Exception as e:
            logger.error(f"Image download/processing failed: {e}")
            return False
        finally:
            if close_session:
                await session.close()

    def _resize_and_crop(self, img: Image.Image, target_w: int, target_h: int) -> Image.Image:
        """
        Resize image to cover the target dimensions, then center-crop.
        Ensures no black bars — the image always fills the frame.
        """
        img = img.convert("RGB")
        orig_w, orig_h = img.size
        target_ratio = target_w / target_h
        orig_ratio = orig_w / orig_h

        if orig_ratio > target_ratio:
            # Image is wider — scale by height, crop width
            new_h = target_h
            new_w = int(orig_w * (target_h / orig_h))
        else:
            # Image is taller — scale by width, crop height
            new_w = target_w
            new_h = int(orig_h * (target_w / orig_w))

        img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

        # Center crop
        left = (new_w - target_w) // 2
        top = (new_h - target_h) // 2
        img = img.crop((left, top, left + target_w, top + target_h))

        return img

    async def fetch_images_for_scene(
        self,
        image_searches: list,
        scene_number: int,
        output_dir: Path,
        progress_callback=None,
    ) -> list[str]:
        """
        Fetch multiple images for a single scene using the provided search queries.
        Uses smart fallback if primary keywords fail.
        
        Args:
            image_searches: List of SceneImage objects with keywords and descriptions
            scene_number: Scene number for file naming
            output_dir: Directory to save images
            progress_callback: Optional progress callback
        
        Returns:
            List of file paths to downloaded images
        """
        downloaded_paths = []
        images_dir = output_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)

        async with aiohttp.ClientSession() as session:
            for idx, search in enumerate(image_searches):
                keywords = search.keywords if isinstance(search, dict) is False else search.get("keywords", "")
                if hasattr(search, "keywords"):
                    keywords = search.keywords

                image_path = images_dir / f"scene_{scene_number:02d}_img_{idx:02d}.jpg"

                # Try the full keyword search first
                success = await self._try_fetch_image(keywords, image_path, session)

                # Fallback: try individual keywords
                if not success:
                    individual_keywords = keywords.split(",")
                    for kw in individual_keywords:
                        kw = kw.strip()
                        if kw:
                            success = await self._try_fetch_image(kw, image_path, session)
                            if success:
                                break

                # Last resort fallback: try a generic related term
                if not success:
                    success = await self._try_fetch_image("nature landscape", image_path, session)

                if success:
                    downloaded_paths.append(str(image_path))
                else:
                    logger.warning(f"Could not find any image for scene {scene_number}, search {idx}")
                    # Create a solid color placeholder
                    placeholder = self._create_placeholder(
                        config.VIDEO_WIDTH, config.VIDEO_HEIGHT
                    )
                    placeholder.save(str(image_path), "JPEG", quality=95)
                    downloaded_paths.append(str(image_path))

        if progress_callback:
            await progress_callback(
                f"Scene {scene_number}: Downloaded {len(downloaded_paths)} images"
            )

        return downloaded_paths

    async def _try_fetch_image(
        self,
        query: str,
        save_path: Path,
        session: aiohttp.ClientSession,
    ) -> bool:
        """Try to fetch a single image for the given query, avoiding duplicates."""
        results = await self.search_images(query, per_page=20, session=session)

        for hit in results:
            img_id = hit.get("id")
            if img_id in self.used_image_ids:
                continue  # Skip already-used images

            # Prefer largeImageURL, fall back to webformatURL
            url = hit.get("largeImageURL") or hit.get("webformatURL")
            if not url:
                continue

            success = await self.download_image(url, save_path, session)
            if success:
                self.used_image_ids.add(img_id)
                return True

        return False

    def _create_placeholder(self, width: int, height: int) -> Image.Image:
        """Create a dark gradient placeholder image."""
        import numpy as np

        # Create a dark blue-to-black gradient
        arr = np.zeros((height, width, 3), dtype=np.uint8)
        for y in range(height):
            ratio = y / height
            arr[y, :, 0] = int(10 * (1 - ratio))   # R
            arr[y, :, 1] = int(15 * (1 - ratio))    # G
            arr[y, :, 2] = int(40 * (1 - ratio))    # B

        return Image.fromarray(arr)

    async def fetch_all_scene_images(
        self,
        scenes: list,
        output_dir: Path,
        progress_callback=None,
    ) -> dict[int, list[str]]:
        """
        Fetch images for ALL scenes in parallel.
        
        Args:
            scenes: List of Scene objects
            output_dir: Base output directory
            progress_callback: Optional progress callback
        
        Returns:
            Dict mapping scene_number -> list of image file paths
        """
        if progress_callback:
            await progress_callback(f"Fetching images for {len(scenes)} scenes...")

        scene_images = {}

        # Process scenes in batches to avoid rate limiting
        batch_size = 3
        for i in range(0, len(scenes), batch_size):
            batch = scenes[i : i + batch_size]
            tasks = []
            for scene in batch:
                scene_num = scene.scene_number if hasattr(scene, "scene_number") else scene.get("scene_number", i)
                searches = scene.image_searches if hasattr(scene, "image_searches") else scene.get("image_searches", [])
                tasks.append(
                    self.fetch_images_for_scene(
                        searches, scene_num, output_dir, progress_callback
                    )
                )

            results = await asyncio.gather(*tasks, return_exceptions=True)

            for scene, result in zip(batch, results):
                scene_num = scene.scene_number if hasattr(scene, "scene_number") else scene.get("scene_number", i)
                if isinstance(result, Exception):
                    logger.error(f"Failed to fetch images for scene {scene_num}: {result}")
                    scene_images[scene_num] = []
                else:
                    scene_images[scene_num] = result

            # Small delay between batches to respect rate limits
            if i + batch_size < len(scenes):
                await asyncio.sleep(1)

        total_images = sum(len(imgs) for imgs in scene_images.values())
        if progress_callback:
            await progress_callback(f"Downloaded {total_images} images across {len(scenes)} scenes")

        return scene_images
