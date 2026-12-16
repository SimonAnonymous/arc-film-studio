"""Title treatment. The full subtitle resolves as one unit, even on flash cuts."""
from functools import lru_cache
from pathlib import Path
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

TONES = {"ink": (25, 24, 25), "ivory": (255, 247, 223)}
RED = (197, 56, 38)


def font_path(path, index):
    if path:
        if not Path(path).is_file():
            raise ValueError("Font not found. Supply --font or render without titles (--no-text).")
        return path, index or 0
    choices = [
        ("/System/Library/Fonts/Supplemental/Songti.ttc", 6),
        ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc", 2),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
        ("C:/Windows/Fonts/simsun.ttc", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", 0),
    ]
    for file, face in choices:
        if Path(file).is_file():
            return file, face if index is None else index
    raise ValueError("Supply --font with a local font or use --no-text.")


@lru_cache(maxsize=64)
def face(path, index, size):
    return ImageFont.truetype(str(path), size, index=index)


def supported(titles, path, index):
    font = face(path, index, 40)
    missing = bytes(font.getmask(chr(0x10ffff)))
    letters = {ch for t in titles for k in ("text", "sub", "seal") for ch in t.get(k, "") if not ch.isspace()}
    absent = [ch for ch in sorted(letters) if bytes(font.getmask(ch)) == missing]
    if absent:
        raise ValueError(f"Font lacks {''.join(absent[:12])}. Choose --font/--font-index or --no-text.")


def ease(x):
    u = min(1., max(0., x))
    return u * u * (3 - 2*u)


class Caption:
    def __init__(self, spec, font, index, width, height, fps, image):
        self.cue, self.fps = spec, fps
        self.x = width // 2
        self.y = round(height*spec["y"])
        color = spec["color"]
        if color == "auto":
            band = image.crop((width//5, self.y-height//16, 4*width//5, self.y+height//16))
            color = "ink" if np.asarray(band.convert("L")).mean() > 142 else "ivory"
        self.rgb = TONES[color]
        self.layers = []
        self.font, self.index = font, index
        size = int(height * spec["size"] * 3)
        has_seal = bool(spec.get("seal"))
        size, span = self.line(spec["text"], size, width*(.73 if has_seal else .84),
                               spec["style"] == "arc", False, spec.get("accent"))
        if has_seal:
            side = max(18, int(size*.79))
            stamp = Image.new("RGBA", (side, side))
            pen = ImageDraw.Draw(stamp)
            pen.rounded_rectangle((0, 0, side-1, side-1), radius=side//9, fill=RED)
            chars = spec["seal"]
            cut = face(font, index, int(side*(.76 if len(chars)==1 else .42)))
            for j, ch in enumerate(chars):
                pen.text((side/2, side*(j+.5)/len(chars)), ch, font=cut, anchor="mm", fill=TONES["ivory"])
            self.layers.append((1., span/2+size*.22, 0, stamp))
        if spec.get("sub"):
            self.line(spec["sub"], max(24, round(size*.34)), width*.85, False, True, None,
                      dy=size*.96)
        self.duration = spec["end"]-spec["start"]
        self.ramp = 0 if (self.duration <= fps*.5 or spec["style"] == "plain") else min(
            max(1, round(.38*fps)), self.duration//3)
        self.static = self.paint(1., 1.)

    def line(self, text, size, max_width, curved, subtitle, accent, dy=0):
        while True:
            ft = face(self.font, self.index, size)
            track = size * (.24 if subtitle else .14)
            advances = [ft.getlength(c) for c in text]
            span = sum(advances) + track*(len(text)-1)
            if span <= 3*max_width:
                break
            size = int(size * .97 * 3*max_width/span)
            if size < 15:
                raise ValueError(f"Shorten title: {text}")
        x = -span/2
        for j, (ch, w) in enumerate(zip(text, advances)):
            cx = x + w/2
            x += w + track
            if ch.isspace():
                continue
            tile = Image.new("RGBA", (int(w+size), 2*size))
            draw = ImageDraw.Draw(tile)
            draw.text((tile.width/2, size), ch, anchor="mm", font=ft,
                      fill=RED if ch == accent else self.rgb)
            if not subtitle and self.cue["style"] != "plain":
                # Stable, lightly porous ink without temporal flicker.
                alpha = np.asarray(tile.getchannel("A"))
                flecks = np.random.default_rng(ord(ch)).random(alpha.shape, dtype=np.float32)
                tile.putalpha(Image.fromarray(np.where(flecks < .035, alpha//3, alpha)))
            drop = min(span*.045, size*.42)*(cx/(span/2))**2 if curved and span else 0
            delay = .15 if subtitle else j / max(len(text)-1, 1)
            self.layers.append((delay, cx-w/2-size*.5, dy+drop, tile))
        return size, span

    def paint(self, p, alpha):
        half_width = math.ceil(max(max(-x, x+im.width) for _, x, _, im in self.layers))
        half_height = math.ceil(max(y+im.height*.7 for _, _, y, im in self.layers))
        plate = Image.new("RGBA", (2*half_width, 2*half_height))
        for delay, x, y, tile in self.layers:
            progress = ease((p-.32*delay)/.68)
            if not progress:
                continue
            if progress < 1 or alpha < 1:
                tile = tile.filter(ImageFilter.GaussianBlur((1-progress)*tile.height*.035))
                tile.putalpha(tile.getchannel("A").point(lambda a: round(a*progress*alpha)))
            plate.alpha_composite(tile, (round(half_width+x),
                                  round(half_height+y-tile.height*.5+(1-progress)*tile.height*.045)))
        return plate.resize((max(1, plate.width//3), max(1, plate.height//3)), Image.Resampling.LANCZOS)

    def apply(self, image, f):
        start = self.cue["start"]
        end = self.cue["end"]
        if self.ramp:
            progress = min(1., (f-start+1)/self.ramp)
            alpha = ease((end-f)/max(1, self.ramp*.60))
        else:
            progress = alpha = 1.
        overlay = self.static if progress == alpha == 1 else self.paint(progress, alpha)
        image.paste(overlay, (self.x-overlay.width//2, self.y-overlay.height//2), overlay)
