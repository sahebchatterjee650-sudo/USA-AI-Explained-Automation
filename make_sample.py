"""20s vertical sample. Footage: Pixabay (if PIXABAY_API_KEY is set), else Wikimedia Commons (no key)."""
import os, re, subprocess, sys, textwrap, requests

UA = {"User-Agent": "USA-AI-Explained/1.0 (https://github.com/sahebchatterjee650-sudo/USA-AI-Explained-Automation)"}
SCENES = [  # narration, search terms (tried in order)
    ("AI doesn't write a whole answer at once.", ["laptop typing", "computer keyboard"]),
    ("It builds it piece by piece, often just part of a word.", ["computer screen code", "source code"]),
    ("At each step, it estimates what is likely to come next.", ["data center", "server room"]),
    ("That's why it can sound confident and still be wrong. So check the facts.", ["person using laptop", "student computer"]),
]
used, credits = set(), []

def pixabay(q):
    key = os.getenv("PIXABAY_API_KEY")
    if not key:
        return None
    r = requests.get("https://pixabay.com/api/videos/", params={"key": key, "q": q, "safesearch": "true"}, timeout=30)
    r.raise_for_status()
    for h in r.json()["hits"]:
        if h["pageURL"] not in used:
            f = h["videos"]["medium"]
            return f["url"], h["pageURL"], f"{h['user']} / Pixabay Content License"

def commons(q):
    for kind in ("video", "bitmap"):
        r = requests.get("https://commons.wikimedia.org/w/api.php", headers=UA, timeout=30, params={
            "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
            "gsrsearch": f"filetype:{kind} {q}", "gsrlimit": 30, "prop": "imageinfo",
            "iiprop": "url|size|extmetadata", "iiurlwidth": 2560})
        r.raise_for_status()
        pages = r.json().get("query", {}).get("pages", {})
        for p in sorted(pages.values(), key=lambda p: p["index"]):
            i = p["imageinfo"][0]
            meta = i.get("extmetadata", {})
            lic = meta.get("LicenseShortName", {}).get("value", "")
            free = re.match(r"(CC0|Public domain|CC BY \d)", lic, re.I)  # no ShareAlike / NonCommercial
            if not free or i["descriptionurl"] in used or i.get("width", 0) < 1280 or i.get("size", 0) > 150e6:
                continue
            url = i["url"] if kind == "video" else i.get("thumburl", i["url"])
            author = re.sub("<[^>]+>", "", meta.get("Artist", {}).get("value", "unknown")).strip()
            return url, i["descriptionurl"], f"{author} / {lic}"

def run(*cmd, **kw):
    subprocess.run(cmd, check=True, **kw)

parts = []
for n, (line, queries) in enumerate(SCENES):
    hit = next((h for q in queries for src in (pixabay, commons) if (h := src(q))), None)
    if not hit:
        sys.exit(f"No licensed footage for scene {n + 1}: {queries}")
    url, page, credit = hit
    used.add(page)
    credits.append(f"Scene {n + 1}: {credit} - {page}")
    ext = url.split("?")[0].rsplit(".", 1)[-1].lower()
    media = f"media{n}.{ext}"
    with requests.get(url, headers=UA, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(media, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    run(sys.executable, "-m", "piper", "-m", "en_US-lessac-medium", "-f", f"voice{n}.wav", input=line.encode())
    with open(f"cap{n}.txt", "w") as f:
        f.write(textwrap.fill(line, 22))
    loop = ["-loop", "1"] if ext in ("jpg", "jpeg", "png") else ["-stream_loop", "-1"]
    vf = ("scale=1188:2112:force_original_aspect_ratio=increase,"
          "crop=1080:1920:'(iw-ow)/2+40*sin(t/2)':(ih-oh)/2,setsar=1,fps=30,"
          f"drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:textfile=cap{n}.txt:"
          "expansion=none:fontsize=64:fontcolor=white:borderw=5:bordercolor=black:line_spacing=14:"
          "x=(w-text_w)/2:y=h*0.62")
    run("ffmpeg", "-y", "-v", "error", *loop, "-i", media, "-i", f"voice{n}.wav",
        "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, "-af", "apad=pad_dur=0.3", "-shortest",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", f"part{n}.mp4")
    parts.append(f"file 'part{n}.mp4'")

with open("parts.txt", "w") as f:
    f.write("\n".join(parts))
with open("credits.txt", "w") as f:
    f.write("\n".join(credits))
run("ffmpeg", "-y", "-v", "error", "-f", "concat", "-i", "parts.txt", "-c", "copy", "sample.mp4")
