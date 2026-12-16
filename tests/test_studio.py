"""Offline regression tests for the planner, mixed-media export and review."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SKILL = Path(__file__).resolve().parents[1] / "skills" / "arc-film-studio"
sys.path.insert(0, str(SKILL / "scripts"))
from plan import allocate, compile_plan, stamp, write_plan


def example(name):
    return json.loads((SKILL / "examples" / (name + ".json")).read_text(encoding="utf-8"))


class PlanTests(unittest.TestCase):
    def test_examples(self):
        for name, size, count in [("harbor", 502, 38), ("road", 384, 7), ("light", 384, 7)]:
            with self.subTest(name=name):
                p = compile_plan(example(name))
                self.assertEqual((p["frames"], len(p["shots"])), (size, count))
                starts = [s["start"] for s in p["shots"]]
                ends = [s["end"] for s in p["shots"]]
                self.assertEqual([0] + ends, starts + [size])
                with TemporaryDirectory() as d:
                    write_plan(p, d)
                    self.assertEqual(p, json.loads((Path(d) / "timeline.json").read_text(encoding="utf-8")))

    def test_coverage(self):
        b = example("harbor")
        b["units"].append(dict(id="extra", name="test", source="test"))
        with self.assertRaisesRegex(ValueError, "Uncovered"):
            compile_plan(b)

    def test_rounding(self):
        self.assertEqual(allocate([{"frames": 5}, {"weight": 2}, {"weight": 1}], 17), [5, 8, 4])
        self.assertEqual(stamp(502, 25), "00:00:20,080")
        with self.assertRaises(ValueError):
            allocate([{"frames": 5}, {}], 5)
        b = example("road")
        b["seconds"] = 16.01
        with self.assertRaisesRegex(ValueError, "integer"):
            compile_plan(b)

    def test_bookend(self):
        b = example("road")
        b["scenes"][0]["offset_frames"] = 7
        shots = compile_plan(b)["shots"]
        self.assertEqual(shots[-1]["first_frame"], 7)
        self.assertEqual(shots[0]["first_frame"], 67)
        self.assertEqual(shots[4]["frames"], 96)
        b["shots"][-1]["scene"] = "turn"
        with self.assertRaises(ValueError):
            compile_plan(b)

    def test_source_slices(self):
        b = example("road")
        b["scenes"][0]["offset_frames"] = 7
        with TemporaryDirectory() as d:
            write_plan(compile_plan(b), d)
            cues = (Path(d) / "prompts.md").read_text(encoding="utf-8")
            for part in ("成片帧 [324, 384)", "源帧 [7, 67)", "源帧 [67, 115)"):
                self.assertIn(part, cues)

    def test_timing_and_input_paths(self):
        for path in ("../outside.mp4", "https://example.org/file.mp4", "/tmp/x.mov"):
            b = example("road")
            b["scenes"][0]["asset"] = path
            with self.assertRaises(ValueError):
                compile_plan(b)
        b = example("light")
        b["titles"][1]["start"] = 16
        with self.assertRaisesRegex(ValueError, "overlapping"):
            compile_plan(b)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class MediaTests(unittest.TestCase):
    def cli(self, *args, status=0):
        result = subprocess.run([sys.executable, str(SKILL/"scripts"/"arc.py"), *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stdout+result.stderr)
        return result

    def test_mixed_sources(self):
        from PIL import Image
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # First half red, second half blue. At 24 fps, put frames 0..11 at
            # the end and 12..23 at the start. The source itself runs at 30 fps.
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=320x180:r=30:d=0.5",
                            "-f", "lavfi", "-i", "color=blue:s=320x180:r=30:d=0.5",
                            "-filter_complex", "concat=n=2:v=1:a=0", "-c:v", "libx264", str(root/"loop.mp4")],
                           check=True)
            Image.new("RGB", (450, 320), "green").save(root / "still.png")
            b = {"title":"Mix", "seconds":2, "fps":24, "loop":True,
                 "scenes":[dict(id="a", subject="test", edge="rim", action="pass", source="test", asset="loop.mp4"),
                           dict(id="b", subject="test", edge="hill", action="push", source="test", asset="still.png", crest=.4)],
                 "shots":[dict(scene="a", frames=12), dict(scene="b"), dict(scene="a", frames=12)]}
            brief = root / "brief.json"
            brief.write_text(json.dumps(b))
            out = root / "mix"
            self.cli("render", brief, "--width", "320", "--out", out)
            self.assertTrue(json.loads((out/"qa.json").read_text())["passed"])
            pixels = subprocess.check_output(["ffmpeg","-v","error","-i", str(out/"film.mp4"),
                                              "-vf","scale=1:1","-pix_fmt","rgb24","-f","rawvideo","-"])
            for f, color in ((0,2), (11,2), (12,1), (35,1), (36,0), (47,0)):
                rgb = pixels[f*3:f*3+3]
                self.assertEqual(rgb.index(max(rgb)), color)
            self.cli("check", out/"film.mp4", out/"timeline.json", "--out", root/"check")
            self.cli("render", brief, "--width", "320", "--out", out, status=2)
            b["scenes"][0]["offset_frames"] = 4
            brief.write_text(json.dumps(b))
            self.cli("render", brief, "--width", "320", "--out", root/"short", status=2)
            self.assertFalse((root/"short"/"film.mp4").exists())

    def test_reject_extra_audio(self):
        with TemporaryDirectory() as d:
            out = Path(d)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=1",
                            "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:v", "libx264",
                            "-c:a", "aac", str(out/"extra.mp4")], check=True)
            plan = dict(fps=25, frames=25, shots=[dict(id="a", start=0, end=25)])
            (out/"plan.json").write_text(json.dumps(plan))
            self.cli("check", out/"extra.mp4", out/"plan.json", "--out", out/"report", status=1)
            errors = json.loads((out/"report/qa.json").read_text())["errors"]
            self.assertTrue(any("extends" in msg for msg in errors))

    def test_short_study(self):
        with TemporaryDirectory() as tmp:
            b = example("light")
            b.update(seconds=1, titles=[], shots=None)
            brief = Path(tmp) / "brief.json"
            brief.write_text(json.dumps(b))
            out = Path(tmp)/"film"
            self.cli("render", brief, "--out", out, "--width", "320")
            report = json.loads((out/"qa.json").read_text())
            self.assertTrue(report["passed"])
            self.assertEqual(report["frames"], 24)


if __name__ == "__main__":
    unittest.main()
