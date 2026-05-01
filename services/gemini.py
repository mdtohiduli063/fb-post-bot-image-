import google.generativeai as genai
from google.api_core import exceptions as gax_exceptions
import json
import os
import random
import re
import logging
import requests
from urllib.parse import quote
from tenacity import (
    retry,
    retry_if_not_exception_type,
    stop_after_attempt,
    wait_exponential,
)

logger = logging.getLogger(__name__)


class GeminiService:
    """Wrapper around Gemini for text + a free image-generation fallback."""

    # Models are tried in order. Free-tier daily quotas (April 2026):
    #   gemini-2.5-flash-lite  -> 1000 RPD   (primary)
    #   gemini-2.0-flash-lite  -> 1500 RPD   (fallback)
    #   gemini-2.0-flash       ->  200 RPD   (last resort)
    TEXT_MODELS = (
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash-lite",
        "gemini-2.0-flash",
    )

    def __init__(self, api_key):
        if not api_key:
            raise ValueError("Gemini API key is missing")
        genai.configure(api_key=api_key)
        self._models = [genai.GenerativeModel(name) for name in self.TEXT_MODELS]

    @staticmethod
    def _extract_json(text):
        """Extract a JSON object from a Gemini response that may include ```json fences or extra prose."""
        if not text:
            raise ValueError("Empty response from Gemini")

        fence = re.search(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", text, re.DOTALL)
        if fence:
            candidate = fence.group(1)
        else:
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if not match:
                raise ValueError(f"No JSON object found in response: {text[:200]}")
            candidate = match.group(0)
        return json.loads(candidate)

    # Don't retry on quota exhaustion — that just burns more daily quota.
    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=1, min=2, max=8),
        retry=retry_if_not_exception_type(gax_exceptions.ResourceExhausted),
    )
    def _call_model(self, model, prompt):
        return model.generate_content(prompt)

    def generate_content(self, mode):
        if mode == "quiz":
            prompt = (
                "তুমি একজন বাংলা কুইজ প্রস্তুতকারক। একটি মজাদার এবং শিক্ষামূলক "
                "বাংলা MCQ কুইজ তৈরি করো। উত্তর শুধু JSON ফরম্যাটে দাও, অন্য কোনো লেখা নয়।\n\n"
                "ফরম্যাট:\n"
                '{\n'
                '  "question": "বাংলা প্রশ্ন",\n'
                '  "options": {"A": "...", "B": "...", "C": "...", "D": "..."},\n'
                '  "answer": "A"\n'
                '}\n'
                "প্রশ্নটি ২০০ অক্ষরের কম রাখবে এবং প্রতিটি অপশন ৫০ অক্ষরের কম।"
            )
        elif mode == "dhansa":
            prompt = (
                "তুমি একজন বাংলা ধাঁধা প্রস্তুতকারক। একটি ছোট, মজাদার এবং চিন্তা উদ্রেককারী "
                "বাংলা ধাঁধা তৈরি করো। উত্তর শুধু JSON ফরম্যাটে দাও।\n\n"
                "ফরম্যাট:\n"
                '{\n'
                '  "riddle": "বাংলা ধাঁধা",\n'
                '  "answer": "উত্তর"\n'
                '}\n'
                "ধাঁধাটি ২৫০ অক্ষরের কম রাখবে।"
            )
        else:
            raise ValueError(f"Invalid mode: {mode}")

        last_error = None
        for model, name in zip(self._models, self.TEXT_MODELS):
            try:
                response = self._call_model(model, prompt)
                text = (response.text or "").strip()
                data = self._extract_json(text)
                if mode == "quiz":
                    for key in ("question", "options", "answer"):
                        if key not in data:
                            raise ValueError(f"Quiz response missing '{key}': {data}")
                else:
                    for key in ("riddle", "answer"):
                        if key not in data:
                            raise ValueError(f"Dhansa response missing '{key}': {data}")
                logger.info(f"Gemini text generated via {name}")
                return data
            except gax_exceptions.ResourceExhausted as e:
                logger.warning(f"{name} daily quota exhausted; trying next fallback model")
                last_error = e
                continue

        raise RuntimeError(
            "All Gemini fallback models hit their daily free-tier quota. "
            "Wait for reset (UTC midnight) or upgrade the API key."
        ) from last_error

    # Static prompt pools — no Gemini call needed (saves 50% of daily quota).
    _QUIZ_PROMPTS = (
        "Vibrant abstract background of glowing colorful geometric shapes floating in soft bokeh, plenty of empty space in the centre, no text",
        "Colorful brain trivia background with floating question marks and light rays, soft focus, empty center for text, no text in image",
        "Cinematic blue and purple gradient with subtle stars and circuit patterns, plenty of empty space, no text",
        "Cheerful pastel knowledge background with books, lightbulbs and sparkles softly blurred around the edges, empty center, no text",
        "Modern educational background, deep teal and orange gradient with glowing particles, blurred, plenty of empty space in the middle, no text",
    )
    _DHANSA_PROMPTS = (
        "Mysterious dark purple background with floating glowing question marks and gentle fog, soft focus, empty center, no text",
        "Magical riddle background with stars, moon and silhouette of an old book, dim warm tones, empty space in the middle, no text",
        "Whimsical puzzle background, jigsaw pieces gently floating in dim blue mist, soft bokeh, plenty of empty space, no text",
        "Mystical gradient of indigo and gold with subtle smoke and tiny sparkles, blurred, large empty centre, no text",
        "Cozy night-time mystery scene with glowing lanterns at the edges, dark blurred background, empty center, no text",
    )

    def generate_image_prompt(self, mode):
        """Pick a varied static image prompt — avoids burning Gemini quota on decoration."""
        pool = self._QUIZ_PROMPTS if mode == "quiz" else self._DHANSA_PROMPTS
        return random.choice(pool)

    def generate_background_image(self, prompt, output_dir="temp"):
        """Get a background image. Tries Pollinations.ai → Picsum → local gradient."""
        os.makedirs(output_dir, exist_ok=True)
        image_path = os.path.join(output_dir, "background.png")

        # 1. Pollinations AI (prompt-based, free)
        try:
            content = self._fetch_pollinations(prompt)
            with open(image_path, "wb") as f:
                f.write(content)
            return image_path
        except Exception as e:
            logger.warning(f"Pollinations background failed: {e}; trying Picsum")

        # 2. Picsum (random photo)
        try:
            import random
            seed = random.randint(1, 1000)
            r = requests.get(f"https://picsum.photos/seed/{seed}/1080/1080", timeout=60)
            r.raise_for_status()
            if len(r.content) > 1024:
                with open(image_path, "wb") as f:
                    f.write(r.content)
                return image_path
        except Exception as e:
            logger.warning(f"Picsum background failed: {e}; falling back to gradient")

        # 3. Local procedural gradient (always works)
        self._render_gradient(image_path)
        return image_path

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=2, max=8))
    def _fetch_pollinations(self, prompt):
        encoded = quote(prompt)
        url = (
            f"https://image.pollinations.ai/prompt/{encoded}"
            "?width=1080&height=1080&nologo=true&enhance=true"
        )
        logger.info("Fetching background image from Pollinations")
        r = requests.get(url, timeout=120)
        r.raise_for_status()
        if not r.content or len(r.content) < 1024:
            raise RuntimeError("Empty Pollinations response")
        return r.content

    @staticmethod
    def _render_gradient(path):
        """Render a colorful diagonal gradient as a fallback background (fast)."""
        from PIL import Image
        import random
        size = 1080
        palettes = [
            ((40, 20, 90), (200, 60, 120)),
            ((10, 60, 100), (40, 180, 160)),
            ((90, 20, 40), (240, 140, 60)),
            ((20, 80, 50), (130, 200, 100)),
            ((50, 30, 120), (240, 180, 60)),
        ]
        c1, c2 = random.choice(palettes)
        # Build a small gradient bar then resize for speed
        bar = Image.new("RGB", (256, 1))
        for x in range(256):
            t = x / 255
            bar.putpixel(
                (x, 0),
                (
                    int(c1[0] + (c2[0] - c1[0]) * t),
                    int(c1[1] + (c2[1] - c1[1]) * t),
                    int(c1[2] + (c2[2] - c1[2]) * t),
                ),
            )
        # Stretch into a wide gradient, rotate, then crop center
        big = bar.resize((size * 2, size * 2))
        rotated = big.rotate(35, expand=False, resample=Image.BILINEAR)
        left = (rotated.width - size) // 2
        top = (rotated.height - size) // 2
        rotated.crop((left, top, left + size, top + size)).save(path, "PNG")
