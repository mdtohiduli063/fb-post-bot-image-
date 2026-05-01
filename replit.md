# Bangla Quiz / ধাঁধা — Facebook Auto-Posting Bot

## Overview
Python bot that generates Bangla quiz questions and ধাঁধা with Gemini, renders polished 1080×1080 images with proper Bengali script shaping, and posts them to a Facebook Page on a schedule (default every 3 hours).

## Architecture

- `main.py` — Entry point: config loading, scheduling, post lifecycle, cleanup. Supports `--once` for a single test post.
- `services/gemini.py` — Gemini 2.5 Flash for text generation; Pollinations.ai → Picsum → local gradient fallback chain for backgrounds.
- `services/image.py` — Composes the final 1080×1080 PNG: blurred + dimmed background, shaped Bengali text overlay (with shadow), logo, CTA banner.
- `services/text_render.py` — Custom complex-script renderer using HarfBuzz (uharfbuzz) for shaping + FreeType (freetype-py) for rasterization. Required because the pip Pillow wheel doesn't ship raqm so it can't shape Bengali conjuncts.
- `services/facebook.py` — Photo + video upload to Facebook Graph API v21.0.
- `services/video.py` — Local ffmpeg-based video renderer. Takes the final image + a random audio clip and produces a 1080×1080 MP4 with a slow ken-burns zoom and fade in/out. No third-party API.
- `config.json` — Credentials and runtime settings; environment variables override these fields.
- `assets/` — Auto-managed Noto Sans Bengali Bold font + the user's logo.
- `temp/` — Generated images, videos, and `history.json` (last 200 posts to dedupe).
- `logs/bot.log` — Rotated runtime log.

## Posting modes

- `video` (default) — renders the generated PNG into a 15–20 second animated MP4 locally via `ffmpeg` (libx264 + AAC) with a randomly picked background track from `assets/audio*.mp3`, then posts as a Facebook video. The local video file is deleted from `temp/` immediately after upload (handled in the `finally` cleanup block). Requires `ffmpeg` on PATH (already in `replit.nix` system deps; `run.sh` installs it on other hosts).
- `image` — uploads the rendered PNG directly as a Facebook photo. Fast, no extra deps.

Switch via `POST_MODE` env var or `bot.post_mode` in `config.json`.

Video length is randomized per post in the `[video_min_seconds, video_max_seconds]` range (defaults 15–20). Override with `VIDEO_MIN_SECONDS` / `VIDEO_MAX_SECONDS` env vars or the matching `bot.*` keys in `config.json`.

Audio files are auto-discovered from `paths.audio_dir` (default `./assets`). Any file matching `audio*.mp3 / .wav / .m4a / .aac / .ogg` is eligible; one is chosen at random per post. If no audio file is present, the video renders silent and a warning is logged.

## Configuration

Required:
- `GEMINI_API_KEY` (or `gemini.api_key`) — store as a Replit Secret, not in `config.json`.
- `FB_PAGE_ID` (or `facebook.page_id`)
- `FB_ACCESS_TOKEN` (or `facebook.access_token`)

Optional:
- `INTERVAL_HOURS` (default 3)
- `POST_MODE` — `video` (default) or `image`
- `VIDEO_MIN_SECONDS` / `VIDEO_MAX_SECONDS` (defaults 15 / 20)

## Run

One-click (installs ffmpeg + python deps, then starts the bot):

```bash
./run.sh            # continuous loop (immediate post + every N hours)
./run.sh --once     # single test post, then exit
```

The Replit workflow `Bot` runs `bash run.sh` in console mode.

## Recent changes (Apr 2026)

- Replaced deprecated `gemini-pro` model with `gemini-2.5-flash`.
- Replaced shut-down `source.unsplash.com` with Pollinations.ai → Picsum → local gradient fallback chain.
- Switched Bengali rendering to HarfBuzz + FreeType (proper conjunct shaping).
- Mapped MCQ option letters A/B/C/D to Bengali ক/খ/গ/ঘ for native rendering.
- Replaced Shotstack with local ffmpeg renderer (`services/video.py`); video is now the default post mode and is generated 100% locally with random audio from `assets/`.
- Added Facebook photo upload path as a lightweight fallback (`POST_MODE=image`).
- Added `run.sh` one-click installer/launcher (ffmpeg + python deps + bot).
- Added robust JSON extraction (handles ```json fenced responses).
- Added bounded duplicate-retry (max 5) to prevent infinite recursion.
- Cleanup wrapped in `finally` so temp files are removed on failure.
- Read all secrets from env vars with `config.json` fallback.
- Added `--once` CLI flag, immediate-post-on-start, and dual logging (file + stdout).
- Added Noto Sans Bengali auto-download with multi-source fallback.
- Added gradient overlay + text shadow for legibility on busy backgrounds.

## User preferences

- User prefers Bangla content, native Bengali UI elements (ক/খ/গ/ঘ).
- Page: QuizZoneBD (page id `1145659348619830`).
