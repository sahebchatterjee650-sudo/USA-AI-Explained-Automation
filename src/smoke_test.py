from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont
from kokoro_onnx import Kokoro

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models" / "kokoro-v1.0.onnx"
VOICES = ROOT / "models" / "voices-v1.0.bin"
OUT = ROOT / "output"
FRAMES = OUT / "frames"
AUDIO = OUT / "narration.wav"
VIDEO = OUT / "smoke_test.mp4"

WIDTH, HEIGHT, FPS = 480, 854, 12
NARRATION = (
    "Artificial intelligence is changing how we live and work. "
    "This is a short animation and voice test from USA AI Explained."
)

def run(command: list[str]) -> None:
    subprocess.run(command, check=True)

def load_font(size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()

def make_voice() -> float:
    if not MODEL.exists() or not VOICES.exists():
        raise FileNotFoundError("Kokoro model or voice file is missing.")
    print("Generating American English narration with Kokoro...")
    tts = Kokoro(str(MODEL), str(VOICES))
    samples, sample_rate = tts.create(
        NARRATION, voice="am_michael", speed=0.95, lang="en-us"
    )
    sf.write(str(AUDIO), samples, sample_rate)
    duration = len(samples) / sample_rate
    if duration <= 0:
        raise RuntimeError("TTS returned empty audio.")
    print(f"Voice generated: {duration:.1f} seconds")
    return duration

def make_frame(index: int, total: int, title_font, body_font) -> Image.Image:
    progress = index / max(total - 1, 1)
    image = Image.new("RGB", (WIDTH, HEIGHT), (5, 17, 40))
    pixels = image.load()

    # Subtle animated blue-to-indigo background.
    for y in range(HEIGHT):
        for x in range(WIDTH):
            glow = max(0.0, 1.0 - math.sqrt(((x - WIDTH * (0.25 + 0.5 * progress)) / WIDTH) ** 2
                                            + ((y - HEIGHT * 0.42) / HEIGHT) ** 2))
            pixels[x, y] = (
                int(5 + 10 * glow),
                int(17 + 24 * glow),
                int(40 + 58 * glow),
            )

    draw = ImageDraw.Draw(image, "RGBA")
    # Moving orbital rings and glowing dots create visible motion.
    cx = int(WIDTH * (0.5 + 0.12 * math.sin(progress * math.tau)))
    cy = int(HEIGHT * (0.30 + 0.025 * math.cos(progress * math.tau)))
    for radius, alpha in [(92, 55), (68, 75), (42, 95)]:
        draw.ellipse((cx-radius, cy-radius, cx+radius, cy+radius),
                     outline=(75, 170, 255, alpha), width=2)
    dot_x = cx + int(92 * math.cos(progress * math.tau * 2))
    dot_y = cy + int(92 * math.sin(progress * math.tau * 2))
    draw.ellipse((dot_x-9, dot_y-9, dot_x+9, dot_y+9),
                 fill=(115, 210, 255, 235))

    heading = "USA AI EXPLAINED"
    box = draw.textbbox((0, 0), heading, font=title_font)
    draw.text(((WIDTH - (box[2] - box[0])) / 2, HEIGHT * 0.57),
              heading, font=title_font, fill=(255, 255, 255, 255))

    subtitle = "AI IS CHANGING THE FUTURE"
    box = draw.textbbox((0, 0), subtitle, font=body_font)
    draw.text(((WIDTH - (box[2] - box[0])) / 2, HEIGHT * 0.65),
              subtitle, font=body_font, fill=(160, 210, 255, 255))

    # Animated progress line.
    left, right, bar_y = 55, WIDTH - 55, int(HEIGHT * 0.78)
    draw.rounded_rectangle((left, bar_y, right, bar_y + 7), radius=4,
                           fill=(75, 100, 140, 130))
    draw.rounded_rectangle((left, bar_y, left + int((right-left)*progress), bar_y+7),
                           radius=4, fill=(70, 190, 255, 255))
    return image

def main() -> None:
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("FFmpeg is not installed or not on PATH.")
    OUT.mkdir(parents=True, exist_ok=True)
    if FRAMES.exists():
        shutil.rmtree(FRAMES)
    FRAMES.mkdir(parents=True)

    audio_duration = make_voice()
    # A small tail keeps the final frame visible after the spoken line.
    duration = max(8.0, audio_duration + 0.4)
    total_frames = math.ceil(duration * FPS)
    title_font = load_font(27)
    body_font = load_font(15)

    print(f"Rendering {total_frames} animated frames...")
    for frame_no in range(total_frames):
        frame = make_frame(frame_no, total_frames, title_font, body_font)
        frame.save(FRAMES / f"frame_{frame_no:04d}.jpg", quality=88)

    run([
        "ffmpeg", "-y",
        "-framerate", str(FPS),
        "-i", str(FRAMES / "frame_%04d.jpg"),
        "-i", str(AUDIO),
        "-vf", "scale=720:1280:flags=lanczos,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "25",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest", str(VIDEO),
    ])

    if not VIDEO.exists() or VIDEO.stat().st_size < 10000:
        raise RuntimeError("Video output is missing or unexpectedly small.")

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
         "-of", "csv=p=0", str(VIDEO)],
        check=True, capture_output=True, text=True
    )
    if "video,720,1280" not in probe.stdout.replace("\r", ""):
        raise RuntimeError(f"Unexpected video stream: {probe.stdout}")

    print(f"SUCCESS: created {VIDEO} ({VIDEO.stat().st_size:,} bytes)")
    print("The sample contains animated visuals and generated American English narration.")

if __name__ == "__main__":
    main()
