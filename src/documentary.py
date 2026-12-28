"""Render only scene-matched, manually approved and hash-verified footage."""
import argparse, csv, hashlib, json, re, subprocess
from pathlib import Path
import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"output"
FPS=30
PAD=0.45
OVERLAP=0.0
LICENCE=re.compile(r"(?:CC0.*|Public domain|CC BY \d\.\d(?: \w+)?|Pexels License|NASA media usage guidelines)")
def cmd(*args):
    subprocess.run(args,check=True,cwd=OUT)
def duration(p):
    return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(p)],text=True))
def approved_for(scene, library):
    found=[]
    for cid,c in library.items():
        if (c.get("state")=="approved" and c.get("approved_by","").strip()
            and c.get("sha256") and LICENCE.fullmatch(c.get("licence",""))
            and scene["id"] in c.get("scenes",[]) and c.get("duration",0)>8
            and c.get("url") and c.get("page")):
            found.append((cid,c))
    return sorted(found,key=lambda x:(-x[1].get("width",0),-x[1].get("duration",0)))
def download(c,n):
    import requests
    p=OUT/f"source{n}.mp4"
    h=hashlib.sha256()
    with requests.get(c["url"],headers={"User-Agent":"USA-AI-Explained/1.0"},stream=True,timeout=120) as r:
        r.raise_for_status()
        with p.open("wb") as f:
            for b in r.iter_content(1<<20):
                if b: h.update(b); f.write(b)
    if h.hexdigest()!=c["sha256"]:
        p.unlink(missing_ok=True)
        raise SystemExit(f"ERROR: approved file hash changed for {c['id']}")
    return p
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--format",choices=["short"],default="short")
    ap.add_argument("--script",default=str(ROOT/"content/scout_scenes.json"))
    a=ap.parse_args()
    OUT.mkdir(exist_ok=True)
    scenes=json.loads(Path(a.script).read_text("utf-8"))
    library=json.loads((ROOT/"footage/library.json").read_text("utf-8"))
    if not isinstance(scenes,list) or not scenes: raise SystemExit("ERROR: scout scene list is empty or invalid")
    picks=[]; used=set(); gaps=[]
    for s in scenes:
        options=[x for x in approved_for(s,library) if x[0] not in used]
        if not options: gaps.append(str(s["id"]))
        else: used.add(options[0][0]); picks.append(options[0][1])
    if gaps:
        raise SystemExit("STOP: no approved, scene-matched footage for scene(s): "+", ".join(gaps)+". Review scout_output/scout_report.html, then approve exact IDs in footage/approvals.json. No placeholder video was made.")
    tts=Kokoro(str(ROOT/"models/kokoro-v1.0.onnx"),str(ROOT/"models/voices-v1.0.bin"))
    voices=[]; rate=None
    for s in scenes:
        audio,rate=tts.create(s["text"],voice="am_michael",speed=0.96,lang="en-us")
        voices.append(audio.astype(np.float32))
    speech=[len(v)/rate for v in voices]
    total=sum(speech)+2*PAD*len(scenes)
    if total<45:
        extra=(45-total)/len(scenes)
    else: extra=0
    if total>60: raise SystemExit(f"ERROR: narration is {total:.1f}s; shorten the script for a 60s Short.")
    entries=[]; cues=[]; offset=0
    for i,(scene,clip,voice) in enumerate(zip(scenes,picks,voices)):
        src=download(clip,i)
        length=speech[i]+2*PAD+extra
        wav=OUT/f"voice{i}.wav"; sf.write(wav,voice,rate)
        ass=OUT/f"caption{i}.ass"
        caption=re.sub(r"[{}\\\n]"," ",scene["text"])
        ass.write_text("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,Bold,Outline,Alignment,MarginL,MarginR,MarginV\nStyle: Default,DejaVu Sans,58,&H00FFFFFF,&H00101010,1,4,2,80,80,390\n[Events]\nFormat: Layer,Start,End,Style,Text\nDialogue: 0,0:00:00.45,0:00:"+f"{length-PAD:.2f}"+",Default,{caption}\n",encoding="utf-8")
        out=OUT/f"segment{i}.mp4"
        start=min(float(clip.get("best_start",0)),max(0,float(clip["duration"])-length-0.2))
        vf=f"scale=1620:2880:force_original_aspect_ratio=increase,crop=1620:2880,zoompan=z='min(zoom+0.0005,1.08)':d=1:s=1080x1920:fps={FPS},subtitles=caption{i}.ass,format=yuv420p"
        cmd("ffmpeg","-y","-v","error","-ss",str(start),"-i",str(src),"-i",str(wav),"-t",f"{length:.3f}","-vf",vf,"-af","adelay=450|450,apad","-c:v","libx264","-preset","veryfast","-crf","20","-c:a","aac","-b:a","160k","-shortest",out.name)
        entries.append(dict(scene=scene["id"],title=clip["title"],creator=clip["creator"],licence=clip["licence"],licence_url=clip["licence_url"],source_page=clip["page"],sha256=clip["sha256"],approved_by=clip["approved_by"]))
        cues.append((offset+PAD,offset+PAD+speech[i],scene["text"]))
        offset+=length
    listing=OUT/"concat.txt"
    listing.write_text("".join(f"file 'segment{i}.mp4'\n" for i in range(len(scenes))),encoding="utf-8")
    video=OUT/"documentary_short.mp4"
    cmd("ffmpeg","-y","-v","error","-f","concat","-safe","0","-i",listing.name,"-c","copy","-movflags","+faststart",video.name)
    info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(video)],text=True))
    streams={x["codec_type"]:x for x in info["streams"]}
    if "video" not in streams or "audio" not in streams or (streams["video"]["width"],streams["video"]["height"])!=(1080,1920):
        video.unlink(missing_ok=True); raise SystemExit("ERROR: MP4 validation failed: missing audio/video or wrong resolution.")
    actual=float(info["format"]["duration"])
    if not 45<=actual<=60:
        video.unlink(missing_ok=True); raise SystemExit(f"ERROR: MP4 duration {actual:.1f}s is outside 45–60s.")
    with (OUT/"licence_log.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(entries[0])); w.writeheader(); w.writerows(entries)
    (OUT/"ffprobe.json").write_text(json.dumps(info,indent=2),encoding="utf-8")
    def srt_time(t):
        ms=round(t*1000); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); sec,ms=divmod(ms,1000)
        return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"
    (OUT/"subtitles.srt").write_text("".join(f"{i}\\n{srt_time(x)} --> {srt_time(y)}\\n{z}\\n\\n" for i,(x,y,z) in enumerate(cues,1)),encoding="utf-8")
    print(f"VERIFIED {video.name}: {actual:.2f}s, 1080x1920, audio+video, {len(entries)} approved clips.")
if __name__=="__main__": main()
