"""Script agent + video agent: Gemini picks a topic and writes it; this renders one Short."""
import json, os, re, subprocess, sys, textwrap, wave, requests

UA = {"User-Agent": "USA-AI-Explained/1.0 (https://github.com/sahebchatterjee650-sudo/USA-AI-Explained-Automation)"}
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

def gemini(prompt):
    errors = []
    for model in ("gemini-3.8-flash", "gemini-3.5-flash-lite"):
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                          headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=180,
                          json={"contents": [{"parts": [{"text": prompt}]}],
                                "generationConfig": {"responseMimeType": "application/json"}})
        if r.ok:
            parts = r.json()["candidates"][0]["content"]["parts"]
            return json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
        errors.append(f"{model}: {r.status_code} {r.text[:300]}")
    sys.exit("Gemini failed\n" + "\n".join(errors))

def write_script():
    done = open("topics.txt").read() if os.path.exists("topics.txt") else ""
    draft = gemini(
        "Write a YouTube Short for a US audience in the niche 'AI & Technology Explained'. "
        "Pick one well-established, non-news topic. Do not repeat these: " + done +
        '\nReturn JSON: {"title": str (under 80 chars), "description": str, "scenes": [5 items: '
        '{"narration": str (10-16 words, plain American English), "heading": str (max 18 chars), '
        '"points": [1-3 strings, max 20 chars each]}]}. Scene 1 is a strong hook. No invented numbers.')
    checked = gemini("Fact-check this script. Fix or remove anything false or unsupported. "
                     "Keep exactly the same JSON structure and length limits.\n" + json.dumps(draft))
    assert len(checked["scenes"]) == 5, "bad script"
    return checked

def footage():
    for q in ("laptop typing", "computer keyboard typing", "server room"):
        r = requests.get("https://commons.wikimedia.org/w/api.php", headers=UA, timeout=30, params={
            "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
            "gsrsearch": f"filetype:video {q}", "gsrlimit": 30, "prop": "imageinfo", "iiprop": "url|size|extmetadata"})
        r.raise_for_status()
        for p in sorted(r.json().get("query", {}).get("pages", {}).values(), key=lambda p: p["index"]):
            i = p["imageinfo"][0]
            meta = i.get("extmetadata", {})
            lic = meta.get("LicenseShortName", {}).get("value", "")
            if re.match(r"(CC0|Public domain|CC BY \d)", lic, re.I) and i.get("width", 0) >= 1280 and i.get("size", 0) < 150e6:
                data = requests.get(i["url"], headers=UA, timeout=180)
                data.raise_for_status()
                open("clip.bin", "wb").write(data.content)
                who = re.sub("<[^>]+>", "", meta.get("Artist", {}).get("value", "unknown")).strip()
                return f"Footage: {who} / {lic} - {i['descriptionurl']}"
    sys.exit("No licensed footage found")

def animate(scene, seconds, out):
    from PIL import Image, ImageDraw, ImageFont
    def draw_fit(d, y, text, size, color, fill=None):
        font = ImageFont.truetype(FONT, size)
        while d.textlength(text, font=font) > 900 and size > 30:
            size -= 2
            font = ImageFont.truetype(FONT, size)
        if fill:
            d.rounded_rectangle((60, y - 85, 1020, y + 85), 30, fill=fill)
        d.text((540, y), text, font=font, fill=color, anchor="mm")
    total = int(seconds * 30) + 1
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1080x1920",
                          "-r", "30", "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    for f in range(total):
        t = f / total
        im = Image.new("RGB", (1080, 1920), "#0b1022")
        d = ImageDraw.Draw(im)
        for y in range(f * 3 % 120, 1920, 120):
            d.line((0, y, 1080, y), fill="#131c38", width=2)
        draw_fit(d, 320, scene["heading"].upper(), 76, "#38d9f5")
        for i, point in enumerate(scene["points"][:3]):
            k = min(1, max(0, (t - i * 0.22) * 5))  # cards rise in one by one
            if k:
                draw_fit(d, int(540 + i * 220 + 80 * (1 - k)), point, 68, "white", "#24508a" if i % 2 else "#1b2745")
        p.stdin.write(im.tobytes())
    p.stdin.close()
    if p.wait():
        sys.exit("animation failed")

def run(*cmd, **kw):
    subprocess.run(cmd, check=True, **kw)

def main():
    script, credit, parts = write_script(), footage(), []
    for n, scene in enumerate(script["scenes"]):
        run(sys.executable, "-m", "piper", "-m", "en_US-lessac-medium", "-f", f"voice{n}.wav",
            input=scene["narration"].encode())
        caps = []
        for i, line in enumerate(textwrap.wrap(scene["narration"], 24)):
            open(f"cap{n}_{i}.txt", "w").write(line)
            caps.append(f"drawtext=fontfile={FONT}:textfile=cap{n}_{i}.txt:expansion=none:fontsize=60:"
                        f"fontcolor=white:borderw=5:bordercolor=black:x=(w-text_w)/2:y={1250 + i * 82}")
        vf, media, loop = ",".join(caps), f"anim{n}.mp4", []
        if n == 0:
            media, loop = "clip.bin", ["-stream_loop", "-1"]
            vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30," + vf
        else:
            with wave.open(f"voice{n}.wav") as w:
                animate(scene, w.getnframes() / w.getframerate() + 0.3, media)
        run("ffmpeg", "-y", "-v", "error", *loop, "-i", media, "-i", f"voice{n}.wav", "-map", "0:v:0",
            "-map", "1:a:0", "-vf", vf, "-af", "loudnorm=I=-15:TP=-1.5,apad=pad_dur=0.3", "-shortest",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", f"part{n}.mp4")
        parts.append(f"file 'part{n}.mp4'")
    open("parts.txt", "w").write("\n".join(parts))
    run("ffmpeg", "-y", "-v", "error", "-f", "concat", "-i", "parts.txt", "-c", "copy", "short.mp4")
    open("post.txt", "w").write(f"{script['title']}\n\n{script['description']}\n\nNarration is AI-generated.\n{credit}\n\n"
                                "SCRIPT (check before publishing):\n" + "\n".join(s["narration"] for s in script["scenes"]))
    open("topics.txt", "a").write(script["title"] + "\n")

main()
