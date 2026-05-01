"""Local ffmpeg-based video renderer.

Takes a still image and an audio file and produces a 1080x1080 MP4 with a
slow ken-burns zoom-in plus fade-in/fade-out. No third-party APIs required.
"""

import logging
import os
import shutil
import subprocess

logger = logging.getLogger(__name__)


class VideoService:
    def __init__(self, ffmpeg_bin: str = "ffmpeg", fps: int = 25, size: int = 1080):
        bin_path = shutil.which(ffmpeg_bin) or ffmpeg_bin
        if not shutil.which(bin_path):
            raise RuntimeError(
                "ffmpeg not found on PATH. Install it (e.g. `apt install ffmpeg` "
                "or via Replit's package manager) and try again."
            )
        self.ffmpeg = bin_path
        self.fps = fps
        self.size = size

    def _build_command(self, image_path, audio_path, output_path, length):
        frames = max(1, int(length * self.fps))
        fade_out_start = max(0, length - 1)

        # Pre-scale to 4x then zoompan keeps quality high during the zoom.
        zoom_step = 0.0006
        vf = (
            f"scale={self.size * 4}:{self.size * 4},"
            f"zoompan=z='min(zoom+{zoom_step},1.4)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={self.size}x{self.size}:fps={self.fps},"
            f"fade=t=in:st=0:d=0.6,"
            f"fade=t=out:st={fade_out_start}:d=1.0,"
            f"format=yuv420p"
        )

        cmd = [self.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
               "-loop", "1", "-framerate", str(self.fps), "-i", image_path]

        if audio_path and os.path.exists(audio_path):
            af = f"afade=t=in:st=0:d=0.5,afade=t=out:st={fade_out_start}:d=1.0,volume=0.9"
            cmd += ["-i", audio_path,
                    "-filter_complex", f"[0:v]{vf}[v];[1:a]{af}[a]",
                    "-map", "[v]", "-map", "[a]",
                    "-c:a", "aac", "-b:a", "160k", "-ar", "44100"]
        else:
            cmd += ["-vf", vf, "-an"]

        cmd += [
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-t", str(length), "-shortest",
            output_path,
        ]
        return cmd

    def create_video(self, image_path, output_path, audio_path=None, length=18):
        if not os.path.exists(image_path):
            raise FileNotFoundError(image_path)

        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        cmd = self._build_command(image_path, audio_path, output_path, int(length))
        logger.info(
            f"Rendering {length}s video with ffmpeg "
            f"(audio={'yes' if audio_path else 'no'}) -> {output_path}"
        )
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            logger.error(f"ffmpeg failed: {e.stderr}")
            raise RuntimeError(f"ffmpeg render failed: {e.stderr.strip()[-500:]}") from e

        if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            raise RuntimeError(f"ffmpeg produced no output at {output_path}")
        logger.info(f"Video ready: {output_path} ({os.path.getsize(output_path)} bytes)")
        return output_path
