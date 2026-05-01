import os
import logging
import requests
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)


class FacebookService:
    """Posts photos or videos to a Facebook Page."""

    GRAPH_VERSION = "v21.0"

    def __init__(self, page_id, access_token):
        if not page_id or not access_token:
            raise ValueError("Facebook page_id and access_token are required")
        self.page_id = page_id
        self.access_token = access_token
        base = f"https://graph-video.facebook.com/{self.GRAPH_VERSION}/{page_id}"
        self.video_url = f"{base}/videos"
        self.photo_url = (
            f"https://graph.facebook.com/{self.GRAPH_VERSION}/{page_id}/photos"
        )

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def upload_video(self, video_path, caption):
        if not os.path.exists(video_path):
            raise FileNotFoundError(video_path)
        logger.info("Uploading video to Facebook")
        with open(video_path, "rb") as f:
            files = {"source": f}
            data = {
                "access_token": self.access_token,
                "description": caption,
            }
            r = requests.post(self.video_url, files=files, data=data, timeout=300)
        if r.status_code >= 400:
            logger.error(f"Facebook video upload failed: {r.status_code} {r.text}")
        r.raise_for_status()
        return r.json()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def upload_photo(self, image_path, caption):
        if not os.path.exists(image_path):
            raise FileNotFoundError(image_path)
        logger.info("Uploading photo to Facebook")
        with open(image_path, "rb") as f:
            files = {"source": f}
            data = {
                "access_token": self.access_token,
                "caption": caption,
            }
            r = requests.post(self.photo_url, files=files, data=data, timeout=120)
        if r.status_code >= 400:
            logger.error(f"Facebook photo upload failed: {r.status_code} {r.text}")
        r.raise_for_status()
        return r.json()
