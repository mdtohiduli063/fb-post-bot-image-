"""Facebook auto-posting bot: generates Bangla quizzes / dhansas and posts to a Page."""

import argparse
import glob
import json
import logging
import os
import random
import sys
import time
from datetime import datetime

import schedule

from services.facebook import FacebookService
from services.gemini import GeminiService
from services.image import ImageService
from services.video import VideoService

# Try to load .env if present (optional)
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


TEMP_DIR = "temp"
LOG_DIR = "logs"
HISTORY_FILE = os.path.join(TEMP_DIR, "history.json")
HISTORY_LIMIT = 200
MAX_DUPLICATE_RETRIES = 5


def setup_dirs():
    for d in (TEMP_DIR, LOG_DIR, "assets"):
        os.makedirs(d, exist_ok=True)


def setup_logging():
    handlers = [
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join(LOG_DIR, "bot.log")),
    ]
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
        handlers=handlers,
    )


def load_config():
    """Read config.json, then let environment variables override sensitive fields."""
    cfg = {}
    if os.path.exists("config.json"):
        with open("config.json") as f:
            cfg = json.load(f)

    cfg.setdefault("facebook", {})
    cfg.setdefault("gemini", {})
    cfg.setdefault("bot", {})
    cfg.setdefault("paths", {})

    cfg["facebook"]["page_id"] = os.environ.get("FB_PAGE_ID", cfg["facebook"].get("page_id"))
    cfg["facebook"]["access_token"] = os.environ.get(
        "FB_ACCESS_TOKEN", cfg["facebook"].get("access_token")
    )
    cfg["gemini"]["api_key"] = os.environ.get("GEMINI_API_KEY", cfg["gemini"].get("api_key"))

    cfg["bot"].setdefault("interval_hours", int(os.environ.get("INTERVAL_HOURS", "3")))
    cfg["bot"].setdefault("post_mode", os.environ.get("POST_MODE", "video"))  # "image" or "video"
    cfg["bot"].setdefault("post_on_start", True)
    cfg["bot"].setdefault("modes", ["quiz", "dhansa"])
    cfg["bot"].setdefault("video_min_seconds", int(os.environ.get("VIDEO_MIN_SECONDS", "15")))
    cfg["bot"].setdefault("video_max_seconds", int(os.environ.get("VIDEO_MAX_SECONDS", "20")))

    cfg["paths"].setdefault("logo", "./assets/logo.png")
    cfg["paths"].setdefault("font", "./assets/font.ttf")
    cfg["paths"].setdefault("audio_dir", "./assets")
    return cfg


AUDIO_EXTENSIONS = (".mp3", ".wav", ".m4a", ".aac", ".ogg")


def pick_random_audio(audio_dir):
    """Return a random audio file path from the assets directory, or None if none found."""
    if not os.path.isdir(audio_dir):
        return None
    candidates = []
    for ext in AUDIO_EXTENSIONS:
        candidates.extend(glob.glob(os.path.join(audio_dir, f"audio*{ext}")))
        candidates.extend(glob.glob(os.path.join(audio_dir, f"audio*{ext.upper()}")))
    candidates = sorted(set(candidates))
    if not candidates:
        return None
    chosen = random.choice(candidates)
    logging.info(f"Picked audio: {chosen}")
    return chosen


def load_history():
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return []


def save_history(history):
    history = history[-HISTORY_LIMIT:]
    tmp = HISTORY_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)
    os.replace(tmp, HISTORY_FILE)


def _content_key(content, mode):
    if mode == "quiz":
        return ("quiz", str(content.get("question", "")).strip())
    return ("dhansa", str(content.get("riddle", "")).strip())


def is_duplicate(content, mode, history):
    key = _content_key(content, mode)
    return any(_content_key(item.get("content", {}), item.get("mode")) == key for item in history)


def generate_unique_content(gemini, mode, history):
    """Generate content, retrying a bounded number of times to avoid recursion explosion."""
    last = None
    for attempt in range(MAX_DUPLICATE_RETRIES):
        content = gemini.generate_content(mode)
        last = content
        if not is_duplicate(content, mode, history):
            return content
        logging.info(f"Duplicate content on attempt {attempt + 1}, retrying...")
    logging.warning("Could not produce unique content after retries; using last generated.")
    return last


def build_caption(mode, content):
    if mode == "quiz":
        return (
            "🧠 আজকের কুইজ!\n"
            "উত্তর কমেন্টে লিখুন 👇\n\n"
            "#QuizZoneBD #BanglaQuiz #কুইজ #বাংলা"
        )
    return (
        "🤔 আজকের ধাঁধা!\n"
        "পারলে উত্তর কমেন্টে লিখুন 👇\n\n"
        "#ধাঁধা #BanglaRiddle #বাংলা"
    )


def cleanup(paths):
    for p in paths:
        if p and os.path.exists(p):
            try:
                os.remove(p)
            except OSError as e:
                logging.warning(f"Could not remove {p}: {e}")


def pick_next_mode(modes, history):
    """Strictly alternate modes by looking at the last successfully posted mode."""
    if not modes:
        raise ValueError("No modes configured")
    if len(modes) == 1:
        return modes[0]
    last_mode = None
    for item in reversed(history):
        m = item.get("mode")
        if m in modes:
            last_mode = m
            break
    if last_mode is None:
        return modes[0]
    idx = modes.index(last_mode)
    return modes[(idx + 1) % len(modes)]


def create_post(cfg, gemini, image_service, facebook, video_service=None):
    history = load_history()
    mode = pick_next_mode(cfg["bot"]["modes"], history)
    bg_path = img_output = video_output = None
    try:
        content = generate_unique_content(gemini, mode, history)
        logging.info(f"Generated {mode}: {json.dumps(content, ensure_ascii=False)[:160]}")

        img_prompt = gemini.generate_image_prompt(mode)
        bg_path = gemini.generate_background_image(img_prompt, output_dir=TEMP_DIR)
        logging.info(f"Background image at {bg_path}")

        base = image_service.create_base_image(bg_path)
        with_text = image_service.add_text_overlay(base, content, mode)
        with_logo = image_service.add_logo(with_text)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        img_output = os.path.join(TEMP_DIR, f"final_{ts}.png")
        image_service.save_image(with_logo, img_output)
        logging.info(f"Saved post image to {img_output}")

        caption = build_caption(mode, content)

        if cfg["bot"]["post_mode"] == "video":
            if video_service is None:
                raise RuntimeError("Video mode selected but VideoService is not configured")
            video_output = os.path.join(TEMP_DIR, f"video_{ts}.mp4")
            audio_path = pick_random_audio(cfg["paths"]["audio_dir"])
            if not audio_path:
                logging.warning(
                    f"No audio files found in {cfg['paths']['audio_dir']} (expected audio*.mp3/wav/m4a). "
                    "Video will be rendered without sound."
                )
            vmin = int(cfg["bot"]["video_min_seconds"])
            vmax = int(cfg["bot"]["video_max_seconds"])
            length = random.randint(min(vmin, vmax), max(vmin, vmax))
            video_service.create_video(
                img_output, video_output, audio_path=audio_path, length=length
            )
            facebook.upload_video(video_output, caption)
        else:
            facebook.upload_photo(img_output, caption)

        history.append(
            {
                "mode": mode,
                "content": content,
                "timestamp": datetime.now().isoformat(timespec="seconds"),
            }
        )
        save_history(history)
        logging.info("Post published successfully")
    except Exception as e:
        logging.exception(f"Failed to create post: {e}")
    finally:
        cleanup([bg_path, img_output, video_output])


def build_services(cfg):
    gemini = GeminiService(cfg["gemini"]["api_key"])
    image_service = ImageService(cfg["paths"]["logo"], cfg["paths"]["font"])
    facebook = FacebookService(cfg["facebook"]["page_id"], cfg["facebook"]["access_token"])
    video_service = None
    if cfg["bot"]["post_mode"] == "video":
        video_service = VideoService()
    return gemini, image_service, facebook, video_service


def run_loop(cfg):
    gemini, image_service, facebook, video_service = build_services(cfg)
    interval = max(1, int(cfg["bot"]["interval_hours"]))

    job = lambda: create_post(cfg, gemini, image_service, facebook, video_service)

    if cfg["bot"].get("post_on_start", True):
        logging.info("Posting immediately on start...")
        job()

    schedule.every(interval).hours.do(job)
    logging.info(f"Scheduled to post every {interval} hour(s). Bot running.")

    while True:
        schedule.run_pending()
        time.sleep(30)


def run_once(cfg):
    gemini, image_service, facebook, video_service = build_services(cfg)
    create_post(cfg, gemini, image_service, facebook, video_service)


def main():
    parser = argparse.ArgumentParser(description="Bangla Quiz/Dhansa Facebook bot")
    parser.add_argument("--once", action="store_true", help="Generate and post a single time, then exit")
    args = parser.parse_args()

    setup_dirs()
    setup_logging()
    cfg = load_config()

    missing = []
    if not cfg["gemini"]["api_key"]:
        missing.append("GEMINI_API_KEY")
    if not cfg["facebook"]["page_id"]:
        missing.append("FB_PAGE_ID")
    if not cfg["facebook"]["access_token"]:
        missing.append("FB_ACCESS_TOKEN")
    if missing:
        logging.error(f"Missing required configuration: {', '.join(missing)}")
        sys.exit(1)

    logging.info(f"Bot started in {cfg['bot']['post_mode']} mode")
    if args.once:
        run_once(cfg)
    else:
        run_loop(cfg)


if __name__ == "__main__":
    main()
