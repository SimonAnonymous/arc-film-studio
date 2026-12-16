"""Stream local sources to a single H.264 encoder. No network services."""
from pathlib import Path
import subprocess as sp
import tempfile
from contextlib import closing

import numpy as np
from PIL import Image, ImageOps

from plan import require
from titles import Caption, font_path, supported


def media(root, name):
    path = (root / name).resolve()
    require(path.is_relative_to(root) and path.is_file(), f"Missing or outside project: {name}")
    return path


def video_frames(path, shot, fps, w, h):
    start, n = shot["first_frame"], shot["frames"]
    filters = (f"fps={fps},trim=start_frame={start}:end_frame={start+n},"
               f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}")
    args = ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-f", "mov",
            "-i", str(path), "-map", "0:V:0", "-an", "-vf", filters, "-fps_mode", "passthrough",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    with sp.Popen(args, stdout=sp.PIPE) as proc:
        try:
            for i in range(n):
                data = proc.stdout.read(w*h*3)
                require(len(data) == w*h*3,
                        f"{path.name}: need [{start},{start+n}) at {fps} fps, read only {i} frames")
                yield Image.frombytes("RGB", (w,h), data)
        finally:
            proc.stdout.close()
    if proc.returncode:
        raise sp.CalledProcessError(proc.returncode, args)


def frames(plan, i, root, w, h):
    shot = plan["shots"][i]
    source = plan["scenes"][shot["id"]]
    fps, n = plan["fps"], shot["frames"]
    if source["kind"] == "video":
        yield from video_frames(media(root, source["asset"]), shot, fps, w, h)
        return
    if source["kind"] == "study":
        from light_study import frame
        for k in range(n):
            yield Image.fromarray(frame(source["study"], (k+shot["phase"])/fps, w, h))
        return

    with Image.open(media(root, source["asset"])) as raw:
        image = ImageOps.exif_transpose(raw).convert("RGB")
    y = plan["target_y"]
    crest = source.get("crest", y)
    # Tangency point stays steady as we push in, even if the source is taller.
    iw, ih = image.size
    base = max(w/iw, h*y/(ih*crest), h*(1-y)/(ih*(1-crest)))
    for k in range(n):
        # Ease through phase zero across both ends of a repeating still.
        phase = (k+shot["phase"])/fps
        z = base*(1.022 + .022*np.tanh(phase/1.8))
        left, top = (iw-w/z)*.5, ih*crest-h*y/z
        yield image.resize((w,h), Image.Resampling.LANCZOS, box=(left, top, left+w/z, top+h/z))


def soundtrack(plan, root, tmp):
    if "music" not in plan:
        from score import compose
        path = tmp / "score.wav"
        compose(plan, path)
        return path
    path = media(root, plan["music"])
    seconds = float(sp.check_output(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                    "-select_streams", "a:0", "-show_entries", "stream=duration",
                    "-of", "csv=p=0", str(path)]))
    require(seconds+.001 >= plan["frames"]/plan["fps"], "Music does not cover the timeline")
    return path


def encode(plan, root: Path, out: Path, width, font=None, font_index=None, no_text=False):
    require(width % 32 == 0 and 320 <= width <= 3840,
            "Choose width divisible by 32 in [320,3840] for even 16:9 output")
    h = width*9//16
    fps = plan["fps"]
    cues = [] if no_text else plan["titles"]
    if cues:
        font, font_index = font_path(font, font_index)
        supported(cues, font, font_index)
    for scene in plan["scenes"].values():
        if "asset" in scene:
            media(root, scene["asset"])
    with tempfile.TemporaryDirectory(dir=out) as work:
        tmp = Path(work)
        music = soundtrack(plan, root, tmp)
        movie = tmp / "film.mp4"
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo", "-s", f"{width}x{h}",
               "-pix_fmt", "rgb24", "-framerate", str(fps), "-i", "pipe:0",
               "-protocol_whitelist", "file", "-i", str(music), "-map", "0:v:0", "-map", "1:a:0",
               "-map_metadata", "-1", "-c:v", "libx264", "-preset", "fast", "-crf", "16",
               "-vf", "scale=out_color_matrix=bt709,format=yuv420p", "-colorspace", "bt709",
               "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "aac", "-b:a", "192k",
               "-ar", "48000", "-ac", "2", "-t", f"{plan['frames']/fps:.9f}", "-movflags", "+faststart",
               str(movie)]
        current = 0
        with sp.Popen(cmd, stdin=sp.PIPE) as proc:
            for i, shot in enumerate(plan["shots"]):
                print(f"{i+1:03}  {shot['id']}   [{shot['start']},{shot['end']})", flush=True)
                overlay = None
                with closing(frames(plan, i, root, width, h)) as stream:
                    for f, image in enumerate(stream, shot["start"]):
                        if plan.get("grain"):
                            # Apply monochromatic film grain before laying down type.
                            rng = np.random.default_rng(f)
                            noise = rng.standard_normal((h, width), dtype=np.float32) * plan["grain"]
                            rgb = np.asarray(image).astype(np.int16)
                            rgb += np.rint(noise[..., None]).astype(np.int16)
                            image = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
                        if current < len(cues) and f >= cues[current]["end"]:
                            current += 1
                            overlay = None
                        if current < len(cues) and f >= cues[current]["start"]:
                            if overlay is None:
                                overlay = Caption(cues[current], font, font_index, width, h, fps, image)
                            overlay.apply(image, f)
                        proc.stdin.write(image.tobytes())
        if proc.returncode:
            raise sp.CalledProcessError(proc.returncode, cmd)
        movie.rename(out / "film.mp4")
