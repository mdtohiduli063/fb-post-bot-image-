import os
import logging
import textwrap
import requests
from PIL import Image, ImageDraw, ImageFont, ImageFilter

logger = logging.getLogger(__name__)


class ImageService:
    """Builds the final 1080x1080 post image with text overlays."""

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
        draw.ellipse((0, 0, size, size), fill=(220, 30, 60, 230))
        try:
            font = ImageFont.truetype(self.font_path, 36) if os.path.exists(self.font_path) else ImageFont.load_default()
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

    def create_base_image(self, background_path):
        bg = Image.open(background_path).convert("RGB").resize(self.SIZE)
        # Slight blur to reduce visual noise behind the text
        bg = bg.filter(ImageFilter.GaussianBlur(radius=2))
        # Dark overlay for legibility
        overlay = Image.new("RGBA", self.SIZE, (0, 0, 0, 130))
        bg = Image.alpha_composite(bg.convert("RGBA"), overlay)
        return bg

    @staticmethod
    def _wrap(text, font, max_width, draw):
        """Word-wrap text so each line fits within max_width pixels."""
        words = text.split()
        lines, current = [], ""
        for word in words:
            trial = (current + " " + word).strip()
            bbox = draw.textbbox((0, 0), trial, font=font)
            if bbox[2] - bbox[0] <= max_width:
                current = trial
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines

    def _draw_text_block(self, draw, text, font, x, y, max_width, fill="white", line_gap=12):
        lines = self._wrap(text, font, max_width, draw)
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=font)
            line_h = bbox[3] - bbox[1]
            # Shadow for readability
            draw.text((x + 2, y + 2), line, font=font, fill=(0, 0, 0, 200))
            draw.text((x, y), line, font=font, fill=fill)
            y += line_h + line_gap
        return y

    def add_text_overlay(self, image, content, mode):
        draw = ImageDraw.Draw(image)
        max_width = self.SIZE[0] - 120
        x = 60

        if mode == "quiz":
            q_font = ImageFont.truetype(self.font_path, 56)
            opt_font = ImageFont.truetype(self.font_path, 44)

            y = 140
            y = self._draw_text_block(draw, content["question"], q_font, x, y, max_width, line_gap=14)
            y += 30
            for key, opt in content["options"].items():
                y = self._draw_text_block(
                    draw, f"{key}. {opt}", opt_font, x, y, max_width, line_gap=8
                )
                y += 14
        else:
            r_font = ImageFont.truetype(self.font_path, 60)
            self._draw_text_block(draw, content["riddle"], r_font, x, 220, max_width, line_gap=16)

        # Bottom CTA banner
        cta = "উত্তর জানা থাকলে কমেন্টে লিখুন 👇"
        cta_font = ImageFont.truetype(self.font_path, 40)
        bbox = draw.textbbox((0, 0), cta, font=cta_font)
        cw = bbox[2] - bbox[0]
        cx = (self.SIZE[0] - cw) // 2
        draw.rectangle(
            [(0, self.SIZE[1] - 130), (self.SIZE[0], self.SIZE[1] - 50)],
            fill=(255, 200, 0, 230),
        )
        draw.text((cx + 2, self.SIZE[1] - 112), cta, font=cta_font, fill=(0, 0, 0, 200))
        draw.text((cx, self.SIZE[1] - 114), cta, font=cta_font, fill=(20, 20, 20))

        return image

    def add_logo(self, image):
        try:
            logo = Image.open(self.logo_path).convert("RGBA").resize((140, 140))
            image.paste(logo, (self.SIZE[0] - 170, 30), logo)
        except Exception as e:
            logger.warning(f"Could not place logo: {e}")
        return image

    def save_image(self, image, path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        image.convert("RGB").save(path, "PNG", optimize=True)
