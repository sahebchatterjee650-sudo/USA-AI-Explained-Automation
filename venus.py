import math, random, subprocess, numpy as np, soundfile as sf
from PIL import Image, ImageDraw, ImageFont
from kokoro_onnx import Kokoro
from art import lit, FONT
from pretty import nebula, bloom, halo, panel
BG = nebula()
AIR, CORONA = halo(900, (255, 180, 90)), halo(620, (255, 190, 40))

W, H, FPS = 1080, 1920, 30
YELLOW, CYAN, WHITE = "#ffd21f", "#35e0ff", "#ffffff"
F = {s: ImageFont.truetype(FONT, s) for s in (48, 62, 90, 170)}
LINES = ["On Venus, one spin takes longer than one year.",
         "Venus turns so slowly that a single spin takes 243 Earth days.",
         "But it circles the Sun in just 225 days.",
         "It also spins backwards, so the Sun rises in the west.",
         "From one sunrise to the next is about 117 Earth days.",
         "So how long is a day on Venus? It depends what you call a day."]

def planet(size, color, bands):
    base = lit(size, size, color, 2, .18, 1.0, 60)
    y, x = np.mgrid[0:size, 0:size * 2] / size
    wave = 1 + bands * np.sin(y * 22 + 2.5 * np.sin(x * 2 * math.pi) + np.sin(y * 9 + x * 4 * math.pi))
    return np.array(base).astype(float), wave

def spin(p, shift):
    base, wave = p
    n = base.shape[0]
    out = base.copy()
    out[..., :3] *= wave[:, (np.arange(n) + int(shift * n)) % (2 * n), None]
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"), "RGBA")

VENUS = planet(620, (232, 178, 96), .14)
SMALL = spin(VENUS, 0).resize((110, 110))
SUN = lit(260, 260, (255, 196, 40), 2, .9, .3, 60)

tts = Kokoro("kokoro-v1.0.onnx", "voices-v1.0.bin")
voice = []
for line in LINES:
    wav, sr = tts.create(line, voice="am_michael", speed=1.05, lang="en-us")
    voice.append(np.concatenate([wav, np.zeros(int(sr * .35))]))
dur = [len(v) / sr for v in voice]
starts = np.cumsum([0] + dur)
mix = np.concatenate(voice)
x = np.arange(len(mix)) / sr
mix = mix + .025 * (np.sin(2 * np.pi * 65 * x) + .5 * np.sin(2 * np.pi * 97.5 * x))
for at in starts[:-1]:
    p = np.arange(int(sr * .6)) / sr
    i = int(at * sr)
    seg = .08 * np.sin(2 * np.pi * 740 * p) * np.exp(-7 * p)
    mix[i:i + len(seg)] += seg[:len(mix) - i]
sf.write("venus.wav", mix, sr)

random.seed(3)
STARS = [(random.randrange(W), random.randrange(H)) for _ in range(160)]

def text(d, y, s, size=62, fill=WHITE, x=540):
    d.text((x, y), s, font=F[size], fill=fill, anchor="mm", stroke_width=6, stroke_fill="black")

def paste(img, sprite, x, y):
    glow = CORONA if sprite is SUN else AIR.resize((int(sprite.width * 1.45),) * 2)
    img.paste(glow, (int(x - glow.width / 2), int(y - glow.height / 2)), glow)
    img.paste(sprite, (int(x - sprite.width / 2), int(y - sprite.height / 2)), sprite)

def frame(n):
    at = n / FPS
    i = min(int(np.searchsorted(starts, at, "right")) - 1, len(LINES) - 1)
    t, k = at - starts[i], min((at - starts[i]) / (dur[i] - .35), .999)
    img = BG.copy()
    d = ImageDraw.Draw(img)
    for sx, sy in STARS:
        d.ellipse([sx - 2, (sy + at * 20) % H - 2, sx + 2, (sy + at * 20) % H + 2], fill="#51688f")
    if i in (0, 1):
        paste(img, spin(VENUS, -at * .08), 540, 800)
        if i == 0:
            text(d, 260, "1 SPIN > 1 YEAR?", 90, YELLOW)
        else:
            text(d, 230, str(int(243 * min(k * 1.4, 1))), 170, YELLOW)
            text(d, 360, "Earth days for 1 spin")
    elif i == 2:
        d.ellipse([160, 420, 920, 1180], outline="#3b5a8c", width=5)
        paste(img, SUN, 540, 800)
        a = -math.pi / 2 - 2 * math.pi * min(k * 1.2, 1)
        paste(img, SMALL, 540 + 380 * math.cos(a), 800 + 380 * math.sin(a))
        text(d, 230, str(int(225 * min(k * 1.2, 1))), 170, CYAN)
        text(d, 360, "Earth days for 1 orbit", x=540)
    elif i == 3:
        text(d, 260, "SPINS BACKWARDS", 90, CYAN)
        paste(img, SUN, 190, 900 - 380 * k)
        paste(img, spin(VENUS, -at * .25).resize((440, 440)), 700, 850)
        text(d, 1180, "WEST", x=190)
    elif i == 4:
        paste(img, SUN, 540 - 400 * math.cos(math.pi * k), 850 - 420 * math.sin(math.pi * k))
        d.rectangle([0, 980, W, 1330], fill="#4a2a17")
        text(d, 200, "SUNRISE TO SUNRISE", 62)
        text(d, 320, f"~{int(117 * k) + 1} days", 90, YELLOW)
    else:
        paste(img, spin(VENUS, -at * .08).resize((420, 420)), 540, 520)
        for y, a, b, c in ((880, "1 spin", "243", YELLOW), (1010, "1 orbit", "225", CYAN), (1140, "sunrise gap", "~117", WHITE)):
            text(d, y, a, x=360)
            text(d, y, b, 90, c, x=760)
    img = panel(bloom(img))
    d = ImageDraw.Draw(img)
    words = LINES[i].split()
    weight = np.cumsum([len(w) + 2 for w in words])
    now = int(np.searchsorted(weight, k * weight[-1]))
    rows = [[]]
    for j, w in enumerate(words):
        if d.textlength(" ".join([words[q] for q in rows[-1]] + [w]), font=F[62]) > 900:
            rows.append([])
        rows[-1].append(j)
    for r, row in enumerate(rows):
        px = 540 - d.textlength(" ".join(words[j] for j in row), font=F[62]) / 2
        for j in row:
            d.text((px, 1400 + r * 85), words[j], font=F[62], fill=YELLOW if j == now else WHITE,
                   stroke_width=6, stroke_fill="black")
            px += d.textlength(words[j] + " ", font=F[62])
    d.rectangle([0, 0, W * at / starts[-1], 10], fill=YELLOW)
    return img

p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                      "-r", str(FPS), "-i", "-", "-i", "venus.wav", "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000",
                      "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac",
                      "-shortest", "-movflags", "+faststart", "Venus_fact_v2.mp4"], stdin=subprocess.PIPE)
for n in range(int(starts[-1] * FPS)):
    p.stdin.write(frame(n).tobytes())
p.stdin.close()
assert p.wait() == 0
s = Image.new("RGB", (1620, 1920))
for i in range(6):
    s.paste(frame(int((starts[i] + dur[i] * .7) * FPS)).resize((540, 960)), ((i % 3) * 540, (i // 3) * 960))
s.save("vsheet2.jpg")
print(round(starts[-1], 1))
