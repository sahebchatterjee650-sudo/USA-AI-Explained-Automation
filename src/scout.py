"""Footage scout: searches every scene, screens rights, probes files, writes a report. Renders nothing."""
import datetime, hashlib, json, re, subprocess, time
from html import escape
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "scout_output"
UA = "USA-AI-Explained-Scout/1.0 (https://github.com/sahebchatterjee650-sudo/USA-AI-Explained-Automation)"
PAGES, KEEP, MAX_PROBES = 3, 6, 30
NOW = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
# explicit claims reject; company or agency mentions only flag for review
CLAIM = r"©|all rights reserved|copyright\s*(\(c\)|\d{4}|:|by\b|held)|getty images|\breuters\b|associated press"
FLAG = r"copyright|courtesy|spacex|boeing|lockheed|\besa\b|jaxa|csa\b|music|interview"
FREE = r"CC0.*|Public domain|CC BY \d\.\d( \w+)?"
errors = []


def get(url, **params):
    for wait in (2, 8, 20):
        r = requests.get(url, params=params or None, headers={"User-Agent": UA}, timeout=60)
        if r.status_code not in (429, 503):
            break
        time.sleep(wait)
    r.raise_for_status()
    return r.json()


def clean(value):
    return re.sub(r"<[^>]+>", " ", str(value or "")).strip()


def nasa(query):
    for page in range(1, PAGES + 1):
        col = get("https://images-api.nasa.gov/search", q=query, media_type="video",
                  page=page, page_size=40)["collection"]
        for item in col["items"]:
            try:
                d = item["data"][0]
                yield {"id": "nasa:" + d["nasa_id"], "source": "NASA", "title": clean(d.get("title")),
                       "description": clean(d.get("description")), "keywords": " ".join(d.get("keywords", [])),
                       "creator": clean(d.get("secondary_creator") or d.get("photographer") or d.get("center") or "NASA"),
                       "licence": "NASA media usage guidelines",
                       "licence_url": "https://www.nasa.gov/nasa-brand-center/images-and-media/",
                       "page": "https://images.nasa.gov/details/" + d["nasa_id"], "href": item["href"]}
            except (KeyError, IndexError) as e:
                errors.append(f"NASA item skipped: {e!r}")
        if len(col["items"]) < 40:
            break


def commons(query):
    offset = 0
    for _ in range(PAGES):
        data = get("https://commons.wikimedia.org/w/api.php", action="query", format="json",
                   generator="search", gsrnamespace=6, gsrlimit=30, gsroffset=offset,
                   gsrsearch="filetype:video " + query, prop="imageinfo", iiprop="url|extmetadata")
        for p in sorted(data.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0)):
            try:
                info = p["imageinfo"][0]
                meta = {k: clean(v.get("value")) for k, v in info.get("extmetadata", {}).items()}
                yield {"id": f"commons:{p['pageid']}", "source": "Wikimedia Commons", "title": p["title"],
                       "description": meta.get("ImageDescription", ""), "keywords": meta.get("Categories", ""),
                       "creator": meta.get("Artist") or "Unknown", "licence": meta.get("LicenseShortName", ""),
                       "licence_url": meta.get("LicenseUrl", ""), "page": info["descriptionurl"], "url": info["url"]}
            except (KeyError, IndexError) as e:
                errors.append(f"Commons item skipped: {e!r}")
        if "continue" not in data:
            break
        offset = data["continue"].get("gsroffset", offset + 30)


def relevance(c, scene):
    """Require a meaningful match in title/keywords; descriptions alone are too noisy."""
    title = c["title"].lower()
    keys = c["keywords"].lower()
    desc = c["description"].lower()
    terms = [t.lower() for t in scene["subject_terms"]]
    # Generic words must not satisfy a scene that has a named/specific subject.
    generic = {"robot", "robotic", "robotics", "server", "servers", "computer"}
    specific = [t for t in terms if t not in generic]
    title_hits = [t for t in terms if re.search(rf"\\b{re.escape(t)}s?\\b", title)]
    key_hits = [t for t in terms if re.search(rf"\\b{re.escape(t)}s?\\b", keys)]
    desc_hits = [t for t in terms if re.search(rf"\\b{re.escape(t)}s?\\b", desc)]
    strong_title = [t for t in title_hits if t not in generic]
    strong_keys = [t for t in key_hits if t not in generic]
    # If specific scene terms exist, require one of them in title/keywords.
    if specific and not (strong_title or strong_keys):
        return 0
    if not specific and not (title_hits or key_hits):
        return 0
    return 8 * len(title_hits) + 4 * len(key_hits) + min(len(desc_hits), 2)


def rights(c):
    text = " ".join(c[k] for k in ("title", "description", "creator"))
    if c["source"] == "Wikimedia Commons" and not re.fullmatch(FREE, c["licence"]):
        return "rejected", f"licence not accepted: {c['licence'] or 'unknown'}"
    claim = re.search(CLAIM, text, re.I)
    if claim:
        return "rejected", f"explicit rights claim: '{claim[0]}'"
    flags = sorted({m.lower() for m in re.findall(FLAG, text, re.I)})
    return "needs_review", "check: " + ", ".join(flags) if flags else "check asset page"


def probe(c, need):
    """Read the real file: return (ok, reason)."""
    if "url" not in c:
        files = get(c["href"].replace(" ", "%20"))
        order = ("~large.mp4", "~medium.mp4", "~orig.mp4", "~mobile.mp4", "~orig.mov")
        url = next((f for s in order for f in files if f.lower().endswith(s)), None)
        if not url:
            return False, "no downloadable video rendition"
        c["url"] = url.replace("http://", "https://").replace(" ", "%20")
    r = subprocess.run(["ffprobe", "-v", "error", "-user_agent", UA, "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,codec_name:format=duration,size", "-of", "json", c["url"]],
                       capture_output=True, text=True, timeout=90)
    if r.returncode:
        return False, "download/format error: " + r.stderr.strip()[-120:]
    info = json.loads(r.stdout)
    if not info.get("streams"):
        return False, "no video stream"
    v = info["streams"][0]
    c.update(width=v["width"], height=v["height"], codec=v["codec_name"],
             duration=float(info["format"].get("duration", 0)), bytes=int(info["format"].get("size", 0)))
    if c["duration"] < need:
        return False, f"too short: {c['duration']:.1f}s, need {need:.1f}s"
    if c["height"] < 720 or c["width"] < 960:
        return False, f"low resolution: {c['width']}x{c['height']}"
    if c["bytes"] > 500e6:
        return False, "file over 500 MB"
    thumb = f"thumbs/{re.sub(r'[^A-Za-z0-9]+', '_', c['id'])}.jpg"
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-user_agent", UA, "-ss", f"{c['duration'] * 0.4:.1f}",
                        "-i", c["url"], "-frames:v", "1", "-vf", "scale=360:-2", str(OUT / thumb)],
                       capture_output=True, text=True, timeout=120)
    if r.returncode or not (OUT / thumb).exists():
        return False, "could not decode a frame"
    c["thumb"] = thumb
    return True, ""


def scout(scene, library, banned):
    need = len(scene["text"].split()) / 2.3 + 1.5
    usable, rejected, seen = [], [], set()
    for cid, c in library.items():  # reuse approved library entries before searching
        if c["state"] == "approved" and cid not in banned and scene["id"] in c["scenes"] and c["duration"] >= need:
            usable.append(dict(c, level="library", score=99))
    if usable:
        return need, usable, rejected, 0
    probes = 0
    for level, queries in scene["queries"].items():  # exact, then synonyms, then related
        for query in queries:
            for source in (nasa, commons):
                per_query = 0
                try:
                    for c in source(query):
                        if c["id"] in seen or len(usable) >= KEEP or probes >= MAX_PROBES or per_query >= 8:
                            continue
                        score = relevance(c, scene)
                        if not score:
                            continue  # not clearly about this scene
                        seen.add(c["id"])
                        state, note = ("rejected", "rejected by you") if c["id"] in banned else rights(c)
                        if state == "rejected":
                            rejected.append(dict(c, state=state, reason=note))
                            continue
                        probes += 1
                        per_query += 1
                        try:
                            ok, reason = probe(c, need)
                        except Exception as e:  # one bad file skips only that file
                            ok, reason = False, f"probe error: {type(e).__name__}"
                        if ok:
                            usable.append(dict(c, state=state, note=note, level=level, score=score, query=query))
                        else:
                            rejected.append(dict(c, state="rejected", reason=reason))
                except Exception as e:
                    errors.append(f"{source.__name__} '{query}': {type(e).__name__}: {str(e)[:150]}")
        if len(usable) >= 3:
            break
    order = {"exact": 0, "synonym": 1, "related": 2}
    usable.sort(key=lambda c: (order[c["level"]], -c["score"], c["height"] < 1080))
    return need, usable, rejected, probes


def sha256(c):
    h = hashlib.sha256()
    with requests.get(c["url"], stream=True, headers={"User-Agent": UA}, timeout=120) as r:
        r.raise_for_status()
        for chunk in r.iter_content(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def main():
    (OUT / "thumbs").mkdir(parents=True, exist_ok=True)
    scenes = json.loads((ROOT / "content/scout_scenes.json").read_text("utf-8"))
    library = json.loads((ROOT / "footage/library.json").read_text("utf-8"))
    approvals = json.loads((ROOT / "footage/approvals.json").read_text("utf-8"))
    banned = set(approvals["reject_ids"])
    results = [(s, *scout(s, library, banned)) for s in scenes]  # every scene, never stops early

    # pick one clip per scene without reuse; scenes with fewest options choose first
    chosen, used = {}, set()
    for s, _, usable, _, _ in sorted(results, key=lambda r: len(r[2])):
        pick = next((c for c in usable if c["id"] not in used), None)
        if pick:
            chosen[s["id"]] = pick
            used.add(pick["id"])

    for s, _, usable, _, _ in results:  # remember screened clips
        for c in usable:
            old = library.get(c["id"], {})
            entry = {k: v for k, v in c.items() if k not in ("thumb", "description", "keywords", "href", "score", "level", "query")}
            entry["scenes"] = sorted(set(old.get("scenes", [])) | {s["id"]})
            entry["first_seen"] = old.get("first_seen", NOW)
            if old.get("state") == "approved":
                entry.update({k: old[k] for k in ("state", "approved_by", "approved_at", "sha256")})
            library[c["id"]] = entry
    for cid in approvals["approve_ids"]:  # only a named person can approve
        c = library.get(cid)
        if c and approvals["approved_by"].strip() and cid not in banned and c["state"] != "approved":
            try:
                c.update(sha256=sha256(c), state="approved", approved_by=approvals["approved_by"], approved_at=NOW)
            except Exception as e:
                errors.append(f"approval failed for {cid}: {type(e).__name__}")
        elif not c:
            errors.append(f"approval: unknown id {cid}")
    for cid in banned & set(library):
        library[cid]["state"] = "rejected"
    for c in chosen.values():
        c["state"] = library[c["id"]]["state"]

    covered = len(chosen)
    md = [f"# Footage scout report", f"{NOW} UTC. Scenes with a candidate: **{covered}/{len(scenes)}**. "
          f"Approved: {sum(c['state'] == 'approved' for c in chosen.values())}. Nothing was rendered or published.", ""]
    page = ["<meta charset=utf-8><title>Scout report</title><body style='font-family:sans-serif'>", f"<h1>{covered}/{len(scenes)} scenes covered</h1>"]
    for s, need, usable, rejected, probes in results:
        pick = chosen.get(s["id"])
        head = f"Scene {s['id']}: {s['text']}"
        md += [f"## {head}", f"Need {need:.1f}s. Usable: {len(usable)}. Rejected: {len(rejected)}. Files probed: {probes}."]
        page.append(f"<h2>{escape(head)}</h2>")
        if pick:
            md.append(f"**Selected** `{pick['id']}` [{pick['state']}] [{pick['title'][:80]}]({pick['page']}), "
                      f"{pick['width']}x{pick['height']}, {pick['duration']:.0f}s, {pick['licence']}, "
                      f"credit: {pick['creator'][:50]}, match: {pick['level']}. {pick.get('note', '')}")
        else:
            alt = s["alternative"]
            md += ["**NO SUITABLE FOOTAGE.**", f"Alternative narration: \"{alt['text']}\"",
                   f"Search strategy: try \"{alt['search']}\", or add your own cleared clip. Do not substitute unrelated footage."]
        for c in usable:
            thumb = f"<img src='{c['thumb']}'><br>" if c.get("thumb") else ""
            page.append(f"<figure style='display:inline-block;width:360px;vertical-align:top'>{thumb}"
                        f"<b>{escape(c['id'])}</b> {'(selected)' if c is pick else ''}<br>"
                        f"<a href='{escape(c['page'])}'>{escape(c['title'][:80])}</a><br>{escape(c['licence'])}; "
                        f"{escape(c.get('note', ''))}</figure>")
        reasons = {}
        for c in rejected:
            key = c["reason"].split(":")[0]
            reasons[key] = reasons.get(key, 0) + 1
        if reasons:
            md.append("Rejections: " + "; ".join(f"{k} ({v})" for k, v in sorted(reasons.items(), key=lambda x: -x[1])))
        md.append("")
    md += ["## Search and download errors", *(f"- {e}" for e in errors[:40])] if errors else ["No search errors."]
    (OUT / "scout_report.md").write_text("\n".join(md) + "\n", "utf-8")
    (OUT / "scout_report.html").write_text("\n".join(page), "utf-8")
    (OUT / "scout_report.json").write_text(json.dumps({"generated": NOW, "errors": errors, "scenes": [
        {"scene": s["id"], "selected": chosen.get(s["id"], {}).get("id"), "usable": u, "rejected": r}
        for s, _, u, r, _ in results]}, indent=2), "utf-8")
    (OUT / "library.json").write_text(json.dumps(library, indent=2), "utf-8")
    print("\n".join(md))
    if not any(r[2] or r[3] for r in results) and errors:
        raise SystemExit("ERROR: no source could be searched; see errors above.")


if __name__ == "__main__":
    main()
