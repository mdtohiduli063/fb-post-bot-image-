import os
import logging
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from services.text_render import ComplexTextRenderer

logger = logging.getLogger(__name__)


class ImageService:
    """Builds the final 1080x1080 post image with shaped Bengali text overlays."""

    SIZE = (1080, 1080)
    FONT_URLS = (
        "https://github.com/notofonts/noto-fonts/raw/main/hinted/ttf/NotoSansBengali/NotoSansBengali-Bold.ttf",
        "https://github.com/google/fonts/raw/main/ofl/notosansbengali/NotoSansBengali%5Bwdth%2Cwght%5D.ttf",
        "https://github.com/google/fonts/raw/main/ofl/hindsiliguri/HindSiliguri-Bold.ttf",
    )

    def __init__(self, logo_path, font_path):
        self.logo_path = logo_path
        self.font_path = font_path
        self._ensure_assets()
        self._renderer = ComplexTextRenderer(self.font_path)

    # ----- asset bootstrap -----
    def _download_font(self):
        os.makedirs(os.path.dirname(self.font_path) or ".", exist_ok=True)
        for url in self.FONT_URLS:
            try:
                logger.info(f"Downloading font from {url}")
                r = requests.get(url, timeout=60)
                r.raise_for_status()
                if len(r.content) < 10_000:
                    raise RuntimeError("Font file too small")
                with open(self.font_path, "wb") as f:
                    f.write(r.content)
                return
            except Exception as e:
                logger.warning(f"Font download failed from {url}: {e}")
        raise RuntimeError("Could not download Bangla font from any source")

    def _create_placeholder_logo(self):
        os.makedirs(os.path.dirname(self.logo_path) or ".", exist_ok=True)
        size = 180
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse((0, 0, size, size), fill=(220, 30, 60, 235))
        try:
            font = ImageFont.truetype(self.font_path, 48)
        except Exception:
            font = ImageFont.load_default()
        text = "QZ"
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text(((size - tw) / 2, (size - th) / 2 - 6), text, fill="white", font=font)
        img.save(self.logo_path)

    def _ensure_assets(self):
        if not os.path.exists(self.font_path):
            self._download_font()
        if not os.path.exists(self.logo_path):
            self._create_placeholder_logo()

    # ----- composition -----
    def create_base_image(self, background_path):
        bg = Image.open(background_path).convert("RGB").resize(self.SIZE)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=3))
        overlay = Image.new("RGBA", self.SIZE, (0, 0, 0, 150))
        return Image.alpha_composite(bg.convert("RGBA"), overlay)

    def _paste_with_shadow(self, canvas, layer, xy, shadow_offset=(2, 2), shadow_alpha=180):
        # Build a black shadow from the layer's alpha channel
        shadow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        alpha = layer.split()[-1]
        # Scale shadow alpha
        shadow_alpha_layer = alpha.point(lambda v: int(v * (shadow_alpha / 255)))
        shadow.putalpha(shadow_alpha_layer)
        sx, sy = xy[0] + shadow_offset[0], xy[1] + shadow_offset[1]
        canvas.alpha_composite(shadow, (sx, sy))
        canvas.alpha_composite(layer, xy)

    def add_text_overlay(self, image, content, mode):
        max_width = self.SIZE[0] - 120
        x = 60

        if mode == "quiz":
            question_layer = self._renderer.render_paragraph(
                content["question"], size_px=58, max_width=max_width, line_gap=14
            )
            self._paste_with_shadow(image, question_layer, (x, 130))

            y = 130 + question_layer.height + 50
            key_map = {"A": "ক", "B": "খ", "C": "গ", "D": "ঘ"}
            for key, opt in content["options"].items():
                bengali_key = key_map.get(str(key).upper(), key)
                line = f"{bengali_key}) {opt}"
                opt_layer = self._renderer.render_paragraph(
                    line, size_px=46, max_width=max_width, line_gap=8
                )
                self._paste_with_shadow(image, opt_layer, (x, y))
                y += opt_layer.height + 18
        else:
            riddle_layer = self._renderer.render_paragraph(
                content["riddle"], size_px=64, max_width=max_width, line_gap=18
            )
            # Vertically centered
            top = (self.SIZE[1] - riddle_layer.height) // 2 - 60
            self._paste_with_shadow(image, riddle_layer, (x, max(140, top)))

        # Bottom CTA banner
        cta = "উত্তর জানা থাকলে কমেন্টে লিখুন"
        # Yellow banner
        banner = Image.new("RGBA", (self.SIZE[0], 110), (255, 200, 0, 235))
        image.alpha_composite(banner, (0, self.SIZE[1] - 130))
        cta_layer = self._renderer.render(cta, size_px=42, color=(15, 15, 15, 255))
        cx = (self.SIZE[0] - cta_layer.width) // 2
        cy = self.SIZE[1] - 130 + (110 - cta_layer.height) // 2
        image.alpha_composite(cta_layer, (cx, cy))
        return image

    def add_logo(self, image):
        try:
            logo = Image.open(self.logo_path).convert("RGBA").resize((140, 140))
            image.alpha_composite(logo, (self.SIZE[0] - 170, 30))
        except Exception as e:
            logger.warning(f"Could not place logo: {e}")
        return image

    def save_image(self, image, path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        image.convert("RGB").save(path, "PNG", optimize=True)
