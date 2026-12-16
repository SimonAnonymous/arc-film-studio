#!/usr/bin/env python3
"""Arc Film Studio • local shot planning, rendering and inspection."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

from plan import compile_plan, require, write_plan


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for command, help_text in [
        ("plan", "write frame plan, prompts, coverage CSV and SRT without rendering"),
        ("render", "plan, render and verify an H.264/AAC film"),
        ("check", "check a previously exported MP4 against its timeline"),
    ]:
        part = sub.add_parser(command, help=help_text)
        if command == "check":
            part.add_argument("video", type=Path)
            part.add_argument("timeline", type=Path)
        else:
            part.add_argument("brief", type=Path)
        part.add_argument("--out", type=Path, required=True, help="new or empty output directory")
        if command == "render":
            part.add_argument("--width", type=int, default=960, help="16:9 width, multiple of 32")
            part.add_argument("--font", type=Path, help="path to TTF, TTC or OTF")
            part.add_argument("--font-index", type=int)
            part.add_argument("--no-text", action="store_true", help="keep SRT but skip burned-in titles")
    return parser.parse_args()


def main():
    args = cli()
    if args.action != "plan":
        for cmd in ("ffmpeg", "ffprobe"):
            require(shutil.which(cmd), f"Missing {cmd} on PATH")
        from verify import verify
    if args.action != "check":
        plan = compile_plan(json.loads(args.brief.read_text(encoding="utf-8-sig")))
        print(f"{plan['title']} | {len(plan['shots'])} shots | {plan['frames']} frames at {plan['fps']} fps")
        for note in plan["warnings"]:
            print("Review:", note)
    else:
        plan = json.loads(args.timeline.read_text(encoding="utf-8"))
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    require(not any(out.iterdir()), "Output directory is not empty. Use a new one.")
    if args.action != "check":
        write_plan(plan, out)
    if args.action == "plan":
        return 0
    if args.action == "render":
        from render import encode
        encode(plan, args.brief.resolve().parent, out, args.width, args.font,
               args.font_index, args.no_text)
        video = out / "film.mp4"
    else:
        video = args.video.resolve(strict=True)
    report = verify(video, plan, out)
    print("Encoded structure:", "PASS" if report["passed"] else "FAIL")
    for note in report["errors"] + report["warnings"]:
        print("Review:", note)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, ImportError, subprocess.SubprocessError) as e:
        print(f"Arc Film Studio: {e}", file=sys.stderr)
        sys.exit(2)
