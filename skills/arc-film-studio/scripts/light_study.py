"""Six original, deterministic light studies for the built-in sample.

Coordinates are in picture heights. The circular silhouette is shared, while
the surface, atmosphere and time-dependent illumination are different for
each shot. Everything is computed locally, including texture and particles.
"""

from functools import lru_cache

import numpy as np
from PIL import Image


def _unit(x):
    return np.clip(x, 0, 1)


def _smooth(x):
    x = _unit(x)
    return x * x * (3 - 2 * x)


def _bell(x):
    return np.exp(-(x * x))


def _mix(a, b, weight):
    a, b = np.asarray(a, np.float32), np.asarray(b, np.float32)
    return a + (b - a) * weight[..., None]


def _light(image, color, gain):
    for channel, amount in enumerate(color):
        image[..., channel] += amount * gain


def _resize(field, w, h):
    return np.asarray(Image.fromarray(field).resize((w, h), Image.Resampling.BICUBIC))


def _sample(field, u, v):
    """Bilinear interpolation on a torus, so moving fields never run out."""
    h, w = field.shape
    u = np.remainder(u * w, w)
    v = np.remainder(v * h, h)
    i, j = u.astype(np.int32), v.astype(np.int32)
    x, y = u - i.astype(np.float32), v - j.astype(np.float32)
    i, j = i % w, j % h
    r, b = (i + 1) % w, (j + 1) % h
    top = field[j, i] * (1 - x) + field[j, r] * x
    return top + y * (field[b, i] * (1 - x) + field[b, r] * x - top)


class _Studio:
    def __init__(self, w, h, seed):
        self.w, self.h = w, h
        self.rng = np.random.default_rng(seed)
        self.x = ((np.arange(w, dtype=np.float32) + 0.5) / w - 0.5)[None, :] * 16 / 9
        self.y = ((np.arange(h, dtype=np.float32) + 0.5) / h)[:, None]
        self.crest = 2.68 - np.sqrt(2.16**2 - self.x**2)
        self.depth = self.y - self.crest

    def noise(self, nx, ny, octaves=1, decay=0.58):
        out = np.zeros((self.h, self.w), np.float32)
        for k in range(octaves):
            grid = self.rng.standard_normal(
                (min(ny << k, self.h), min(nx << k, self.w)), dtype=np.float32
            )
            out += _resize(grid, self.w, self.h) * decay**k
            if grid.shape == out.shape:
                break
        return out

    def inside(self, d):
        return _smooth(0.5 + self.h * d)

    def stars(self, image):
        count = max(1, int(self.w * 0.4))
        x = self.rng.integers(0, self.w, count)
        y = self.rng.integers(0, max(1, self.h // 2), count)
        light = self.rng.pareto(2.5, size=count).clip(0, 5) * 42
        image[y, x] += light[:, None] * np.array([0.78, 0.88, 1.0])


def _dawn(s):
    x, y, d = s.x, s.y, s.depth
    # Project a turbulent cloud deck more tightly as the view approaches the limb.
    height = np.sqrt(np.maximum(d, 0))
    u = 0.5 + x * 0.50
    v = 0.12 + 1.09 * height
    curl = _sample(s.noise(8, 10, 5), u, v)
    vapor = _sample(s.noise(12, 24, 7, 0.71), u + 0.062 * curl, v + 0.043 * curl)
    cloud = _smooth(0.18 + vapor * 0.48 + curl * 0.24)
    terrain = _smooth(0.32 + curl * 0.44 - 0.1 * vapor)
    sea = _mix((12, 54, 92), (42, 76, 83), terrain)
    surface = _mix(sea, (208, 219, 218), cloud)
    surface *= (0.055 + 0.91 * np.exp(-height * 6.5))[..., None]
    sky = _mix((2, 5, 14), (12, 42, 100), np.exp(-np.abs(d) * 8))
    s.stars(sky)
    base = _mix(sky, surface, s.inside(d))
    _light(base, (18, 80, 152), _bell(d / 0.045))
    _light(base, (95, 147, 164), _bell((d + 0.002) / 0.009))
    center = _bell(x / 0.55)
    _light(base, (195, 82, -38), center * _bell(d / 0.036))
    sheen = (1.2 - cloud) * np.exp(-height * 5) * s.inside(d)
    _light(base, (65, 33, 25), cloud * center * np.exp(-height * 9) * s.inside(d))
    horizon = s.inside(-d + 0.002)

    def paint(t):
        # Signed time passes continuously through zero on the loop splice.
        q = np.tanh(t * 0.37).item()
        dx = x - 0.094 * q
        dy = y - 0.53 + 0.053 * q
        r = np.hypot(dx, dy)
        im = base.copy()
        gain = 1.0 + 0.6 * q
        _light(im, (253, 94, 22), gain * np.exp(-r * 8.2))
        _light(im, (248, 173, 91), gain * _bell(r / 0.075))
        _light(im, (255, 237, 180), _smooth((0.034 - r) * s.h + 0.5) * horizon)
        _light(im, (240, 125, 58), gain * _bell(dx / 0.132) * sheen)
        _light(im, (160, 88, 49), gain * _bell(dy / 0.0024) * _bell(dx / 0.42))
        return im

    return paint


def _copper(s):
    x, y, d = s.x, s.y, s.depth
    # A turned metal surface. Machine marks follow the radius of the piece.
    roughness = s.noise(105, 240, 4)
    wear = s.noise(17, 27, 6, 0.72)
    contour = d + x * x * np.minimum(d, 0.0) * 0.11 + 0.00054 * wear
    phase = contour * 1320 + 1.8 * np.sin(103 * contour)
    grooves = 0.52 + 0.3 * np.cos(phase) + 0.18 * np.cos(phase * 0.37)
    # Wider steps, alternating chamfers and polished bevels.
    steps = contour * 69 + 0.62 * np.sin(contour * 48)
    relief = np.sin(steps)
    bevel = _bell((relief - 0.69) / 0.19)
    finish = _unit(0.55 + 0.12 * wear + 0.09 * roughness + 0.22 * (grooves - 0.5))
    copper = _mix((70, 16, 11), (221, 95, 46), finish)
    copper *= (0.58 + 0.32 * relief + 0.31 * grooves)[..., None]
    _light(copper, (83, 40, 16), bevel * finish)
    sky = _mix((32, 5, 12), (145, 26, 12), _bell((x + 0.69) / 0.94) * _bell(d / 0.42))
    base = _mix(sky, copper, s.inside(d))
    _light(base, (255, 158, 70), _bell(d / 0.005))
    graze = _bell((d - 0.006) / 0.016)
    amount = s.inside(d) * (0.28 + finish + grooves * 0.24) * (0.85 + 0.3 * relief)
    tangent = x + 0.27 * d + 0.058 * relief + 0.006 * wear + 0.005 * roughness

    def paint(t):
        lamp = 0.65 * np.tanh((t - 0.8) * 1.45).item()
        ds = tangent - lamp
        im = base.copy()
        reflection = _bell(ds / 0.35) * amount
        _light(im, (184, 82, 25), reflection)
        _light(im, (98, 128, 105), _bell(ds / 0.098) * amount * (0.46 + bevel))
        _light(im, (195, 135, 76), graze * _bell((x - lamp) / 0.27))
        _light(im, (61, 27, 12), _bell((ds + 0.65) / 0.10) * amount)
        return im

    return paint


def _glass(s):
    x, y, d = s.x, s.y, s.depth
    # Vortices carry a dye field. Wavelengths separate in a thin curved film.
    u = x.copy()
    v = d * 1.25
    for cx, cy, radius, spin in (
        (-0.50, 0.18, 0.25, 3.3), (0.33, 0.26, 0.32, -3.8),
        (-0.03, 0.33, 0.18, -2.9), (0.68, 0.11, 0.12, 2.7),
    ):
        dx, dy = u - cx, v - cy
        theta = spin * np.exp(-(dx * dx + dy * dy) / radius**2)
        a, b = np.cos(theta), np.sin(theta)
        u, v = cx + a * dx - b * dy, cy + b * dx + a * dy
    du = _sample(s.noise(6, 7, 4, 0.42), u * 0.43 + 0.5, v + 0.14)
    flow = _sample(s.noise(8, 8, 5, 0.37), u * 0.40 + 0.5 + du * 0.06, v + 0.24)
    thickness = 22 * v + 2.35 * du + 2.08 * flow + 3 * u
    speed = 1.16 + 0.55 * np.sin(5 * u + du * 0.24)
    shade = s.inside(d) * (0.73 + 0.14 * np.sin(12 * d + 2.2 * u) + 0.08 * flow)
    sky = _mix((14, 13, 46), (95, 70, 147), _bell((x - 0.51) / 0.99) * _bell(d / 0.50))
    base = _mix(sky, (19, 20, 60), s.inside(d))
    _light(base, (88, 117, 179), _bell(d / 0.018))
    _light(base, (172, 193, 167), _bell(d / 0.004))
    _light(base, (96, 122, 120), _bell((d - 0.026 - 0.01 * x) / 0.006) * _bell((x + 0.42) / 0.52))
    ridges = _bell(np.sin(thickness * 0.64) / 0.16) * shade
    # White studio lights reflected in a curved, glossy edge.
    softbox = _smooth((0.48 - (x + 0.15)**2) * 21)
    _light(base, (168, 174, 182), _bell((d - 0.053 + x * 0.05) / 0.013) * softbox)
    _light(base, (61, 78, 93), _bell(d / 0.07) * _bell((x - 0.62) / 0.26))
    _light(base, (50, 32, 45), _unit(0.60 + 0.31 * flow) * shade)

    def paint(t):
        p = thickness + speed * t
        im = base.copy()
        for i, (rate, level, bias) in enumerate(((0.95, 157, 0.0), (1.12, 149, 2.2), (1.30, 170, 3.9))):
            phase = p * rate + bias
            im[..., i] += level * shade * (0.5 + 0.5 * np.sin(phase))
        _light(im, (125, 143, 160), ridges * _bell((x - 0.55 * np.sin(t - 0.8)) / 0.50))
        return im

    return paint


def _bubbles(s):
    particles = []
    for i in range(65):
        size = 0.0015 + 0.029 * s.rng.random() ** 5
        if i < 4:
            size = 0.040 + 0.013 * i
        radius = max(1, int(size * s.h))
        axis = np.arange(-radius, radius + 1, dtype=np.float32) / radius
        a, b = axis[None, :], axis[:, None]
        r = np.hypot(a, b)
        spec = _bell((a + 0.36) / 0.33) * _bell((b + 0.68) / 0.115)
        edge = _bell((r - 0.937) / 0.066)
        rim = _bell((r - 0.74) / 0.14) * _unit(b + 0.18)
        lum = 0.51 * edge + 0.65 * rim + spec - 0.21 * _smooth((1 - r) * 5)
        sprite = lum[..., None] * np.array((149, 204, 213), np.float32)
        sx, sy = s.rng.uniform(0.05, 0.95), s.rng.uniform(0.79, 1.22)
        if i < 4:
            sx, sy = [(0.14, 1.09), (0.45, 0.95), (0.76, 1.01), (0.33, 1.18)][i]
        particles.append((sprite, sx, sy, size))

    def draw(im, t):
        for sprite, sx, sy, size in particles:
            x = sx + (0.003 + size / 10) * np.sin(3 * t + sy * 31)
            y = sy - t * (0.055 + size * 1.15)
            r = sprite.shape[0] // 2
            i, j = int(x * s.w), int(y * s.h)
            if i < r or j < r or i + r >= s.w or j - r >= s.h:
                continue
            gain = _unit((y - s.crest[0, i] - size) * 16)
            k = min(s.h, j + r + 1)
            im[j - r:k, i - r:i + r + 1] += gain * sprite[:k - j + r]

    return draw


def _tide(s):
    x, y, d = s.x, s.y, s.depth
    sky = _mix((2, 26, 40), (25, 105, 111), _bell(d / 0.36))
    _light(sky, (46, 68, 63), _bell((x + 0.56) / 0.47) * _bell(d / 0.25))
    blue = _mix((3, 24, 47), (1, 122, 131), np.exp(-np.maximum(d, 0) * 6.5))
    ray = (x - 0.32) / (1.05 + 1.22 * np.maximum(d, 0))
    shimmery = s.noise(56, 4, 3)
    shine = _sample(shimmery, 0.52 + ray * 0.43, 0.44 + 0.44 * d)
    _light(blue, (14, 34, 31), _smooth(0.41 + shine * 0.33) * np.exp(-np.abs(d) * 5))
    _light(blue, (9, 46, 55), _bell((x + 0.30) / 0.62) * _bell(d / 0.32))
    veil = np.exp(-np.abs(d) * 29)
    specular = _unit(0.15 + s.noise(21, 1, 4))
    # Only the upper few centimetres react strongly to the moving surface.
    bands = s.noise(16, 95, 4, 0.57)
    bubbles = _bubbles(s)

    def paint(t):
        wave = 0.008 * np.sin(22 * x + 4.4 * t) + 0.005 * np.sin(38 * x - 6.2 * t)
        wave += 0.001 * np.cos(131 * x + t * 7)
        depth = d - wave
        im = _mix(sky, blue, s.inside(depth))
        _light(im, (74, 94, 79), _bell(depth / 0.014))
        _light(im, (128, 158, 118), _bell((depth + 0.002) / 0.003))
        _light(im, (64, 80, 64), _bell((depth + 0.016) / 0.003) * _bell((x + 0.17) / 0.37))
        # Two interfering light fields caustically reflect off the underside.
        ph = 92 * depth + 1.6 * bands + t * 3.7
        _light(im, (56, 76, 81), _bell(np.sin(ph) / 0.47) * veil * s.inside(depth))
        _light(im, (38, 59, 45), _bell((np.sin(ray * 51 + 1.8 * t) + 0.62 * shine) / 0.56)
               * np.exp(-np.abs(depth) * 8) * s.inside(depth))
        _light(im, (129, 122, 95), specular * _bell(depth / 0.009))
        _light(im, (74, 108, 83), _bell((depth - 0.046 + 0.61 * wave) / 0.006)
               * _unit(np.sin(17 * x + 3.5 * t) + 0.3))
        bubbles(im, t)
        return im

    return paint


def _dunes(s):
    x, y, d = s.x, s.y, s.depth
    # A sine-edged slip face divides windward ripples from the lee slope.
    sky = _mix((235, 169, 123), (255, 236, 193), _unit(y / 0.68))
    sky = np.broadcast_to(sky, (s.h, s.w, 3)).copy()
    _light(sky, (12, 33, 45), _bell((x + 0.54) / 0.51) * _bell(d / 0.62))
    crest = x + 0.34 * np.sin(9.8 * d) - 0.81 * d + 0.06
    shadow = _smooth(crest / 0.043 + 0.5)
    sand = _mix((255, 174, 71), (99, 36, 34), shadow)
    height = np.maximum(d, 0)
    band = height**0.74 * 279 + 19 * x + 3.2 * np.sin(11 * x + 24 * d)
    band += 0.58 * s.noise(32, 37, 3)
    ripples = np.sin(band) + 0.39 * np.sin(2 * band + 0.38)
    texture = s.noise(s.w, s.h)
    relief = 0.94 + 0.054 * texture + 0.058 * ripples * (1 - 0.59 * shadow)
    sand *= (relief * (0.98 - 0.61 * height + 0.17 * np.sin(x * 7 + 4 * height)))[..., None]
    _light(sand, (122, 76, 49), _bell(crest / 0.017) + _bell(d / 0.008))
    base = _mix(sky, sand, s.inside(d))
    _light(base, (62, 37, 14), _bell((d + 0.01) / 0.02))
    drift = s.noise(8, 133, 4)
    dust = _unit(0.32 + s.noise(88, 365, 3) * 0.38)
    blower = _bell((d + 0.025) / 0.055) + 0.83 * _bell((d - 0.02) / 0.113) * shadow
    # Project a sheet of airborne sand along the crest, including small eddies.
    u = (x + 0.006 * drift) * 0.49
    v = (d + 0.004 * np.sin(6.5 * x) + 0.37) * 1.47
    streaks = s.noise(15, 185, 4)

    def paint(t):
        gust = np.sin(d * 56 - 6 * x + 4.3 * t + 0.15 * drift)
        air = _sample(streaks, u - 0.18 * t, v + gust * 0.009)
        grain = _sample(dust, u - 0.22 * t, v + gust * 0.012)
        sun = -0.34 + 0.045 * np.sin(t * 1.7)
        im = base.copy()
        _light(im, (94, 68, 46), blower * grain * _smooth(air * 0.5 + 0.4))
        _light(im, (41, 29, 16), blower * _unit(0.16 + 0.38 * gust + 0.15 * air))
        _light(im, (47, 24, 8), _bell((x - sun) / 0.52) * _bell(d / 0.22))
        return im

    return paint


def _eclipse(s):
    x, y, d = s.x, s.y, s.depth
    # Radial lines of the corona, projected outwards from the circle centre.
    angle = np.arctan2(x, 2.68 - y)
    warp = s.noise(26, 18, 6, 0.63)
    field = s.noise(270, 4, 3)
    ray = _sample(field, 0.51 + angle + 0.0012 * warp, y * 0.42)
    swirl = s.noise(67, 60, 5, 0.67)
    envelope = np.exp(-np.abs(d) * 5)
    base = _mix((18, 5, 22), (118, 17, 26), envelope)
    s.stars(base)
    _light(base, (125, 34, 20), _smooth(0.49 + ray * 0.37 + warp * 0.12) * envelope)
    _light(base, (144, 40, 28), _bell(d / 0.064))
    disk = _mix((7, 4, 14), (60, 12, 14), _bell(d / 0.048))
    base = _mix(base, disk, s.inside(d))
    _light(base, (227, 186, 94), _bell(d / 0.006))
    _light(base, (143, 111, 76), _bell(d / 0.002))
    heat = _bell(d / 0.056) * s.inside(-d)
    path = 126 * d + 1.42 * swirl + 2.7 * warp

    def paint(t):
        centre = 0.61 * np.tanh(0.48 * (1.72 - t)).item()
        offset = x - centre
        tunnel = y - (2.68 - (2.16**2 - centre**2)**0.5)
        radius = np.hypot(offset, tunnel)
        gain = 0.48 + 0.82 * np.sin(t * 0.87).item() ** 2
        im = base.copy()
        _light(im, (105, 69, 21), heat * _bell(np.sin(path + t * 3.15) / 0.47))
        _light(im, (252, 68, 24), gain * np.exp(-radius * 6.5))
        _light(im, (241, 178, 94), gain * _bell(radius / 0.088))
        _light(im, (248, 229, 170), gain * _bell(radius / 0.032))
        for a, b in ((1, 0), (0.28, 0.96), (-0.63, 0.78)):
            beams = _bell((offset * b - tunnel * a) / 0.0032) * _bell(radius / 0.31)
            _light(im, (157, 81, 38), beams * gain)
        return im

    return paint


_STUDIES = {"dawn": _dawn, "tide": _tide, "copper": _copper,
            "glass": _glass, "dunes": _dunes, "eclipse": _eclipse}


@lru_cache(maxsize=1)
def _scene(motif, width, height):
    if motif not in _STUDIES:
        raise ValueError(f"Unknown light study: {motif}")
    return _STUDIES[motif](_Studio(width, height, 721 + list(_STUDIES).index(motif)))


def frame(motif: str, t: float, width: int, height: int) -> np.ndarray:
    """Return one RGB frame. t is in seconds, with the closing dawn at t < 0."""
    image = _scene(motif, width, height)(t)
    # A soft shoulder keeps bright glints detailed rather than clipping them.
    shoulder = np.maximum(image - 193, 0)
    image = np.minimum(image, 193) + 62 * (1 - np.exp(-shoulder / 62))
    return np.maximum(image, 0).astype(np.uint8)
