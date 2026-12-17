#!/usr/bin/env python3
"""Dry electromechanical Foley. No samples, reverb or monitor recording.

The oscillator bank describes a common steel frame with different exciters.
Looped bearings and hiss use a periodic spectrum with integral cycle counts.
FFmpeg measures the *decoded deliverables* as well as the mastering pass.
"""

import argparse
import json
import math
import subprocess
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RATE = 48000
TAU = math.tau
NAMES = [
    "play_solenoid",
    "stop_brake",
    "button_click",
    "toggle_snap",
    "rew_whine_loop",
    "knob_detent",
    "tape_hiss_bed",
]
LOOPS = {"rew_whine_loop", "tape_hiss_bed"}


def design(name, seed):
    rng = np.random.default_rng(197700 + seed)
    duration = 2.4 if name in LOOPS else 0.65
    t = np.arange(round(RATE * duration)) / RATE
    track = np.zeros((len(t), 2))

    def mix(x, gain=1, pan=0):
        track[:, 0] += x * gain * math.sqrt(1 - pan)
        track[:, 1] += x * gain * math.sqrt(1 + pan)

    def foil(lo, hi):
        # The impulse response is zero phase and periodic for the loop.
        f = np.fft.rfftfreq(len(t), 1 / RATE)
        a = np.fft.rfft(rng.standard_normal(len(t)))
        a *= 1 / np.sqrt((1 + (lo / np.maximum(0.1, f)) ** 6) * (1 + (f / hi) ** 8))
        a[0] = 0
        out = np.fft.irfft(a, n=len(t))
        return out / out.std()

    def hit(start, gain, freq, decay, bite=1, pan=0):
        u = np.maximum(0, t - start)
        body = np.zeros_like(u)
        # Inharmonic plate modes, pitch sag under the plunger and a soft
        # impact ramp. Each seating has its own contact jitter.
        for ratio, amp, tau in [
            (1, 0.86, 1),
            (1.67, 0.56, 0.63),
            (2.24, 0.25, 0.71),
            (4.71, 0.26, 0.56),
            (7.62, 0.15, 0.37),
            (10.8, 0.07, 0.25),
        ]:
            f = ratio * freq * rng.uniform(0.982, 1.018)
            if f > 15000:
                continue
            phase = TAU * f * (u + 0.00042 * (1 - np.exp(-180 * u)))
            body += amp * np.sin(phase) * np.exp(-u / (tau * decay))
        strike = foil(980, 7450) * 0.44 * np.exp(-u / (decay * 0.22))
        scrape = foil(270, 1720) * 0.22 * np.exp(-u / (decay * 0.87))
        mix((body + bite * strike + scrape) * (1 - np.exp(-u * 5100)), gain, pan)

    def snap(start, gain, pitch=1):
        hit(start, gain * 0.57, 1070 * pitch, 0.017, 1.38, 0.09)
        hit(start + 0.0034, gain, 410 * pitch, 0.028, 0.85, -0.12)
        hit(start + 0.0101, gain * 0.38, 680 * pitch, 0.014, 0.58, 0.1)
        hit(start + 0.0227, gain * 0.13, 1290 * pitch, 0.013, 1.53, -0.03)

    if name == "play_solenoid":
        snap(0.004, 0.65, 0.85)
        u = np.maximum(0, t - 0.024)
        mix(
            (np.sin(100 * TAU * u) + 0.46 * np.sin(200 * TAU * u))
            * (1 - np.exp(-170 * u))
            * np.exp(-u * 25),
            0.23,
        )
        hit(0.048, 1.12, 167, 0.048, 0.94)
        hit(0.052, 0.68, 318, 0.043, 0.81, 0.1)
        hit(0.079, 0.33, 654, 0.055, 1.41, -0.14)
        hit(0.114, 0.14, 263, 0.023)
    elif name == "stop_brake":
        snap(0.004, 0.48, 0.71)
        u = np.maximum(0, t - 0.013)
        friction = foil(187, 1980) * 0.44 + foil(2480, 6220) * 0.1
        mix(friction * (1 - np.exp(-u * 104)) * np.exp(-u * 10), 0.7)
        mix(
            np.sin(TAU * (265 * u - 331 * u * u + 175 * u**3))
            * (1 - np.exp(-u * 47))
            * np.exp(-u * 17),
            0.31,
        )
        hit(0.027, 0.94, 138, 0.064, 1.2)
        hit(0.078, 0.62, 221, 0.053, 0.6)
        hit(0.159, 0.21, 496, 0.021, 0.74, 0.07)
        hit(0.176, 0.14, 235, 0.024, 1.2, -0.1)
    elif name == "button_click":
        snap(0.004, 0.93, 0.97)
        hit(0.030, 0.32, 294, 0.031, 0.58)
        hit(0.069, 0.26, 732, 0.016, 1.16, -0.1)
    elif name == "toggle_snap":
        hit(0.004, 0.26, 533, 0.021, 0.62, 0.12)
        snap(0.020, 0.82, 1.34)
        hit(0.028, 0.6, 283, 0.019, 0.8)
        snap(0.047, 0.45, 1.21)
        hit(0.079, 0.23, 360, 0.022, 0.63, -0.12)
    elif name == "knob_detent":
        hit(0.003, 0.83, 743, 0.017, 0.73)
        hit(0.007, 0.65, 1517, 0.014, 1.1, 0.06)
        hit(0.013, 0.36, 413, 0.019, 0.59, -0.08)
        hit(0.021, 0.23, 819, 0.011, 0.64)
    elif name == "rew_whine_loop":
        # Two differently loaded motors and a wide, quiet bearing rub.
        p = TAU * t / duration
        for cycles, amp, pan in [
            (221, 0.13, -0.03),
            (439, 0.2, -0.12),
            (767, 0.29, 0.09),
            (1043, 0.44, -0.25),
            (1167, 0.38, 0.24),
            (1546, 0.15, -0.05),
            (2090, 0.1, -0.2),
            (3131, 0.047, 0.17),
        ]:
            mix(
                np.sin(p * cycles + 0.78 * np.sin(3 * p) + 0.26 * np.sin(7 * p + pan))
                * (1 + 0.08 * np.cos(9 * p + 0.3)),
                amp,
                pan,
            )
        mix(foil(120, 1830) * (0.29 + 0.032 * np.sin(7 * p)), 1, -0.13)
        mix(foil(620, 6470), 0.14, 0.17)
        mix(foil(780, 3780), 0.074, -0.16)
    else:
        mix(foil(490, 10400), 0.58, 0.03)
        mix(foil(810, 8300), 0.47, -0.82)
        mix(foil(800, 7820), 0.47, 0.82)
    # Remove DC, band-limit, and retain a physically dry tail.
    track -= track.mean(axis=0)
    hz = np.fft.rfftfreq(len(t), 1 / RATE)
    filt = 1 / np.sqrt((1 + (48 / np.maximum(0.1, hz)) ** 6) * (1 + (hz / 13800) ** 14))
    track = np.fft.irfft(np.fft.rfft(track, axis=0) * filt[:, None], n=len(t), axis=0)
    if name not in LOOPS:
        track *= np.clip(t / 0.002, 0, 1)[:, None]
        track *= np.clip((duration - t - 0.034) / 0.166, 0, 1)[:, None]
        track[:32] = 0
    else:
        # Move the seam to a low-energy band-limited crossing without
        # changing samples or applying a periodic volume dip.
        speed = np.roll(track, 1, axis=0) - track
        cost = np.sum(track**2 + speed**2 * 4 + (speed - np.roll(speed, 1, axis=0)) ** 2, axis=1)
        track = np.roll(track, -int(np.argmin(cost)), axis=0)
    return track / np.max(np.abs(track))


def ebu(x):
    if isinstance(x, Path):
        args = ["-i", str(x)]
        stdin = None
    else:
        args = ["-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "pipe:0"]
        stdin = x.astype("<f4").tobytes()
    m = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-nostats",
            "-threads",
            "1",
            *args,
            "-af",
            "loudnorm=I=-14:TP=-1:LRA=7:print_format=json",
            "-f",
            "null",
            "-",
        ],
        input=stdin,
        capture_output=True,
        check=True,
    )
    s = m.stderr.decode()
    d = json.loads(s[s.rindex("{") : s.rindex("}") + 1])
    return float(d["input_i"]), float(d["input_tp"])


def master(x):
    # Fit crest factor before the final gain. A smooth saturation transfers
    # energy into the body of short impulses. For a quiet motor, emphasize
    # existing transients. No sample hard-clipping or long release pumping.
    lo, hi = -3.5, 2.5
    for _ in range(14):
        a = 0.5 * (lo + hi)
        if a <= 0:
            drive = math.exp(-a) - 1
            y = np.tanh(drive * x) / math.tanh(drive) if drive else x.copy()
        else:
            y = x * (0.11 + 0.89 * np.abs(x) ** a)
        loudness, peak = ebu(y)
        err = peak - loudness - 12.94
        if abs(err) < 0.025:
            break
        if err > 0:
            hi = a
        else:
            lo = a
    level = min(-14 - loudness, -1.025 - peak)
    return y * 10 ** (level / 20)


def write(file, y, seed):
    rng = np.random.default_rng(seed)
    dither = (rng.random(y.shape) - rng.random(y.shape)) * (y != 0)
    samples = np.rint(y * (2**23) + dither).astype("<i4")
    assert np.abs(samples).max() < 2**23 - 1
    with wave.open(str(file), "wb") as w:
        w.setparams((2, 3, RATE, 0, "NONE", "not compressed"))
        w.writeframes(samples.view("u1").reshape(-1, 4)[:, :3].tobytes())


def verify(path):
    loud, peak = ebu(path)
    with wave.open(str(path), "rb") as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (2, 3, RATE)
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="uint8").reshape(-1, 3)
        n = raw.astype("int32") @ np.array([1, 256, 65536], dtype="int32")
        audio = (((n ^ (2**23)) - 2**23) / 2**23).reshape(-1, 2)
    assert np.abs(audio).max() < 1
    assert abs(loud + 14) <= 0.16 and -1.18 <= peak <= -1.0, (path, loud, peak)
    report = {
        "lufs": loud,
        "dBTP": peak,
        "frames": len(audio),
        "rate": RATE,
        "bits": 24,
        "channels": 2,
    }
    if path.stem in LOOPS:
        # The wrap must be no larger than the ordinary in-band slope or
        # curvature of the signal on either side of the splice.
        a = np.vstack((audio[-2:], audio[:2]))
        for i in (1, 2):
            edge = np.max(abs(np.diff(a, n=i, axis=0)[1 : 4 - i]))
            normal = np.quantile(abs(np.diff(audio, n=i, axis=0)), 0.95)
            assert edge < normal, (path, i, edge, normal)
            report[f"seam_difference_order_{i}"] = round(float(edge), 7)
    else:
        assert not np.any(audio[[0, -1]])
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    results = {}
    for i, name in enumerate(NAMES):
        f = ROOT / "audio" / (name + ".wav")
        if not args.verify:
            write(f, master(design(name, i)), i)
        results[name] = verify(f)
        print(name, results[name], flush=True)
    (ROOT / "qa" / "foley.json").write_text(json.dumps(results, indent=2) + "\n")
