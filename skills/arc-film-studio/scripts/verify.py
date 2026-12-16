"""Inspect an encoded film. Timing and stream errors fail QA, image heuristics never do."""
import json
import math
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _probe(video, *options):
    cmd = ["ffprobe", "-v", "error", *options, "-of", "json", str(video)]
    return json.loads(subprocess.check_output(cmd))


def _timing(video, fps, expected, errors):
    fields = ("stream=codec_type,codec_name,width,height,avg_frame_rate,time_base,"
              "start_time,duration,channels,sample_rate:stream_disposition=attached_pic")
    meta = _probe(video, "-show_entries", fields + ":format=duration")
    streams = meta["streams"]
    duration = float(meta.get("format", {}).get("duration", 0))
    main = next((s for s in streams if s["codec_type"] == "video"
                 and not s.get("disposition", {}).get("attached_pic")), None)
    if not main:
        raise ValueError("No video stream to inspect")
    if main.get("codec_name") != "h264":
        errors.append("Expected H.264 video")
    rate = main.get("avg_frame_rate", "0/0")
    if rate == "0/0" or Fraction(rate) != fps:
        errors.append(f"Expected {fps} fps, measured {rate}")

    frames = _probe(video, "-select_streams", "V:0", "-show_frames",
                    "-show_entries", "frame=best_effort_timestamp:frame_side_data=")["frames"]
    if len(frames) != expected:
        errors.append(f"Expected {expected} frames, decoded {len(frames)}")
    # Compare each presentation time with i/fps, allowing half a container tick.
    tick = Fraction(main["time_base"])
    mismatches = []
    previous = None
    for i, frame in enumerate(frames):
        pts = frame.get("best_effort_timestamp")
        if (pts is None or (previous is not None and pts <= previous)
                or abs(pts * fps * tick.numerator - i * tick.denominator) * 2 > fps * tick.numerator):
            mismatches.append(i)
        previous = pts
    if mismatches:
        errors.append(f"Off-grid timestamps at {len(mismatches)} frames, first at {mismatches[0]}")
    seconds = expected / fps
    if abs(float(main.get("duration", 0)) - seconds) > max(.001, float(tick)):
        errors.append("Video stream duration differs from plan")

    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    if not audio:
        errors.append("Missing audio track")
    elif "start_time" not in audio or "duration" not in audio:
        errors.append("Unknown audio timing")
    else:
        start, length = float(audio["start_time"]), float(audio["duration"])
        if start > .002 or start + length < seconds - .002:
            errors.append("Audio stream does not span the film (2 ms tolerance)")
    # Allow at most one trailing AAC packet plus MP4 timescale rounding.
    packet = 1024 / max(1, int((audio or {}).get("sample_rate", 48000))) + .002
    if audio and float(audio.get("start_time", 0)) + float(audio.get("duration", 0)) > seconds + packet:
        errors.append("Audio extends past the end of the film")
    if not seconds - .002 <= duration <= seconds + packet:
        errors.append("Container duration differs from plan")
    return main, audio, len(frames), len(mismatches), duration


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow 10.0
        return ImageFont.load_default()


def _board(shots, fps, width, height):
    """Reserve a single contact sheet, with one cell per editorial shot."""
    columns = min(5, math.ceil(math.sqrt(len(shots))))
    rows = math.ceil(len(shots) / columns)
    gap, heading, caption = 12, 48, 32
    canvas = Image.new("RGB", (gap + columns * (width + gap),
                               heading + rows * (height + caption + gap)), "#10161d")
    draw = ImageDraw.Draw(canvas)
    draw.text((gap, 15), "ARC  /  FILM", font=_font(16), fill="#f3e5c4")
    draw.text((canvas.width - gap, 16), f"{len(shots)} SHOTS   {fps} FPS",
              anchor="ra", font=_font(13), fill="#bac9d5")
    number, info = _font(15), _font(13)
    samples = {}
    for i, shot in enumerate(shots):
        x = gap + i % columns * (width + gap)
        y = heading + i // columns * (height + caption + gap)
        start, end = shot["start"], shot["end"]
        samples[(start + end) // 2] = (x, y)
        draw.rectangle((x, y, x + width - 1, y + height + caption - 1), fill="#1f2a35")
        draw.text((x + 9, y + height + 7), f"{i+1:02}", font=number, fill="#ffd08c")
        draw.text((x + width - 9, y + height + 8), f"[{start}, {end})    {(end-start)/fps:.2f}s",
                  font=info, anchor="ra", fill="#e1e6ef")
    return canvas, samples


def _visuals(video, shots, fps, main, target):
    # Stream small RGB frames. Keep just the first and previous images plus scalars.
    width = 288
    height = max(2, round(width * main["height"] / main["width"]))
    board, samples = _board(shots, fps, width, height)
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-map", "0:V:0",
           "-vf", f"scale={width}:{height}:flags=area", "-fps_mode", "passthrough",
           "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    deltas, black = [], []
    previous = first = None
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        while data := proc.stdout.read(width * height * 3):
            if len(data) != width * height * 3:
                raise ValueError("Incomplete RGB frame from FFmpeg")
            index = len(deltas)
            if index in samples:
                board.paste(Image.frombytes("RGB", (width, height), data), samples[index])
            frame = np.frombuffer(data, dtype=np.uint8).astype(np.int16)
            if np.count_nonzero(frame > 12) < .01 * frame.size:
                black.append(index)
            if previous is None:
                first = frame
                deltas.append(0.)
            else:
                deltas.append(float(np.abs(frame - previous).mean()))
            previous = frame
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, cmd)
    if first is None:
        raise ValueError("No decodable frames")
    board.save(target, quality=90, subsampling=0)
    return deltas, black, float(np.abs(first - previous).mean()), [width, height]


def _review(shots, deltas, black, seam, warnings, loop):
    """Use RGB change as a screening signal, never as a motion or edit verdict."""
    rows, weak, quiet = [], [], []
    for i, shot in enumerate(shots):
        a, b = shot["start"], shot["end"]
        # A cut belongs to the incoming shot. Do not count it as motion.
        interior = deltas[a + 1:b]
        cut = deltas[a] if 0 < a < len(deltas) else None
        mean = sum(interior) / len(interior) if interior else None
        if mean is not None and mean < .15:
            quiet.append(i + 1)
        if cut is not None and cut < max(4, 1.5 * (mean or 0)):
            weak.append(i + 1)
        rows.append({"number": i + 1, "id": shot["id"], "start": a, "end": b,
                     "cut_mae": round(cut, 3) if cut is not None else None,
                     "within_mae": round(mean, 3) if mean is not None else None})
    if black:
        warnings.append(f"Near-black frames ({len(black)}), first indices {black[:10]}")
    if weak:
        warnings.append(f"Low-contrast cuts ({len(weak)}), first incoming shots {weak[:10]}")
    if quiet:
        warnings.append(f"Little visible change ({len(quiet)}), first shots {quiet[:10]}")
    if loop and seam > 10:
        warnings.append("Check loop continuity across the last and first frames")
    return rows


def verify(video: Path, plan: dict, report_dir: Path) -> dict:
    """Write qa.json and board.jpg in an existing directory. Shots use [start, end)."""
    video, report_dir = Path(video).resolve(), Path(report_dir)
    fps, expected, shots = plan["fps"], plan["frames"], plan["shots"]
    if fps <= 0 or expected <= 0 or not shots:
        raise ValueError("Expected a nonempty plan with positive fps and frames")
    end = 0
    for shot in shots:
        if shot["start"] != end or shot["end"] <= end:
            raise ValueError("Shot ranges must be contiguous and nonempty")
        end = shot["end"]
    if end != expected:
        raise ValueError("Shot ranges do not cover the planned duration")

    errors, warnings = [], []
    main, audio, count, bad_pts, duration = _timing(video, fps, expected, errors)
    changes, black, seam, size = _visuals(video, shots, fps, main, report_dir / "board.jpg")
    if len(changes) != count:
        errors.append("FFmpeg and ffprobe decoded different frame counts")
    rows = _review(shots, changes, black, seam, warnings, plan.get("loop", True))
    report = {
        "passed": not errors, "errors": errors, "warnings": warnings,
        "frames": count, "expected_frames": expected, "fps": main.get("avg_frame_rate"),
        "container_seconds": duration, "expected_fps": fps, "timestamp_mismatches": bad_pts,
        "video": main, "audio": audio, "shots": rows, "near_black_frames": black,
        "sample_size": size, "loop_mae": round(seam, 3),
        "review": "MAE uses RGB levels 0–255. Check motion, cuts, titles, sound and loop by eye and ear.",
    }
    (report_dir / "qa.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report
