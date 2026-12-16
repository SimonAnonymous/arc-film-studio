"""In the Wake of Light. An original, sample-free looping score."""
from functools import lru_cache
from pathlib import Path
import wave

import numpy as np


RATE = 48_000
TAU = 2 * np.pi

# Each line is four bars. Entries are (beat, bass, sustained voices, melody).
# Melody entries use local beats, MIDI pitch and relative velocity.
LINES = (
    (
        (0, 38, (57, 61, 66), ((0, 76, .84), (1.5, 78, .61), (2, 73, .46), (3.5, 69, .49))),
        (4, 35, (54, 62, 69), ((0, 74, .81), (1, 66, .38), (2.5, 69, .48))),
        (7, 31, (55, 59, 66), ((0, 71, .82), (.5, 74, .55), (2, 78, .72))),
        (10, 33, (52, 59, 61), ((0, 76, .91), (2, 69, .50), (2.75, 73, .43), (3.5, 76, .52))),
    ),
    (
        (-1, 30, (57, 62, 64), ((0, 81, .98), (1.5, 78, .67), (2, 76, .59), (3, 69, .48))),
        (3, 31, (55, 59, 62), ((0, 76, .78), (1.5, 74, .65), (2, 71, .54), (3.5, 66, .45))),
        (7, 35, (54, 57, 61), ((0, 74, .74), (1.5, 73, .43))),
        (11, 33, (52, 59, 62), ((0, 69, .58), (2, 64, .43), (3, 69, .35))),
    ),
)


def _hz(pitch):
    return 440 * 2 ** ((pitch - 69) / 12)


def _time(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def _rise(progress):
    return .5 - .5 * np.cos(np.pi * np.clip(progress, 0, 1))


@lru_cache(maxsize=48)
def _pluck(pitch):
    """A felted string with two slightly detuned courses and a short metal bloom."""
    t = _time(3.6)
    phase = TAU * _hz(pitch) * t
    signal = .56 * np.sin(phase) + .44 * np.sin(phase * 1.0013)
    signal += .35 * np.sin(phase * 2.003) * np.exp(-2.1 * t)
    signal += .19 * np.sin(phase * 3.010) * np.exp(-3.4 * t)
    signal += .11 * np.sin(phase * 4.86) * np.exp(-9 * t)
    signal += .04 * np.sin(phase * 6.94) * np.exp(-22 * t)
    return (signal * _rise(t / .004) * np.exp(-2.25 * t) * _rise((3.6 - t) / .3)).astype('f')


def _air(seconds, rng):
    """Soft noise swells from linearly interpolated control points."""
    t = _time(seconds)
    white = rng.standard_normal(round(seconds * 2300))
    haze = np.interp(t, np.linspace(0, seconds, len(white)), white)
    return haze * np.sin(np.pi * t / seconds) ** 3


def _cycle(length, cuts):
    """Render all tails across the loop boundary."""
    duration = length / RATE
    phrases = max(1, round(duration / 8))
    beat = duration / (16 * phrases)
    rng = np.random.default_rng(1024)
    mix = np.zeros((length, 2), dtype='f')

    def add(at, samples, gain, pan=0.):
        pos = round(at * RATE) % length
        angle = (pan + 1) * (np.pi / 4)
        channels = (gain * np.cos(angle), gain * np.sin(angle))
        # Use a circular buffer so soft attacks can precede the opening too.
        for channel, volume in enumerate(channels):
            data = np.asarray(samples, dtype='f') * np.float32(volume)
            start = pos
            while len(data):
                n = min(len(data), length - start)
                mix[start:start + n, channel] += data[:n]
                data = data[n:]
                start = 0

    # Move primary accents to nearby edit points, keeping the offbeats musical.
    parts = []
    for phrase in range(phrases):
        for offset, bass, pad, melody in LINES[phrase % 2]:
            start = (16 * phrase + offset) * beat
            if len(cuts):
                nearest = cuts[np.argmin(abs(cuts - start))]
                if abs(nearest - start) <= .22 * beat:
                    start = float(nearest)
            parts.append((start, bass, pad, melody))

    for i, (start, bass, pad, melody) in enumerate(parts):
        span = (parts[i+1][0] if i+1 < len(parts) else duration) - start
        last = i >= len(parts) - 2
        energy = .65 if last else .85 + .15 * np.sin(i * 1.17)

        # Sustained voices rise before the cut. The low register stays centred.
        t = _time(span + .45)
        w = TAU * _hz(bass) * t
        low = np.sin(w) + .29 * np.sin(2 * w) + .17 * np.sin(3 * w)
        add(start, low * _rise(t/.075) * _rise((span+.45-t)/.68), .29 * energy)
        t = _time(span + 2.4)
        swell = _rise(t/1.13) * _rise((span+2.4-t)/1.85)
        for j, pitch in enumerate(pad):
            w = TAU * _hz(pitch) * t
            vibrato = .29 * np.sin(TAU * (.38 + .11*j) * t + i)
            for side in (-1, 1):
                phase = w * (1 + side * .0016) + side * vibrato
                tone = np.sin(phase) + .23 * np.sin(phase*2.001) + .08 * np.sin(phase*3)
                add(start-.72, tone*swell, .082*energy, side*.83)

        # Call and answer. Leave more open space in the middle of long edits.
        sparse = i // 4 % 4 == 2
        for k, (rel, pitch, velocity) in enumerate(melody):
            if rel*beat >= span-.06 or (sparse and k % 2):
                continue
            note = _pluck(pitch - (12 if sparse else 0))
            pan = rng.uniform(-.33, .33)
            onset = start + rel*beat + (rng.normal(0, .007) if k else 0)
            gain = velocity * .65
            add(onset, note, gain, pan)
            add(onset + .75*beat, note, gain*.17, .66)
            add(onset + 1.5*beat, note, gain*.09, -.72)

        # A soft membrane and brushed air mark the pulse, avoiding a hit on every cut.
        t = _time(.7)
        phase = TAU * (52*t + 3.7*(1-np.exp(-t*22)))
        drum = np.sin(phase) * np.exp(-9*t) * _rise(t/.003) * _rise((.7-t)/.08)
        add(start, drum, .53 * energy)
        if not last and not sparse:
            for offbeat in np.arange(.5*beat, span-.05, beat):
                add(start+offbeat, _air(.11, rng), .031*energy, rng.uniform(-.7, .7))
            if span >= 3*beat:
                add(start + 2*beat, drum, .24 * energy)
        for side in (-1, 1):
            add(start-.9, _air(1.6, rng), .024 * energy, side*.76)

    # Short, unequal stereo reflections, with no new seam at the end of the file.
    for channel in (0, 1):
        src = mix[:, channel].copy()
        for ms in (23, 41, 68, 109, 157, 223, 293):
            delay = round(RATE * (ms + 5*channel) / 1000)
            mix[:, channel] += np.roll(src, delay) * np.float32(.16 * np.exp(-ms/190))
    del src
    mix *= .16 / max(float(np.sqrt(np.mean(mix**2))), 1e-6)
    np.tanh(mix, out=mix)
    mix *= 29300
    np.rint(mix, out=mix)
    return mix.astype("<i2")


def compose(plan: dict, output: Path) -> None:
    """Write stereo PCM. Beyond three minutes, repeat an evenly timed suite."""
    total = round(RATE * plan["frames"] / plan["fps"])
    if total < 1:
        raise ValueError("A score requires at least one audio sample")
    repeats = 1 + (total - 1) // (180 * RATE)
    length, extra = divmod(total, repeats)
    cuts = np.array([s["start"] / plan["fps"] for s in plan["shots"]])
    pcm = _cycle(length, cuts[cuts < length / RATE])
    # Distribute any fractional-sample remainder at the loop joins.
    join = np.rint((pcm[-1].astype(float) + pcm[0]) / 2).astype("<i2")
    with wave.open(str(output), "wb") as stream:
        stream.setparams((2, 2, RATE, total, "NONE", "PCM"))
        for index in range(repeats):
            stream.writeframesraw(pcm)
            if index < extra:
                stream.writeframesraw(join)
