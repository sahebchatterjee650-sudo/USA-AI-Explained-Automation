"""Gemini writes a Short; Pixabay footage in every scene; word-by-word highlighted subtitles."""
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
        "Write a 25-35 second YouTube Short for a US audience, niche 'AI & Technology Explained'. "
        "One well-established, non-news topic. Do not repeat these: " + done +
        "\nRetention: scene 1 is a surprising hook that raises one clear question; scenes 2-4 build up with short punchy "
        "sentences; scene 5 finally answers that question. The hook must be true and the answer must deliver it. "
        'Return JSON: {"title": str (under 80 chars), "description": str, "hook": str (max 4 words, on-screen), '
        '"scenes": [5 items: {"narration": str (9-15 words, plain American English), '
        '"footage": [3 stock video search terms of 1-2 words, showing concrete filmable things that match the narration]}]}. '
        "No invented numbers.")
    checked = gemini("Fact-check this script. Fix or remove anything false, exaggerated or unsupported. "
                     "Keep exactly the same JSON structure and length limits.\n" + json.dumps(draft))
    assert len(checked["scenes"]) == 5, "bad script"
    return checked

used, credits = set(), []

def footage(queries, out):
    for q in list(queries) + ["technology", "computer"]:
        r = requests.get("https://pixabay.com/api/videos/", timeout=30, params={
            "key": os.environ["PIXABAY_API_KEY"], "q": q[:100], "safesearch": "true", "per_page": 20})
        if not r.ok:
            sys.exit(f"Pixabay error {r.status_code}: {r.text[:200]}")
        for h in r.json()["hits"]:
            if h["id"] in used:
                continue
            v = h["videos"]
            f = v["large"] if v.get("large", {}).get("url") and v["large"].get("width", 9999) <= 2560 else v["medium"]
            data = requests.get(f["url"], headers=UA, timeout=180)
            data.raise_for_status()
            open(out, "wb").write(data.content)
            used.add(h["id"])
            credits.append(f"{h['user']} / Pixabay - {h['pageURL']}")
            return
    sys.exit(f"No footage for {queries}")

def word_times(model, wav, text, seconds):
    words = text.split()
    heard = [w for seg in model.transcribe(wav, word_timestamps=True, language="en")[0] for w in seg.words]
    if len(heard) == len(words):
        return [(w, h.start) for w, h in zip(words, heard)]
    total, t, out = sum(len(w) + 1 for w in words), 0.0, []
    for w in words:  # fallback: time in proportion to word length
        out.append((w, t))
        t += seconds * (len(w) + 1) / total
    return out

def stamp(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"

def subtitles(timed, ends, hook):
    """timed: one list of (word, start) per scene, in whole-video seconds."""
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, "
            "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: W,DejaVu Sans,92,&H00FFFFFF,&H00000000,&H80000000,1,1,8,3,2,70,70,520,1\n"
            "Style: H,DejaVu Sans,80,&H00000000,&H0000E5FF,&H00000000,1,3,18,0,8,70,70,230,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Text\n")
    clean = lambda x: re.sub(r"[{}\\]", "", x).upper()
    lines = [f"Dialogue: 1,{stamp(0)},{stamp(min(3, ends[0]))},H,{clean(hook)}"]
    for words, end in zip(timed, ends):
        for i, (_, start) in enumerate(words):
            first = i // 3 * 3
            text = " ".join(r"{\c&H00E5FF&\fscx112\fscy112}" + clean(w) + r"{\r}" if j == i else clean(w)
                            for j, (w, _) in enumerate(words[first:first + 3], first))
            stop = words[i + 1][1] if i + 1 < len(words) else end
            lines.append(f"Dialogue: 0,{stamp(start)},{stamp(stop)},W,{text}")
    open("subs.ass", "w").write(head + "\n".join(lines) + "\n")

def run(*cmd, **kw):
    subprocess.run(cmd, check=True, **kw)

def main():
    from faster_whisper import WhisperModel
    model = WhisperModel("tiny.en", compute_type="int8")
    script = write_script()
    timed, ends, shots, audio, now, frame = [], [], [], None, 0.0, 0
    for n, scene in enumerate(script["scenes"]):
        run(sys.executable, "-m", "piper", "-m", "en_US-lessac-medium", "--length-scale", "0.92",
            "-f", f"voice{n}.wav", input=scene["narration"].encode())
        with wave.open(f"voice{n}.wav") as w:
            params, data = w.getparams(), w.readframes(w.getnframes())
        rate, size = params.framerate, params.nchannels * params.sampwidth
        spoken = len(data) / size / rate
        silence = bytes(int(0.15 * rate) * size)
        if audio is None:
            audio = wave.open("voice.wav", "wb")
            audio.setparams(params)
        audio.writeframes(data + silence)
        length = spoken + len(silence) / size / rate
        timed.append([(word, now + t) for word, t in word_times(model, f"voice{n}.wav", scene["narration"], spoken)])
        start, now = now, now + length
        ends.append(now)
        for k in range(2):  # two shots per scene, so the picture changes every few seconds
            stop = round((start + length * (k + 1) / 2) * 30)
            footage(scene["footage"][k:], "clip.bin")
            zoom = "1+0.08*on/{0}".format(stop - frame)
            run("ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", "clip.bin", "-an", "-vf",
                "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,"
                f"zoompan=z='{zoom}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=1080x1920:fps=30",
                "-frames:v", str(stop - frame), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                "-pix_fmt", "yuv420p", f"shot{len(shots)}.mp4")
            shots.append(f"file 'shot{len(shots)}.mp4'")
            frame = stop
    audio.close()
    subtitles(timed, ends, script["hook"])
    open("parts.txt", "w").write("\n".join(shots))
    inputs = ["-f", "concat", "-i", "parts.txt", "-i", "voice.wav",
              "-f", "lavfi", "-i", f"color=c=0xFFE500:s=1080x14:r=30:d={now}"]
    graph = f"[0:v]subtitles=subs.ass[s];[s][2:v]overlay=x='-W+W*t/{now}':y=H-14:shortest=1[v]"
    if os.path.exists("music.mp3"):  # optional: add your own licensed track to the repo
        inputs += ["-stream_loop", "-1", "-i", "music.mp3"]
        graph += ";[3:a]volume=0.10[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[x];[x]loudnorm=I=-15:TP=-1.5[a]"
    else:
        graph += ";[1:a]loudnorm=I=-15:TP=-1.5[a]"
    run("ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
        "-t", str(now), "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000",
        "-movflags", "+faststart", "short.mp4")
    open("post.txt", "w").write(f"{script['title']}\n\n{script['description']}\n\nNarration is AI-generated.\nFootage:\n"
                                + "\n".join(credits) + "\n\nSCRIPT (check before publishing):\n"
                                + "\n".join(x["narration"] for x in script["scenes"]))
    open("topics.txt", "a").write(script["title"] + "\n")

main()
