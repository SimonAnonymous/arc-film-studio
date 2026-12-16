"""Compile a shot list into an exact, half-open frame schedule. No media I/O."""
from collections import Counter
from fractions import Fraction
import csv
import json
import math
from pathlib import Path
import re


MOTIFS = ("dawn", "tide", "copper", "glass", "dunes", "eclipse")
MOVIES = {".mov", ".mp4", ".m4v"}
IMAGES = {".png", ".jpg", ".jpeg", ".webp"}


def require(test, message):
    if not test:
        raise ValueError(message)


def clean(value, name):
    require(isinstance(value, str) and value.strip() and value.isprintable(),
            f"{name} needs one line of text")
    return value.strip()


def ident(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", value),
            f"Invalid ID {value!r}. Use ASCII letters, digits, _ or -")
    return value


def integer(value, name, minimum=1):
    require(type(value) is int and value >= minimum, f"{name} needs an integer >= {minimum}")
    return value


def number(value, name, low, high):
    require(type(value) in (int, float) and math.isfinite(value) and low <= value <= high,
            f"{name} must be in [{low}, {high}]")
    return value


def local_path(value, extensions):
    name = clean(value, "asset path")
    p = Path(name)
    require(not p.is_absolute() and not p.drive and ".." not in p.parts
            and "\\" not in name and ":" not in name and p.suffix.lower() in extensions,
            f"Use a relative local path in the project: {name}")
    return p.as_posix()


def allocate(rows, total):
    """Reserve fixed holds, then apportion spare frames by largest remainder."""
    lengths = []
    weights = {}
    for i, row in enumerate(rows):
        if "frames" in row:
            require("weight" not in row, f"Shot {i+1}: choose frames or weight")
            lengths.append(integer(row["frames"], "frames"))
        else:
            lengths.append(1)
            weights[i] = Fraction(str(number(row.get("weight", 1), "weight", 0.0001, 1e6)))
    left = total - sum(lengths)
    require(left >= 0, f"Need at least {sum(lengths)} frames, only {total} available")
    require(weights or left == 0, f"Fixed shots leave {left} unassigned frames")
    if weights:
        scale = left / sum(weights.values())
        quotas = {k: v * scale for k, v in weights.items()}
        for k, q in quotas.items():
            lengths[k] += int(q)
        order = sorted(quotas, key=lambda k: -(quotas[k] % 1))
        for k in order[:total - sum(lengths)]:
            lengths[k] += 1
    return lengths


def records(raw, name):
    require(isinstance(raw, list) and all(isinstance(r, dict) for r in raw),
            f"{name} needs a list of objects")
    return raw


def parse_scenes(raw, units):
    scenes = {}
    files = set()
    for row in records(raw, "scenes"):
        key = ident(row.get("id"))
        require(key not in scenes, f"Duplicate scene {key}")
        s = {"id": key}
        for field in ("subject", "edge", "action", "source"):
            s[field] = clean(row.get(field), f"{key}.{field}")
        for field in ("light", "material", "label", "sub", "unit", "detail_en"):
            if field in row:
                s[field] = clean(row[field], f"{key}.{field}")
        if "unit" in s:
            require(s["unit"] in units, f"{key}: unknown unit {s['unit']}")
        require(("asset" in row) != ("study" in row), f"{key}: provide asset or study")
        if "study" in row:
            require(row["study"] in MOTIFS, f"{key}: unknown study")
            s.update(kind="study", study=row["study"])
        else:
            name = local_path(row["asset"], MOVIES | IMAGES)
            require(name not in files, f"Repeated file {name}. Use one continuous bookend.")
            files.add(name)
            s.update(kind="video" if Path(name).suffix.lower() in MOVIES else "still", asset=name)
        if "offset_frames" in row:
            require(s["kind"] == "video", f"{key}: offset_frames needs a video")
            s["offset_frames"] = integer(row["offset_frames"], "offset_frames", 0)
        if "crest" in row:
            s["crest"] = number(row["crest"], "crest", .15, .85)
        scenes[key] = s
    require(scenes, "Need at least one scene")
    return scenes


def parse_cues(raw, total):
    result = []
    for cue in records(raw, "titles"):
        a = integer(cue.get("start"), "start", 0)
        b = integer(cue.get("end"), "end")
        require(a < b <= total and (not result or result[-1]["end"] <= a),
                "Titles must be ordered, in bounds and non-overlapping")
        c = dict(start=a, end=b, text=clean(cue.get("text"), "title text"),
                 style=cue.get("style", "ink"), color=cue.get("color", "auto"),
                 size=number(cue.get("size", .082), "size", .035, .16),
                 y=number(cue.get("y", .266), "y", .13, .40))
        require(c["style"] in ("arc", "ink", "plain"), "Unknown title style")
        require(c["color"] in ("ink", "ivory", "auto"), "Unknown title color")
        for field in ("sub", "seal", "accent"):
            if field in cue:
                c[field] = clean(cue[field], field)
        require(len(c.get("seal", "")) <= 2, "Seal allows one or two characters")
        if "accent" in c:
            require(len(c["accent"]) == 1 and c["accent"] in c["text"], "Choose one accent character in text")
        result.append(c)
    return result


def compile_plan(b):
    require(isinstance(b, dict), "Brief must be an object")
    name = clean(b.get("title"), "title")
    fps = integer(b.get("fps", 24), "fps")
    require(fps <= 120, "fps must be <= 120")
    number(b.get("seconds"), "seconds", .1, 3600)
    count = Fraction(str(b["seconds"])) * fps
    require(count.denominator == 1, "seconds × fps must be an integer")
    total = int(count)
    loop = b.get("loop", True)
    require(type(loop) is bool, "loop must be true or false")
    target = number(b.get("target_y", .52), "target_y", .40, .65)
    units = {}
    for u in records(b.get("units", []), "units"):
        key = ident(u.get("id"))
        require(key not in units, f"Duplicate unit {key}")
        units[key] = dict(id=key, name=clean(u.get("name"), "name"),
                          source=clean(u.get("source"), "source"))
    scenes = parse_scenes(b.get("scenes"), units)
    rows = b.get("shots")
    if rows is None:
        rows = [{"scene": k} for k in scenes]
        if loop:
            rows.append(rows[0].copy())
    records(rows, "shots")
    sequence = [ident(r.get("scene")) for r in rows]
    require(sequence and (not loop or sequence[0] == sequence[-1]), "Loop must return to the first scene")
    unique = sequence[:-1] if loop else sequence
    require(set(unique) == set(scenes) and len(unique) == len(scenes),
            "Use every scene once, plus the opening scene once more for a loop")
    lengths = allocate(rows, total)
    shots, labels, warnings = [], [], []
    f = 0
    for i, (key, n) in enumerate(zip(sequence, lengths)):
        s = scenes[key]
        first = s.get("offset_frames", 0)
        if loop and i == 0:
            first += lengths[-1]
        phase = -n if loop and i == len(rows)-1 else 0
        shots.append(dict(id=key, start=f, end=f+n, frames=n, first_frame=first, phase=phase,
                          kind=s["kind"]))
        if "label" in s:
            labels.append(dict(start=f, end=f+n, text=s["label"],
                               **({"sub": s["sub"]} if "sub" in s else {})))
        if s["kind"] == "video" and abs(s.get("crest", target)-target) > .03:
            warnings.append(f"{key}: pre-align video crest to {target:.1%}")
        f += n
    hits = Counter(s.get("unit") for s in scenes.values())
    missing = [k for k in units if not hits[k]]
    require(not missing, f"Uncovered units: {', '.join(missing)}")
    cues = parse_cues(b.get("titles", labels), total)
    for cue in cues:
        if (cue["end"] - cue["start"]) < fps / 2:
            warnings.append(f"Title at frame {cue['start']} lasts under 0.5s. Review reading time.")
    result = dict(schema=1, title=name, fps=fps, frames=total, loop=loop, target_y=target,
                  grain=number(b.get("grain", 0), "grain", 0, 8),
                  scenes=scenes, shots=shots, titles=cues, units=units, warnings=warnings)
    if "music" in b:
        result["music"] = local_path(b["music"], {".wav", ".m4a", ".mp3", ".flac"})
        result["music_credit"] = clean(b.get("music_credit"), "music_credit")
    else:
        result["music_credit"] = "Arc Film Studio / procedural score"
    return result


def stamp(f, fps):
    sec, ms = divmod(round(f * 1000 / fps), 1000)
    return f"{sec//3600:02}:{sec//60%60:02}:{sec%60:02},{ms:03}"


def write_plan(p, out):
    out = Path(out)
    (out / "timeline.json").write_text(json.dumps(p, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    prompts = [f"# {p['title']} · 分镜与生成提示", ""]
    fps, y = p["fps"], p["target_y"]
    with (out / "shots.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["shot", "id", "kind", "start", "end", "frames", "first_frame", "phase"])
        for i, r in enumerate(p["shots"], 1):
            w.writerow([i] + [r[k] for k in ("id", "kind", "start", "end", "frames", "first_frame", "phase")])
            s = p["scenes"][r["id"]]
            prompts += [f"## {i:02} · {s['id']} · {s['subject']}", "",
                        f"成片帧 [{r['start']}, {r['end']})，{r['frames']} 帧，{fps} fps。素材类型 `{s['kind']}`。", ""]
            if s["kind"] == "video":
                start = r["first_frame"]
                prompts += [f"素材 `{s['asset']}` 换算到 {fps} fps 后，取源帧 [{start}, {start+r['frames']})。", ""]
            if p["loop"] and i == len(p["shots"]):
                prompts += ["回用首镜。取连续动作的前一段，让末帧自然接到片头。", ""]
                continue
            if p["loop"] and i == 1:
                prompts += [f"首尾共需 {r['frames'] + p['shots'][-1]['frames']} 帧连续动作。先拍片尾，再接片头。", ""]
            notes = "。".join(s[k] for k in ("subject", "edge", "material", "light") if k in s)
            prompts += [f"画面 · {notes}。16∶9 横构图，弧顶位于画宽中点、距上缘 {y:.1%}。主体自然延伸出左右画缘，上方留出安静背景，避免生成文字。",
                        "", f"动作 · {s['action']}。保持弧线稳定，刚性结构不变形，不引入额外物体或转场。", ""]
            if "detail_en" in s:
                prompts += [f"{s['detail_en']} 16:9, natural convex edge at center, {y:.1%} from the top. "
                            "Keep the title area quiet. One continuous action, no typography or cuts.", ""]
            prompts += [f"素材依据 · {s['source']}", ""]
    (out / "prompts.md").write_text("\n".join(prompts), encoding="utf-8")
    with (out / "coverage.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["unit", "name", "scene_ids", "source"])
        for key, u in p["units"].items():
            ids = " ".join(k for k, s in p["scenes"].items() if s.get("unit") == key)
            row = [key, u["name"], ids, u["source"]]
            w.writerow(["'"+v if v[:1] in "=+-@" else v for v in row])
    lines = []
    for i, c in enumerate(p["titles"], 1):
        lines += [str(i), f"{stamp(c['start'], fps)} --> {stamp(c['end'], fps)}", c["text"]]
        if "sub" in c:
            lines.append(c["sub"])
        lines.append("")
    (out / "titles.srt").write_text("\n".join(lines), encoding="utf-8")
