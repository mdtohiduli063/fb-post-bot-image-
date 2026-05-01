"""Smoke test: generate one quiz and one dhansa, render images, no Facebook upload."""

import logging
import os

from main import build_services, load_config, setup_dirs, setup_logging, generate_unique_content


def main():
    setup_dirs()
    setup_logging()
    cfg = load_config()
    cfg["bot"]["post_mode"] = "image"

    gemini, image_service, _facebook, _shotstack = build_services(cfg)

    for mode in ("quiz", "dhansa"):
        try:
            content = generate_unique_content(gemini, mode, [])
            print(f"\n[{mode}] content:", content)

            prompt = gemini.generate_image_prompt(mode)
            print(f"[{mode}] image prompt:", prompt)

            bg = gemini.generate_background_image(prompt)
            base = image_service.create_base_image(bg)
            with_text = image_service.add_text_overlay(base, content, mode)
            with_logo = image_service.add_logo(with_text)
            out = os.path.join("temp", f"test_{mode}.png")
            image_service.save_image(with_logo, out)
            print(f"[{mode}] image written to {out}")
        except Exception as e:
            logging.exception(f"[{mode}] failed: {e}")


if __name__ == "__main__":
    main()
