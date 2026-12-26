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
FRAMES = OUT / "first_short_frames"
AUDIO = OUT / "first_short.wav"
VIDEO = OUT / "first_short.mp4"

W, H, FPS = 540, 960, 10
VOICE = "am_michael"

# Original educational script. Each paragraph becomes a timed scene and caption.
SCENES = [
    ("AI DOESN'T THINK LIKE YOU", "Ever wondered how artificial intelligence learns? It starts with examples, not magic."),
    ("FINDING PATTERNS", "A model studies lots of information and looks for patterns that appear again and again."),
    ("LEARNING FROM ERRORS", "During training, it makes predictions, measures mistakes, and adjusts its internal settings."),
    ("A BETTER PREDICTION", "After many rounds, those adjustments can help it recognise patterns in information it has never seen before."),
    ("NOT HUMAN UNDERSTANDING", "But pattern recognition is not the same as human understanding. AI can still make confident mistakes."),
    ("THE BIG IDEA", "So the next time an AI gives an answer, remember: useful technology, powerful patterns, and always worth checking."),
]

def run(command: list[str]) -> None:
    subprocess.run(command, check=True)

def font(size: int, bold: bool = True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    ]
    for item in candidates:
        if Path(item).exists():
            return ImageFont.truetype(item, size=size)
    return ImageFont.load_default()

def wrap_words(draw, text, used_font, max_width):
    words = text.split()
    lines, current = [], ""
    for word in words:
        trial = f"{current} {word}".strip()
        if draw.textbbox((0, 0), trial, font=used_font)[2] <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines

def make_gradient():
    image = Image.new("RGB", (W, H))
    pixels = image.load()
    for y in range(H):
        t = y / max(1, H - 1)
        for x in range(W):
            glow = max(0.0, 1.0 - math.sqrt(((x - W * 0.58) / W) ** 2 + ((y - H * 0.34) / H) ** 2))
            pixels[x, y] = (
                int(4 + 8 * glow),
                int(12 + 22 * glow + 7 * t),
                int(30 + 48 * glow + 18 * t),
            )
    return image

def make_voice():
    if not MODEL.exists() or not VOICES.exists():
        raise FileNotFoundError("Kokoro model or voice file is missing.")
    tts = Kokoro(str(MODEL), str(VOICES))
    audio_parts, timings = [], []
    cursor = 0.0
    sample_rate = None
    print("Generating the American English narration scene by scene...")
    for heading, line in SCENES:
        samples, rate = tts.create(line, voice=VOICE, speed=0.96, lang="en-us")
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if sample_rate is None:
            sample_rate = rate
        if rate != sample_rate or samples.size == 0:
            raise RuntimeError("TTS returned an empty or inconsistent audio segment.")
        start = cursor
        audio_parts.append(samples)
        cursor += len(samples) / rate
        timings.append((start, cursor, heading, line))
        gap = np.zeros(int(rate * 0.22), dtype=np.float32)
        audio_parts.append(gap)
        cursor += len(gap) / rate

    audio = np.concatenate(audio_parts)
    # Keep the short at least 30 seconds, with a quiet visual tail if narration is shorter.
    minimum = int(sample_rate * 30)
    if len(audio) < minimum:
        audio = np.pad(audio, (0, minimum - len(audio)))
    sf.write(str(AUDIO), audio, sample_rate)
    return sample_rate, len(audio) / sample_rate, timings

def draw_visual(draw, scene_index, frame_index, scene_progress):
    pulse = 0.5 + 0.5 * math.sin(frame_index * 0.11)
    cx, cy = W // 2, 335
    # Different symbolic animated visual for each chapter.
    if scene_index == 0:
        # AI chip
        draw.rounded_rectangle((cx-92, cy-92, cx+92, cy+92), radius=25,
                               fill=(14, 47, 83), outline=(77, 190, 255), width=4)
        draw.rounded_rectangle((cx-47, cy-47, cx+47, cy+47), radius=12,
                               outline=(150, 220, 255), width=3)
        label = "AI"
        f = font(52)
        b = draw.textbbox((0,0), label, font=f)
        draw.text((cx-(b[2]-b[0])/2, cy-30), label, font=f, fill="white")
        for n in range(8):
            x = cx - 65 + n * 18
            draw.line((x, cy-115, x, cy-92), fill=(85, 180, 255), width=4)
            draw.line((x, cy+92, x, cy+115), fill=(85, 180, 255), width=4)
    elif scene_index in (1, 3):
        # Pattern network with moving highlight
        nodes = [(cx,cy-105),(cx-105,cy-25),(cx+105,cy-25),
                 (cx-72,cy+88),(cx+72,cy+88),(cx,cy+20)]
        links = [(0,1),(0,2),(1,3),(1,5),(2,4),(2,5),(3,5),(4,5)]
        for a,b in links:
            draw.line((*nodes[a], *nodes[b]), fill=(55,125,190), width=4)
        for i,(x,y) in enumerate(nodes):
            r = 15 + int(5*pulse) if i == int(scene_progress*len(nodes)) % len(nodes) else 13
            draw.ellipse((x-r,y-r,x+r,y+r), fill=(85,195,255), outline=(210,240,255), width=2)
    elif scene_index == 2:
        # Training loop / adjustment arrows
        for r in (105, 76, 47):
            draw.arc((cx-r,cy-r,cx+r,cy+r), start=25+frame_index*2,
                     end=300+frame_index*2, fill=(90,190,255), width=5)
        draw.ellipse((cx-20,cy-20,cx+20,cy+20), fill=(255,190,90))
        draw.text((cx-48,cy+125), "TEST  •  LEARN  •  ADJUST",
                  font=font(17), fill=(190,220,255))
    elif scene_index == 4:
        # Warning shield
        points = [(cx,cy-125),(cx+100,cy-75),(cx+80,cy+55),(cx,cy+130),
                  (cx-80,cy+55),(cx-100,cy-75)]
        draw.polygon(points, fill=(16,53,83), outline=(255,185,90))
        draw.line((cx,cy-58,cx,cy+32), fill=(255,205,120), width=12)
        draw.ellipse((cx-7,cy+53,cx+7,cy+67), fill=(255,205,120))
    else:
        # Checkmark / verified concept
        draw.ellipse((cx-105,cy-105,cx+105,cy+105), outline=(70,190,255), width=7)
        draw.line((cx-58,cy+5,cx-15,cy+52,cx+68,cy-48),
                  fill=(125,235,190), width=16, joint="curve")

def render_frame(base, frame_no, scene_index, scene_progress, heading, caption,
                 title_font, heading_font, caption_font):
    frame = base.copy()
    draw = ImageDraw.Draw(frame, "RGBA")
    # Slow camera-like drift and orbiting light particles.
    drift = int(9 * math.sin(frame_no * 0.035))
    draw_visual(draw, scene_index, frame_no, scene_progress)
    draw.ellipse((W//2-155+drift, 170, W//2+155+drift, 500),
                 outline=(70,150,220,75), width=2)

    brand = "USA AI EXPLAINED"
    bb = draw.textbbox((0,0), brand, font=title_font)
    draw.text(((W-(bb[2]-bb[0]))/2, 70), brand, font=title_font,
              fill=(190,220,255,255))
    hb = draw.textbbox((0,0), heading, font=heading_font)
    draw.text(((W-(hb[2]-hb[0]))/2, 555), heading, font=heading_font,
              fill=(110,205,255,255))

    # Subtitle panel with wrapped narration.
    panel = (35, 655, W-35, 865)
    draw.rounded_rectangle(panel, radius=22, fill=(2,8,20,215),
                           outline=(80,145,205,150), width=2)
    lines = wrap_words(draw, caption, caption_font, W-90)
    line_height = 36
    y = 690 + max(0, (4-len(lines))*line_height//2)
    for line in lines[:5]:
        bb = draw.textbbox((0,0), line, font=caption_font)
        draw.text(((W-(bb[2]-bb[0]))/2, y), line, font=caption_font,
                  fill=(255,255,255,255))
        y += line_height
    # Bottom progress bar
    draw.rounded_rectangle((45, 910, W-45, 918), radius=4,
                           fill=(50,75,110,180))
    draw.rounded_rectangle((45, 910, 45+int((W-90)*scene_progress), 918),
                           radius=4, fill=(70,190,255,255))
    return frame

def main():
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        raise RuntimeError("FFmpeg and ffprobe must be installed.")
    OUT.mkdir(parents=True, exist_ok=True)
    if FRAMES.exists():
        shutil.rmtree(FRAMES)
    FRAMES.mkdir(parents=True)

    sample_rate, duration, timings = make_voice()
    total_frames = math.ceil(duration * FPS)
    base = make_gradient()
    title_font, heading_font, caption_font = font(19), font(24), font(19)

    print(f"Rendering {duration:.1f}s at {W}x{H}, {FPS} FPS...")
    scene_index = 0
    for frame_no in range(total_frames):
        t = frame_no / FPS
        while scene_index < len(timings)-1 and t >= timings[scene_index][1] + 0.22:
            scene_index += 1
        start, end, heading, caption = timings[scene_index]
        scene_progress = min(1.0, max(0.0, (t-start) / max(0.1, end-start)))
        frame = render_frame(base, frame_no, scene_index, scene_progress,
                             heading, caption, title_font, heading_font, caption_font)
        frame.save(FRAMES / f"frame_{frame_no:04d}.jpg", quality=88)

    run([
        "ffmpeg", "-y", "-framerate", str(FPS),
        "-i", str(FRAMES / "frame_%04d.jpg"), "-i", str(AUDIO),
        "-vf", "scale=1080:1920:flags=lanczos,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-r", "30", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", "-t", f"{duration:.3f}", str(VIDEO)
    ])

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,width,height", "-of", "csv=p=0", str(VIDEO)],
        check=True, capture_output=True, text=True
    ).stdout.replace("\r", "")
    if "video,1080,1920" not in probe:
        raise RuntimeError(f"Expected 1080x1920 video, got: {probe}")
    if not VIDEO.exists() or VIDEO.stat().st_size < 50000:
        raise RuntimeError("Short video is missing or too small.")
    print(f"SUCCESS: {VIDEO} ({VIDEO.stat().st_size:,} bytes)")
    print("Includes scene-based motion graphics, timed English captions, and Kokoro narration.")

if __name__ == "__main__":
    main()
