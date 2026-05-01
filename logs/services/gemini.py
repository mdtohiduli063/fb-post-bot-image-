import google.generativeai as genai
import json
import os
import re
import logging
import requests
from urllib.parse import quote
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)


class GeminiService:
    """Wrapper around Gemini for text + a free image-generation fallback."""

    TEXT_MODEL = "gemini-2.5-flash"

    def __init__(self, api_key):
        if not api_key:
            raise ValueError("Gemini API key is missing")
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel(self.TEXT_MODEL)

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

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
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

        response = self.model.generate_content(prompt)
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
        return data

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def generate_image_prompt(self, mode):
        if mode == "quiz":
            instruction = (
                "Write one short English image prompt (max 25 words) for an educational, "
                "colorful trivia / brain-game background. No text in the image. "
                "Plenty of empty space in the center for overlay text."
            )
        else:
            instruction = (
                "Write one short English image prompt (max 25 words) for a fun, mysterious "
                "puzzle / riddle background. No text in the image. "
                "Plenty of empty space in the center for overlay text."
            )
        response = self.model.generate_content(instruction)
        prompt = (response.text or "").strip().strip('"')
        return prompt or ("colorful brain quiz background" if mode == "quiz" else "mysterious puzzle background")

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def generate_background_image(self, prompt, output_dir="temp"):
        """Generate a background image using Pollinations.ai (free, no API key needed)."""
        os.makedirs(output_dir, exist_ok=True)
        encoded = quote(prompt)
        url = (
            f"https://image.pollinations.ai/prompt/{encoded}"
            "?width=1080&height=1080&nologo=true&enhance=true"
        )
        logger.info("Fetching background image from Pollinations")
        response = requests.get(url, timeout=120)
        response.raise_for_status()
        if not response.content or len(response.content) < 1024:
            raise RuntimeError("Background image response was empty or too small")
        image_path = os.path.join(output_dir, "background.png")
        with open(image_path, "wb") as f:
            f.write(response.content)
        return image_path
