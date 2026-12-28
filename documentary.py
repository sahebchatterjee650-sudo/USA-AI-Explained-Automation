"""Documentary renderer. Uses only approved, hash-checked footage from footage/library.json."""
import argparse
import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path

import numpy as np
import requests
import soundfile as sf
from kokoro_onnx import Kokoro

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
FPS, PAD, X = 30, 0.45, 0.4
RANGES = {"short": (45, 60), "long": (480, 720)}
UA = {"User-Agent": "USA-AI-Explained/0.2 (https://github.com/sahebchatterjee650-sudo/USA-AI-Explained-Automation)"}
LICENCES = r"CC0.*|Public domain|CC BY \d\.\d( \w+)?|Pexels License|NASA media usage guidelines"
GRADE = ("eq=contrast=1.09:saturation=1.06:gamma=0.98,colorbalance=rs=-0.04:bs=0.07:rh=0.04:bh=-0.03,"
         "unsharp=5:5:0.4,vignette=PI/5")


def run(*cmd):
    subprocess.run(cmd, check=True, cwd=OUT)


def seconds(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", str(path)]))


def get(url, **kw):
    r = requests.get(url, headers=UA, timeout=120, **kw)
    r.raise_for_status()
    return r


def plan(scenes, lengths, library):
    """One approved clip per scene, no reuse. Reports every gap at once. No live searching."""
    options = []
    for scene, need in zip(scenes, lengths):
        options.append([(cid, c) for cid, c in library.items()
                        if c.get("state") == "approved" and c.get("approved_by") and c.get("sha256")
                        and re.fullmatch(LICENCES, c.get("licence", "")) and scene["id"] in c.get("scenes", [])
                        and c.get("duration", 0) >= need + 0.5])
    chosen, used = {}, set()
    for n in sorted(range(len(scenes)), key=lambda n: len(options[n])):
        pick = next(((cid, c) for cid, c in options[n] if cid not in used), None)
        if pick:
            chosen[n] = pick[1]
            used.add(pick[0])
    gaps = [str(scene["id"]) for n, scene in enumerate(scenes) if n not in chosen]
    if gaps:
        raise SystemExit(f"ERROR: no approved footage for scene(s) {', '.join(gaps)}. "
                         "Run the scout, approve clips, and upload its library.json to footage/.")
    return [chosen[n] for n in range(len(scenes))]


def fetch(entry, n):
    """Download an approved clip and refuse it if the file changed since approval."""
    path = OUT / f"source{n}{Path(entry['url']).suffix}"
    digest = hashlib.sha256()
    with get(entry["url"], stream=True) as r, path.open("wb") as fh:
        for chunk in r.iter_content(1 << 20):
            digest.update(chunk)
            fh.write(chunk)
    if digest.hexdigest() != entry["sha256"]:
        raise SystemExit(f"ERROR: scene {n + 1}: file differs from the approved copy: {entry['page']}")
    return path


def stamp(t, srt=False):
    cs = round(t * 100)
    text = f"{cs // 360000:02d}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}"
    return f"{text},{cs % 100 * 10:03d}" if srt else f"{text[1:]}.{cs % 100:02d}"


def render(n, clip, credit, scene, speech, length, title, w, h, ends):
    caption = scene["text"]
    tall = h > w
    safe = lambda s: re.sub(r"[{}\\\n]", " ", s)
    ass = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,Bold,Outline,Alignment,MarginL,MarginR,MarginV",
        f"Style: S,DejaVu Sans,{62 if tall else 48},&H00FFFFFF,&H00101010,1,4,2,90,90,{420 if tall else 70}",
        f"Style: T,DejaVu Sans,{74 if tall else 64},&H00FFFFFF,&H00101010,1,4,8,80,80,{h // 9}",
        "Style: C,DejaVu Sans,24,&H00E0E0E0,&H00101010,0,2,7,36,36,36",
        "[Events]", "Format: Layer,Start,End,Style,Text",
        f"Dialogue: 0,{stamp(0)},{stamp(length)},C,{safe(credit['creator'])[:60]} / {safe(credit['licence'])}",
        f"Dialogue: 0,{stamp(PAD)},{stamp(PAD + speech)},S,{{\\fad(100,100)}}{safe(caption)}"
    ]
    if title:
        ass.append(f"Dialogue: 1,{stamp(0)},{stamp(2.6)},T,{{\\fad(350,350)}}{safe(title).upper()}")
    (OUT / f"scene{n}.ass").write_text("\n".join(ass) + "\n", encoding="utf-8")
    frames = round(length * FPS)
    p = f"on/{frames}"
    zoom = [f"1+0.10*{p}", f"1.10-0.10*{p}", "1.12", "1.12"][n % 4]
    pan = {2: f"(0.2+0.6*{p})", 3: f"(0.8-0.6*{p})"}.get(n % 4, str(scene.get("focus", 0.5)))
    big_w, big_h = w * 3 // 2, h * 3 // 2
    vf = (f"fps={FPS},scale={big_w}:{big_h}:force_original_aspect_ratio=increase,crop={big_w}:{big_h},"
          f"zoompan=z='{zoom}':x='(iw-iw/zoom)*{pan}':y='(ih-ih/zoom)/2':d=1:s={w}x{h}:fps={FPS},"
          f"setsar=1,{GRADE},subtitles=scene{n}.ass,{ends}format=yuv420p,settb=AVTB")
    clip_duration = seconds(clip)
    start = min(scene.get("start", clip_duration * 0.25), clip_duration - length - 0.2)
    run("ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0, start):.2f}", "-i", str(clip),
        "-t", f"{length:.3f}", "-an", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", f"scene{n}.mp4")


def soundtrack(voice, cuts, rate):
    t = np.arange(len(voice)) / rate
    pad = sum(np.sin(2 * np.pi * f * t) for f in (110, 164.81, 220, 277.18))
    pad *= 0.012 * (0.75 + 0.25 * np.sin(2 * np.pi * 0.12 * t)) * np.minimum(1, np.minimum(t, t[-1] - t) / 1.5)
    window = int(rate * 0.25)
    level = np.convolve(np.abs(voice), np.ones(window) / window, mode="same")
    mix = voice + pad * (1 - 0.6 * np.clip(level / 0.04, 0, 1))
    noise = np.random.default_rng(1).standard_normal(int(rate * 0.45))
    whoosh = np.convolve(noise, np.ones(14) / 14, mode="same") * np.hanning(len(noise)) ** 2 * 0.09
    for cut in cuts:
        a = int(cut * rate) - len(whoosh) // 2
        b = a + len(whoosh)
        if a < 0:
            whoosh_part = whoosh[-a:]
            mix[:min(len(mix), b)] += whoosh_part[:min(len(mix), b)]
        elif a < len(mix):
            mix[a:min(len(mix), b)] += whoosh[:min(len(whoosh), len(mix) - a)]
    return mix.astype(np.float32)


def validate(video, total, fmt, w, h, cues):
    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)
    ]))
    (OUT / "ffprobe.json").write_text(json.dumps(info, indent=2))
    streams = {s["codec_type"]: s for s in info["streams"]}
    duration = float(info["format"]["duration"])
    problems = []
    if "video" not in streams or "audio" not in streams or (
            streams["video"]["width"], streams["video"]["height"]) != (w, h):
        problems.append("wrong streams or resolution")
    low, high = RANGES[fmt]
    if not low <= duration <= high or abs(duration - total) > 0.25:
        problems.append(f"duration {duration:.2f}s")
    if any(a >= b or b > duration for a, b, _ in cues) or any(
            x[1] > y[0] for x, y in zip(cues, cues[1:])):
        problems.append("subtitle timing")
    check = subprocess.run([
        "ffmpeg", "-v", "info", "-i", str(video), "-af", "volumedetect", "-f", "null", "-"
    ], capture_output=True, text=True)
    peak = re.search(r"max_volume: (-?[\d.]+) dB", check.stderr)
    if check.returncode or not peak or float(peak[1]) < -20:
        problems.append("decode failure or near-silent audio")
    if problems:
        video.unlink()
        raise SystemExit("ERROR: validation failed: " + ", ".join(problems))
    print(f"VERIFIED {video.name}: {w}x{h}, {duration:.2f}s, audio peak {peak[1]} dB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", choices=RANGES, default="short")
    ap.add_argument("--script", default=str(ROOT / "content/scout_scenes.json"))
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    w, h = (1080, 1920) if args.format == "short" else (1920, 1080)
    story = {"title": "AI Robots Beyond Earth", "scenes": json.loads(Path(args.script).read_text("utf-8"))}
    tts = Kokoro(str(ROOT / "models/kokoro-v1.0.onnx"), str(ROOT / "models/voices-v1.0.bin"))
    voices = []
    for scene in story["scenes"]:
        samples, rate = tts.create(scene["text"], voice="am_michael", speed=0.96, lang="en-us")
        voices.append(samples)
    low, high = RANGES[args.format]
    lengths = [len(v) / rate + 2 * PAD for v in voices]
    overlap = X * (len(voices) - 1)
    if len(voices) > 20:
        raise SystemExit("ERROR: more than 20 scenes needs chaptered rendering, not built yet.")
    extra = max(0, low + 1 + overlap - sum(lengths)) / len(lengths)
    if sum(lengths) - overlap > high or extra > 2:
        raise SystemExit(f"ERROR: script runs {sum(lengths):.0f}s; {args.format} needs {low}-{high}s.")
    lengths = [int(np.ceil((x + extra) * FPS)) / FPS for x in lengths]

    library = json.loads((ROOT / "footage/library.json").read_text("utf-8"))
    picks = plan(story["scenes"], lengths, library)
    credits, tracks, cues, offset = [], [], [], 0.0
    for n, (scene, voice, length) in enumerate(zip(story["scenes"], voices, lengths)):
        credit = picks[n]
        clip = fetch(credit, n)
        scene = dict(scene, start=credit.get("best_start", 0))  # the part that passed the visual check
        credits.append(dict(credit, scene=n + 1, source_page=credit["page"], review="approved by " + credit["approved_by"]))
        speech = len(voice) / rate
        ends = "fade=t=in:d=0.4," if n == 0 else ""
        if n == len(voices) - 1:
            ends += f"fade=t=out:st={length - 0.6:.3f}:d=0.6,"
        render(n, clip, credit, scene, speech, length, story["title"] if n == 0 else "", w, h, ends)
        track = np.zeros(round(length * rate), dtype=np.float32)
        track[round(PAD * rate):round(PAD * rate) + len(voice)] = voice
        tracks.append(track)
        cues.append((offset + PAD, offset + PAD + speech, scene["text"]))
        offset += length - X

    fields = ["scene", "title", "creator", "licence", "licence_url", "source_page", "sha256", "review"]
    with (OUT / "licence_log.csv").open("w", newline="", encoding="utf-8") as fh:
        log = csv.DictWriter(fh, fields, extrasaction="ignore")
        log.writeheader()
        log.writerows(credits)
    (OUT / "subtitles.srt").write_text("\n".join(
        f"{n}\n{stamp(a, True)} --> {stamp(b, True)}\n{x}\n"
        for n, (a, b, x) in enumerate(cues, 1)), "utf-8")
    offset += X
    starts = np.cumsum([x - X for x in lengths])[:-1]
    voice = np.zeros(round(offset * rate), dtype=np.float32)
    for at, track in zip([0.0, *starts], tracks):
        a = round(at * rate)
        piece = track[:len(voice) - a]
        voice[a:a + len(piece)] += piece
    sf.write(OUT / "mix.wav", soundtrack(voice, starts + X / 2, rate), rate)
    kinds = ["fade", "smoothleft", "fade", "circleopen"]
    graph, last = [], "0:v"
    for n, at in enumerate(starts, 1):
        graph.append(f"[{last}][{n}:v]xfade=transition={kinds[n % 4]}:duration={X}:offset={at:.4f}[x{n}]")
        last = f"x{n}"
    inputs = [a for n in range(len(lengths)) for a in ("-i", f"scene{n}.mp4")]
    video = OUT / f"documentary_{args.format}.mp4"
    run("ffmpeg", "-y", "-loglevel", "error", *inputs, "-i", "mix.wav", "-filter_complex", ";".join(graph),
        "-map", f"[{last}]", "-map", f"{len(lengths)}:a", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", "-pix_fmt", "yuv420p", "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000", "-c:a", "aac",
        "-b:a", "192k", "-t", f"{offset:.3f}", "-movflags", "+faststart", video.name)
    validate(video, offset, args.format, w, h, cues)
    run("ffmpeg", "-y", "-loglevel", "error", "-i", video.name, "-vf",
        f"fps={len(lengths)}/{offset:.3f},scale=270:-2,tile=4x{(len(lengths) + 3) // 4}",
        "-frames:v", "1", "contact_sheet.jpg")


if __name__ == "__main__":
    main()
