"""Bengali / complex-script text renderer using HarfBuzz (shaping) + FreeType (rasterizing)."""

from __future__ import annotations

import freetype
import uharfbuzz as hb
from PIL import Image


class ComplexTextRenderer:
    """Renders complex scripts (Bengali, Devanagari, Arabic, etc.) to RGBA PIL images."""

    def __init__(self, font_path):
        self.font_path = font_path
        with open(font_path, "rb") as f:
            self._font_bytes = f.read()
        self._hb_face = hb.Face(self._font_bytes)
        self._ft_face = freetype.Face(font_path)

    # ----- shaping -----
    def shape(self, text, size_px, language="bn", script="Beng", direction="ltr"):
        font = hb.Font(self._hb_face)
        upem = self._hb_face.upem
        # Shape in font units; we scale to pixels separately when rendering
        font.scale = (upem, upem)
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        buf.direction = direction
        buf.script = script
        buf.language = language
        hb.shape(font, buf, {"kern": True, "liga": True})
        return buf.glyph_infos, buf.glyph_positions, upem

    # ----- measurement -----
    def measure(self, text, size_px):
        infos, positions, upem = self.shape(text, size_px)
        scale = size_px / upem
        width = sum(p.x_advance for p in positions) * scale
        # Use the font's typographic metrics for height
        self._ft_face.set_pixel_sizes(0, size_px)
        ascender = self._ft_face.size.ascender / 64
        descender = -self._ft_face.size.descender / 64
        height = ascender + descender
        return int(round(width)), int(round(height)), ascender

    # ----- rendering -----
    def render(self, text, size_px, color=(255, 255, 255, 255), padding=4):
        if not text:
            return Image.new("RGBA", (1, 1), (0, 0, 0, 0))

        infos, positions, upem = self.shape(text, size_px)
        scale = size_px / upem
        self._ft_face.set_pixel_sizes(0, size_px)
        ascender = self._ft_face.size.ascender / 64
        descender = -self._ft_face.size.descender / 64

        # First pass: figure out canvas size
        pen_x = 0
        max_x = 0
        for pos in positions:
            max_x = max(max_x, pen_x + pos.x_advance * scale)
            pen_x += pos.x_advance * scale

        canvas_w = int(round(max_x)) + padding * 2
        canvas_h = int(round(ascender + descender)) + padding * 2
        canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))

        # Pre-build a color tile to multiply by glyph alpha
        r, g, b, a = color

        pen_x = padding
        baseline_y = padding + int(round(ascender))

        for info, pos in zip(infos, positions):
            gid = info.codepoint  # already a glyph id after shaping
            self._ft_face.load_glyph(gid, freetype.FT_LOAD_RENDER | freetype.FT_LOAD_NO_HINTING)
            bitmap = self._ft_face.glyph.bitmap
            left = self._ft_face.glyph.bitmap_left
            top = self._ft_face.glyph.bitmap_top

            if bitmap.width and bitmap.rows:
                # Bitmap is 8-bit grayscale alpha
                glyph_img = Image.frombytes(
                    "L", (bitmap.width, bitmap.rows), bytes(bitmap.buffer)
                )
                # Build colored RGBA from alpha
                colored = Image.new("RGBA", glyph_img.size, (r, g, b, 0))
                # Multiply solid color alpha by glyph mask alpha
                alpha = glyph_img.point(lambda v: int(v * (a / 255)))
                colored.putalpha(alpha)

                px = int(round(pen_x + pos.x_offset * scale + left))
                py = baseline_y - top + int(round(-pos.y_offset * scale))
                canvas.alpha_composite(colored, (px, py))

            pen_x += pos.x_advance * scale

        return canvas

    def render_paragraph(self, text, size_px, max_width, color=(255, 255, 255, 255), line_gap=10):
        """Word-wrap by Unicode word boundaries (simple whitespace) and render multi-line."""
        words = text.split()
        if not words:
            return Image.new("RGBA", (1, 1), (0, 0, 0, 0))

        # Build wrapped lines
        lines = []
        current = ""
        for word in words:
            trial = (current + " " + word).strip()
            w, _, _ = self.measure(trial, size_px)
            if w <= max_width or not current:
                current = trial
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)

        # Render each line, stack
        line_images = [self.render(line, size_px, color=color) for line in lines]
        total_w = max(img.width for img in line_images)
        total_h = sum(img.height for img in line_images) + line_gap * (len(line_images) - 1)
        out = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
        y = 0
        for img in line_images:
            out.alpha_composite(img, (0, y))
            y += img.height + line_gap
        return out
