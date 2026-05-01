import os
import time
import logging
import requests
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)


class ShotstackService:
    """Render a simple animated MP4 from a single image via Shotstack."""

    def __init__(self, api_key, stage="sandbox"):
        if not api_key:
            raise ValueError("Shotstack API key is missing")
        self.api_key = api_key
        self.stage = stage
        self.edit_url = f"https://api.shotstack.io/edit/{stage}"
        self.ingest_url = f"https://api.shotstack.io/ingest/{stage}"
        self.headers = {
            "x-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def upload_asset(self, file_path):
        """Upload a local file via Shotstack Ingest API and return the public URL."""
        # Step 1: request a signed upload URL
        r = requests.post(
            f"{self.ingest_url}/upload",
            headers=self.headers,
            timeout=60,
        )
        r.raise_for_status()
        attrs = r.json()["data"]["attributes"]
        upload_url = attrs["url"]
        source_id = r.json()["data"]["id"]

        # Step 2: PUT the file to the signed URL
        with open(file_path, "rb") as f:
            put_r = requests.put(
                upload_url,
                data=f.read(),
                headers={"Content-Type": "application/octet-stream"},
                timeout=120,
            )
        put_r.raise_for_status()

        # Step 3: poll until the source is ready
        deadline = time.time() + 180
        while time.time() < deadline:
            s = requests.get(
                f"{self.ingest_url}/sources/{source_id}",
                headers=self.headers,
                timeout=30,
            )
            s.raise_for_status()
            data = s.json().get("data", {}).get("attributes", {})
            status = data.get("status")
            if status == "ready":
                source_url = data.get("source")
                if not source_url:
                    raise RuntimeError("Source ready but no URL returned")
                return source_url
            if status == "failed":
                raise RuntimeError(f"Shotstack ingest failed: {data}")
            time.sleep(4)
        raise TimeoutError("Shotstack ingest did not become ready in time")

    def _build_timeline(self, image_url, audio_url=None, length=10):
        clips = [
            {
                "asset": {"type": "image", "src": image_url},
                "start": 0,
                "length": length,
                "effect": "zoomIn",
                "transition": {"in": "fade", "out": "fade"},
            }
        ]
        tracks = [{"clips": clips}]
        if audio_url:
            tracks.append(
                {
                    "clips": [
                        {
                            "asset": {"type": "audio", "src": audio_url, "volume": 0.5},
                            "start": 0,
                            "length": length,
                        }
                    ]
                }
            )
        return {
            "timeline": {"background": "#000000", "tracks": tracks},
            "output": {
                "format": "mp4",
                "fps": 25,
                "size": {"width": 1080, "height": 1080},
            },
        }

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _start_render(self, timeline):
        r = requests.post(
            f"{self.edit_url}/render",
            headers=self.headers,
            json=timeline,
            timeout=60,
        )
        r.raise_for_status()
        return r.json()["response"]["id"]

    def _poll_render(self, render_id, timeout=420):
        deadline = time.time() + timeout
        while time.time() < deadline:
            r = requests.get(
                f"{self.edit_url}/render/{render_id}",
                headers=self.headers,
                timeout=30,
            )
            r.raise_for_status()
            resp = r.json()["response"]
            status = resp.get("status")
            if status == "done":
                return resp["url"]
            if status == "failed":
                raise RuntimeError(f"Shotstack render failed: {resp}")
            logger.info(f"Render status: {status}")
            time.sleep(8)
        raise TimeoutError("Shotstack render did not finish in time")

    def _download(self, url, output_path):
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        with requests.get(url, stream=True, timeout=180) as r:
            r.raise_for_status()
            with open(output_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)

    def create_video(self, image_path, output_path, audio_url=None, length=10):
        logger.info("Uploading image to Shotstack")
        image_url = self.upload_asset(image_path)
        timeline = self._build_timeline(image_url, audio_url=audio_url, length=length)
        logger.info("Submitting render to Shotstack")
        render_id = self._start_render(timeline)
        video_url = self._poll_render(render_id)
        logger.info("Downloading rendered video")
        self._download(video_url, output_path)
        return output_path
