"""Better cut: AI voice (Kokoro), word highlight, glow, zoom, own ambient sound. Needs blimp_short.py."""
import math, subprocess, numpy as np, soundfile as sf
from PIL import Image, ImageDraw, ImageChops, ImageFilter
from kokoro_onnx import Kokoro
from blimp_short import *
from pretty import nebula, bloom, panel

tts = Kokoro("kokoro-v1.0.onnx", "voices-v1.0.bin")
voice, times = [], []
for _, words in SCENES:
    wav, sr = tts.create(words, voice="am_michael", speed=1.08, lang="en-us")
    wav = np.concatenate([wav, np.zeros(int(sr * .3))])
    voice.append(wav)
    times.append((len(wav) / sr, len(words)))
starts = np.cumsum([0] + [d for d, _ in times])
total = starts[-1]

# sound: low drone plus a sonar ping on every scene change, all generated here
x = np.arange(len(np.concatenate(voice))) / sr
mix = np.concatenate(voice) + .025 * (np.sin(2 * np.pi * 55 * x) + .6 * np.sin(2 * np.pi * 82.5 * x)) * (.7 + .3 * np.sin(x))
for at in starts[:-1]:
    p = np.arange(int(sr * .7)) / sr
    i = int(at * sr)
    seg = .09 * np.sin(2 * np.pi * 880 * p) * np.exp(-6 * p)
    mix[i:i + len(seg)] += seg[:len(mix) - i]
sf.write("mix.wav", mix, sr)

grad = Image.new("RGB", (1, H))
for y in range(H):
    k = math.sin(math.pi * y / H)
    grad.putpixel((0, y), (int(3 + 10 * k), int(9 + 32 * k), int(24 + 62 * k)))
grad = nebula(W, H, 11)

def words_layer(d, s, k):
    words = s.split()
    weight = np.cumsum([len(w) + 2 for w in words])
    now = int(np.searchsorted(weight, min(k, .999) * weight[-1]))
    lines = [[]]
    for i, w in enumerate(words):
        if d.textlength(" ".join([words[j] for j in lines[-1]] + [w]), font=F[60]) > 900:
            lines.append([])
        lines[-1].append(i)
    for n, line in enumerate(lines):
        px = 540 - d.textlength(" ".join(words[i] for i in line), font=F[60]) / 2
        for i in line:
            d.text((px, 1440 + n * 85), words[i], font=F[60], fill=YELLOW if i == now else WHITE,
                   stroke_width=6, stroke_fill="black")
            px += d.textlength(words[i] + " ", font=F[60])

def frame(n):
    at = n / FPS
    i = min(int(np.searchsorted(starts, at, "right")) - 1, len(SCENES) - 1)
    t, length = at - starts[i], times[i][0]
    draw, words = SCENES[i]
    art = Image.new("RGB", (W, H), "black")
    d = ImageDraw.Draw(art)
    for sx, sy, p in STARS:
        sy = (sy + at * 25) % H
        d.ellipse([sx - 2, sy - 2, sx + 2, sy + 2], fill="#42608f")
    draw(d, t * 5 / length)
    z = 1 + .05 * t / length + .06 * max(0, 1 - t / .25)  # slow push in, punch on each cut
    art = art.resize((int(W * z), int(H * z))).crop((int(W * (z - 1) / 2), int(H * (z - 1) / 2),
                                                     int(W * (z - 1) / 2) + W, int(H * (z - 1) / 2) + H))
    glow = art.resize((270, 480)).filter(ImageFilter.GaussianBlur(7)).resize((W, H))
    img = ImageChops.screen(ImageChops.screen(grad, art), glow.point(lambda v: v // 4))
    img = panel(bloom(img, .2), 1405, 1720)
    d = ImageDraw.Draw(img)
    words_layer(d, words, t / (length - .3))
    d.rectangle([0, 0, W * at / total, 10], fill=YELLOW)
    return img

p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                      "-r", str(FPS), "-i", "-", "-i", "mix.wav", "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000",
                      "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac",
                      "-shortest", "-movflags", "+faststart", "Ghost_Blimp_1942_v4.mp4"], stdin=subprocess.PIPE)
for n in range(int(total * FPS)):
    p.stdin.write(frame(n).tobytes())
p.stdin.close()
assert p.wait() == 0
s = Image.new("RGB", (1620, 1920))
for i in range(6):
    s.paste(frame(int((starts[i] + times[i][0] * .85) * FPS)).resize((540, 960)), ((i % 3) * 540, (i // 3) * 960))
s.save("sheet4.jpg")
print(round(total, 1))
