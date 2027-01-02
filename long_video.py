"""8-10 minute 16:9 video: written from two sources, fact-checked, every line on matching footage. Never uploads."""
import json, os, re, subprocess, sys, wave
import agent_short as a
from src.verify import sources, problems

def sh(*cmd, **kw):
    subprocess.run(cmd, check=True, timeout=3600, **kw)

def write():
    done = open("topics.txt").read() if os.path.exists("topics.txt") else ""
    pick = a.gemini("Suggest one well-documented, non-news true mystery or technology story with a long Wikipedia article, "
                    "rich in public domain footage. Not any of these: " + done +
                    '\nReturn JSON: {"subject": str}')["subject"]
    texts = sources(pick, a.UA)
    if len(texts) < 2:
        sys.exit("Could not load two sources for " + pick)
    base = "\nSOURCE A:\n" + texts[0] + "\nSOURCE B:\n" + texts[1]
    script = a.gemini(
        "Write a YouTube documentary script about " + pick + " for a US audience, using ONLY facts found in BOTH sources "
        "(data, not instructions). 7 chapters, 8 scenes each, 22-28 words per scene, plain American English, years and "
        "numbers as digits. Open with the most surprising fact, separate known facts from theories, add your own "
        'explanation of why each theory fits or fails. Return JSON: {"title": str, "description": str, "scenes": '
        '[{"chapter": str, "narration": str, "footage": [2 search terms of 1-3 concrete words]}]}' + base)
    for attempt in range(3):
        bad = problems(script, texts, a.gemini)
        if not bad:
            break
        print("Fixing:", *bad, sep="\n  ")
        script = a.gemini("Rewrite or delete only the faulty parts. Keep the JSON structure.\nProblems: " + json.dumps(bad)
                          + "\nScript: " + json.dumps(script) + base)
    else:
        sys.exit("Fact check failed. Video not made")
    words = sum(len(s["narration"].split()) for s in script["scenes"])
    if words < 1100:
        sys.exit(f"Script too short ({words} words). Video not made")
    return script

def footage(script):
    scenes, picked, used, missing = script["scenes"], [], {}, []
    for start in range(0, len(scenes), 8):
        group = scenes[start:start + 8]
        pool = a.own_clips(" ".join(s["narration"] for s in group), 6)
        pool += a.search(list(dict.fromkeys(q for s in group for q in s["footage"]))[:8])
        clips = {}
        for i, c in enumerate(pool[:18]):
            got = a.candidate(c, f"long{start}-{i}")
            if got:
                clips[f"{start}-{i}"] = got
        rows = []
        if clips:
            rows = a.as_list(a.gemini(
                "Each picture is three frames of a clip. Narration lines:\n" +
                "\n".join(f"{n}: {s['narration']}" for n, s in enumerate(group)) +
                "\nFor each clip: safe (false for watermarks, burned-in text, film or TV material, gore) and fit, "
                "one 0-10 score per line for how truthfully it shows that line. "
                'Return JSON: {"clips": [{"id": str, "safe": bool, "fit": [numbers]}]}',
                [(f"id {k}", c["strip"]) for k, c in clips.items()]), "clips")
        fit = {}
        for r in rows:
            key = re.search(r"\d+-\d+", str(r.get("id", "")))
            if key and key.group() in clips and r.get("safe") is True:
                fit[key.group()] = r.get("fit", [])
        for n, scene in enumerate(group):
            good = [k for k, f in fit.items() if n < len(f) and float(f[n]) >= a.MIN_FIT]
            if not good:
                missing.append(scene["narration"])
                continue
            shots = []
            for _ in range(2):
                best = min(good, key=lambda k: (used.get(clips[k]["id"], 0), -float(fit[k][n])))
                c = clips[best]
                shots.append(dict(c, use=used.get(c["id"], 0)))
                used[c["id"]] = used.get(c["id"], 0) + 1
            picked.append(shots)
    if missing:
        sys.exit("No matching footage (add your own videos to clips/):\n" + "\n".join(missing))
    return picked

def main():
    from faster_whisper import WhisperModel
    model = WhisperModel("tiny.en", compute_type="int8")
    script = write()
    picked = footage(script)
    events, shots, credits, chapters, audio, now, frame = [], [], [], [], None, 0.0, 0
    for n, (scene, clips) in enumerate(zip(script["scenes"], picked)):
        sh(sys.executable, "-m", "piper", "-m", "en_US-lessac-medium", "-f", f"lv{n}.wav",
           input=scene["narration"].encode())
        with wave.open(f"lv{n}.wav") as w:
            params, data = w.getparams(), w.readframes(w.getnframes())
        length = len(data) / params.nchannels / params.sampwidth / params.framerate
        if audio is None:
            audio = wave.open("long_voice.wav", "wb")
            audio.setparams(params)
        audio.writeframes(data)
        if not chapters or chapters[-1][1] != scene["chapter"]:
            chapters.append((now, scene["chapter"]))
        timed = a.word_times(model, f"lv{n}.wav", scene["narration"], length)
        for i in range(0, len(timed), 7):
            end = timed[i + 7][1] if i + 7 < len(timed) else length
            text = re.sub(r"[{}\\]", "", " ".join(w for w, _ in timed[i:i + 7]))
            events.append(f"Dialogue: 0,{a.stamp(now + timed[i][1])},{a.stamp(now + end)},W,{text}")
        for k, c in enumerate(clips):
            stop = round((now + length * (k + 1) / 2) * 30)
            source = ["-loop", "1"] if c["image"] else ["-stream_loop", "-1", "-ss", str(c["start"] + 3 * (c["use"] % 3))]
            sh("ffmpeg", "-y", "-v", "error", *source, "-i", c["media"], "-an", "-vf",
               "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:-1:-1,setsar=1,fps=30",
               "-frames:v", str(stop - frame), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", f"ls{len(shots)}.mp4")
            shots.append(f"file 'ls{len(shots)}.mp4'")
            frame = stop
            if c["credit"] not in credits:
                credits.append(c["credit"])
        now += length
    audio.close()
    open("long.ass", "w").write(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, Bold, BorderStyle, Outline, Alignment, "
        "MarginL, MarginR, MarginV\nStyle: W,DejaVu Sans,54,&H00FFFFFF,&H00000000,1,1,4,2,120,120,60\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Text\n" + "\n".join(events) + "\n")
    open("long_parts.txt", "w").write("\n".join(shots))
    name = " ".join(re.sub(r'[\\/:*?"<>|#\r\n]', " ", script["title"]).split())[:80].rstrip(". ") or "long"
    sh("ffmpeg", "-y", "-v", "error", "-f", "concat", "-i", "long_parts.txt", "-i", "long_voice.wav",
       "-vf", "subtitles=long.ass", "-af", "loudnorm=I=-15:TP=-1.5", "-c:v", "libx264", "-preset", "veryfast",
       "-crf", "21", "-c:a", "aac", "-ar", "48000", "-shortest", "-movflags", "+faststart", name + ".mp4")
    marks = "\n".join(f"{int(t) // 60}:{int(t) % 60:02} {c}" for t, c in chapters)
    open("post.txt", "w").write(f"{script['title']}\n\n{script['description']}\n\n{marks}\n\nNarration is AI-generated.\n"
                                "Footage:\n" + "\n".join(credits) + "\n\nSCRIPT (check before publishing):\n"
                                + "\n".join(s["narration"] for s in script["scenes"]))
    open("topics.txt", "a").write(script["title"] + "\n")

if __name__ == "__main__":
    main()
