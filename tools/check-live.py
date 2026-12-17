#!/usr/bin/env python3
"""End-to-end private Wayland, MPRIS, JSON IPC and PipeWire regression."""

import atexit
import json
import math
import os
import socket
import subprocess as sp
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
home = Path.home()
assert os.environ.get("SILVERFACE_PRIVATE_STAGE") == os.environ["XDG_RUNTIME_DIR"]
assert str(home) == os.environ["PIPEWIRE_RUNTIME_DIR"] and str(home).startswith("/tmp/")
assert os.environ.get("PULSE_SERVER") == "unix:" + str(home) + "/pulse/native"
assert "rack-null-sink:playback_FL" in sp.check_output(["pw-link", "-i"], text=True)
config = Path(os.environ["XDG_CONFIG_HOME"]) / "audacious"
config.mkdir(parents=True, exist_ok=True)
(config / "config").write_text("[audacious]\noutput_plugin=pipewire\n")
cache = root / ".cache/live"
cache.mkdir(exist_ok=True, parents=True)
log = (cache / "app.log").open("w")
trace = home / "trace.jsonl"
os.environ.pop("SILVERFACE_MPV_SOCKET", None)
os.environ.pop("MPV_HOME", None)
sock = str(Path(os.environ["XDG_RUNTIME_DIR"]) / "mpv.sock")
children = []
reports = []
a = json.loads((root / "assets/anchors.json").read_text())


def spawn(*args, **kw):
    p = sp.Popen(args, stderr=log, stdout=kw.pop("stdout", log), **kw)
    children.append(p)
    return p


def stop(p):
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=3)
        except sp.TimeoutExpired:
            p.kill()
            p.wait()


def cleanup():
    for p in reversed(children):
        stop(p)
    log.close()


atexit.register(cleanup)


def run(*args):
    return sp.check_output(args, text=True, stderr=log).strip()


def tone(file, left, right, duration, title):
    run(
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"aevalsrc={left}*sin(2*PI*300*t)|{right}*sin(2*PI*1500*t):d={duration}:s=48000",
        "-metadata",
        "artist=Test ensemble",
        "-metadata",
        f"title={title}",
        "-c:a",
        "pcm_s24le",
        "-y",
        str(home / file),
    )


def mpv(plugin=False, ao="pipewire"):
    return spawn(
        "mpv",
        "--no-config",
        "--ao=" + ao,
        "--no-video",
        "--idle=yes",
        "--really-quiet",
        "--input-ipc-server=" + sock,
        *(["--script=" + sys.argv[1]] if plugin else []),
        str(home / "a.wav"),
        str(home / "b.wav"),
    )


def command(*args):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(1)
        s.connect(sock)
        s.sendall((json.dumps({"command": args, "request_id": 21}) + "\n").encode())
        with s.makefile() as f:
            for line in f:
                m = json.loads(line)
                if m.get("request_id") == 21:
                    assert m["error"] == "success", m
                    return m.get("data")


def ipc(key):
    return command("get_property", key)


def rows():
    if not trace.exists():
        return []
    return [json.loads(x) for x in trace.read_text().splitlines() if x.endswith("}")]


def until(message, predicate, timeout=4, settle=0.025):
    deadline = time.monotonic() + timeout
    last = rows()
    start = last[-1]["frame"] if last else 0
    while time.monotonic() < deadline:
        time.sleep(settle)
        assert app.poll() is None, (app.returncode, (cache / "app.log").read_text()[-1400:])
        data = rows()
        if data and data[-1]["frame"] > start and predicate(data[-1]):
            print("PASS", message, flush=True)
            reports.append(message)
            return data[-1]
    raise AssertionError((message, rows()[-2:], (cache / "app.log").read_text()[-900:]))


def event(s):
    pointer.stdin.write(s + "\n")
    pointer.stdin.flush()
    assert pointer.stdout.readline().strip() == "ok"
    time.sleep(0.046)


def move(k, dy=0):
    r = a["rects"][k]
    w, h = a["size"]
    x, y = round(w * (r["x"] + r["w"] / 2)), round(h * (r["y"] + r["h"] / 2)) + dy
    event(f"move {x} {y}")


def click(k, hold=0.03):
    move(k)
    event("down")
    time.sleep(hold)
    event("up")


def check_graph(row):
    objects = json.loads(run("pw-dump"))
    props = {o["id"]: o.get("info", {}).get("props", {}) for o in objects}
    nodes = {p.get("node.name"): i for i, p in props.items() if "node.name" in p}
    vu = nodes["silverface.vu"]
    foley = nodes["silverface.foley"]
    assert vu != foley
    outgoing = [p for p in props.values() if p.get("link.input.node") == vu]
    assert len(outgoing) == 2 and {p["link.output.node"] for p in outgoing} == {row["node"]}, (
        outgoing
    )
    client = props[props[row["node"]]["client.id"]]
    assert int(client["application.process.id"]) == row["pid"]
    assert {props[p["link.output.port"]]["audio.channel"] for p in outgoing} == {"FL", "FR"}
    for link in outgoing:
        assert (
            props[link["link.output.port"]]["audio.channel"]
            == props[link["link.input.port"]]["audio.channel"]
        )
    assert not any(
        p.get("link.output.node") == foley and p.get("link.input.node") == vu
        for p in props.values()
    )
    assert {p["link.input.node"] for p in props.values() if p.get("link.output.node") == foley} == {
        nodes["rack-null-sink"]
    }
    reports.append(row["player"] + " process identity and two exclusive channel links")
    print("PASS", reports[-1], flush=True)


def amplitude(row, left, right):
    return all(
        abs(sample - reference / math.sqrt(2)) < 0.0018
        for sample, reference in zip(row["rms"], (left, right))
    )


tone("a.wav", 0.30, 0.10, 64, "Night track")
tone("b.wav", 0.08, 0.48, 72, "Dawn track")
tone("clip.wav", 0.997, 0.02, 20, "Left only overload")
tone("other.wav", 0.88, 0.95, 85, "Outside the rack")
pointer = spawn(".cache/test-input/pointer", stdin=sp.PIPE, stdout=sp.PIPE, text=True)
assert pointer.stdout.readline().strip() == "ready"
unrelated = spawn("pw-play", str(home / "other.wav"))
app = spawn(
    "build/silverface-hifi-rack",
    "--output",
    "HEADLESS-1",
    "--diagnostics",
    str(trace),
)
until(
    "unrelated stereo playback leaves both meters at zero",
    lambda d: d["t"] > 0.45 and not d["node"] and max(d["rms"]) == 0,
)
music = mpv()
row = until(
    "mpv JSON peer, title duration and independent calibrated RMS",
    lambda d: (
        d["pid"] == music.pid
        and d["api"] == "JSON IPC"
        and d["duration"] == 64
        and d["transport"] == "play"
        and amplitude(d, 0.3, 0.1)
    ),
)
click("source_mpv_hit")
row = until(
    "manual MPV and toggle Foley preserve RMS",
    lambda d: d["source"] == "mpv" and amplitude(d, 0.3, 0.1),
)
check_graph(row)
move("volume")
event("wheel 1")
until("scroll sends a two percent JSON volume step", lambda d: abs(d["volume"] - 0.98) < 0.001)
assert abs(ipc("volume") - 98) < 0.1
event("down")
move("volume", round(a["knob"]["radius"] * a["size"][0] * 0.6))
event("up")
until("drag operates active mpv volume", lambda d: 0.76 < d["volume"] < 0.80)
assert 76 < ipc("volume") < 80, ipc("volume")
click("hit_pause")
until(
    "pause brakes, zero levels with other audio and Foley",
    lambda d: d["transport"] == "pause" and max(d["levels"]) < 0.001 and max(d["rms"]) < 0.001,
)
assert ipc("pause") is True
command("seek", 18, "absolute+exact")
until(
    "external mpv scrub engages forward wind while paused",
    lambda d: d["transport"] == "ff" and abs(d["time"] - 18) < 0.1,
)
until("external seek returns to pause", lambda d: d["transport"] == "pause")
command("seek", 2, "absolute+exact")
until(
    "external mpv scrub engages rewind",
    lambda d: d["transport"] == "rew" and abs(d["time"] - 2) < 0.1,
)
click("hit_play")
until(
    "play restarts selected player", lambda d: d["transport"] == "play" and max(d["levels"]) > 0.1
)
before = ipc("time-pos")
click("hit_ff")
until("FF goes forward ten seconds", lambda d: d["transport"] == "ff" and d["time"] > before + 9)
click("hit_rew")
until(
    "REW returns to the original passage",
    lambda d: d["transport"] == "rew" and d["time"] < before + 3,
)
click("hit_ff", 0.85)
assert ipc("time-pos") > before + 14
reports.append("held fast winding repeats seek")
click("hit_next")
until("next track", lambda d: d["duration"] == 72)
click("hit_prev")
until("previous track", lambda d: d["duration"] == 64)
aud = spawn("audacious", "-H", str(home / "b.wav"))
time.sleep(0.95)
run("audtool", "set-volume", "100")
until(
    "manual MPV stays selected with Audacious also playing",
    lambda d: d["pid"] == music.pid and d["source"] == "mpv" and max(d["rms"]) > 0.01,
)
click("source_aud_hit")
row = until(
    "Audacious MPRIS owner, metadata and calibrated stereo",
    lambda d: (
        d["source"] == "aud"
        and d["api"] == "MPRIS2"
        and d["duration"] == 72
        and d["pid"] == aud.pid
        and amplitude(d, 0.08, 0.48)
    ),
)
check_graph(row)
move("volume")
event("wheel 1")
until("Audacious MPRIS volume", lambda d: 0.969 < d["volume"] < 0.991)
time.sleep(0.2)
assert int(run("audtool", "get-volume")) == 98
assert 76 < ipc("volume") < 80
run("audtool", "playback-seek", "15")
until(
    "external Audacious seek engages winding", lambda d: d["time"] >= 15 and d["transport"] == "ff"
)
until("Audacious returns to playback after winding", lambda d: d["transport"] == "play")
before = rows()[-1]["time"]
click("hit_ff")
until("Audacious MPRIS seek", lambda d: d["time"] > before + 9)
click("source_auto_hit")
until(
    "AUTO retains the current playing source",
    lambda d: d["pid"] == aud.pid and d["source"] == "auto",
)
click("hit_pause")
until(
    "AUTO hands off to mpv when Audacious pauses",
    lambda d: d["pid"] == music.pid and d["transport"] == "play",
)
assert run("audtool", "playback-status") == "paused"
click("source_aud_hit")
until(
    "paused manual Audacious excludes playing mpv",
    lambda d: d["pid"] == aud.pid and max(d["levels"]) < 0.001,
)
click("hit_play")
until("MPRIS play", lambda d: d["transport"] == "play" and d["pid"] == aud.pid)
click("hit_stop")
until("MPRIS stop", lambda d: d["transport"] == "stop" and d["pid"] == aud.pid)
run("audtool", "shutdown")
aud.wait(timeout=4)
until(
    "absent manual source fails closed",
    lambda d: not d["node"] and not d["player"] and max(d["levels"]) < 0.001,
)
click("source_mpv_hit")
until("manual return to mpv", lambda d: d["pid"] == music.pid)
click("hit_stop")
until("JSON stop", lambda d: d["transport"] == "stop" and d["pid"] == music.pid)
stop(music)
until("retired socket is discarded", lambda d: not d["player"] and not d["node"])
music = mpv(True)
row = until(
    "mpv-mpris wins over a simultaneous JSON socket",
    lambda d: d["api"] == "MPRIS2" and d["pid"] == music.pid and amplitude(d, 0.3, 0.1),
)
check_graph(row)
click("hit_pause")
until("mpv-mpris controls the selected process", lambda d: d["transport"] == "pause")
assert ipc("pause") is True
click("hit_play")
until("mpv-mpris resumes playback", lambda d: d["transport"] == "play")
stop(music)
until(
    "process loss clears links, peak and RMS",
    lambda d: d["pid"] == 0 and not d["node"] and max(d["rms"]) == 0,
)
# Exercise the Debian Pulse broker and a second process with the same
# application name. Add a real third link and require a fail-closed tap.
other_mpv = spawn(
    "mpv", "--no-config", "--ao=pipewire", "--no-video", "--really-quiet", str(home / "other.wav")
)
until(
    "another mpv with no control endpoint stays unmetered",
    lambda d: not d["node"] and not d["player"] and max(d["rms"]) == 0,
)
music = mpv(ao="pulse")
row = until(
    "same-user Pulse broker resolves only the selected mpv",
    lambda d: d["pid"] == music.pid and d["api"] == "JSON IPC" and amplitude(d, 0.3, 0.1),
)
check_graph(row)
objects = json.loads(run("pw-dump"))
props = {o["id"]: o.get("info", {}).get("props", {}) for o in objects}
other_client = next(i for i, p in props.items() if p.get("pipewire.sec.pid") == other_mpv.pid)
other_node = next(
    i
    for i, p in props.items()
    if p.get("client.id") == other_client and p.get("media.class") == "Stream/Output/Audio"
)
foreign = next(
    i for i, p in props.items() if p.get("node.id") == other_node and p.get("audio.channel") == "FL"
)
target = next(i for i, p in props.items() if p.get("port.name") == "tap_FL")
link = sp.run(
    ["pw-link", str(foreign), str(target)],
    capture_output=True,
    check=False,
    text=True,
    env=dict(os.environ, LC_ALL="C"),
)
if link.returncode:
    assert "Device or resource busy" in link.stderr, link.stderr
    until(
        "exclusive inputs reject foreign audio without changing levels",
        lambda d: d["pid"] == music.pid and amplitude(d, 0.3, 0.1),
    )
    check_graph(rows()[-1])
else:
    # Some PipeWire versions treat port.exclusive as a policy hint.
    until(
        "an additional foreign link mutes the tap",
        lambda d: (
            d["pid"] == music.pid
            and not d["node"]
            and max(d["rms"]) == 0
            and max(d["levels"]) < 0.001
        ),
    )
    run("pw-link", "-d", str(foreign), str(target))
    until(
        "removing the foreign link restores fresh stereo",
        lambda d: d["pid"] == music.pid and amplitude(d, 0.3, 0.1),
    )
command("loadfile", str(home / "clip.wav"), "replace")
until(
    "only the overloaded left channel reaches the end stop and lights its peak lamp",
    lambda d: (
        d["pid"] == music.pid
        and d["duration"] == 20
        and d["peak"][0] > 0.977
        and d["peak"][1] < 0.021
        and d["held"] == [1, 0]
        and d["levels"][0] > 0.99
        and d["levels"][1] < 0.08
    ),
)
command("set_property", "pause", True)
held = until(
    "peak survives the last loud block after pause",
    lambda d: d["transport"] == "pause" and d["held"] == [1, 0] and max(d["peak"]) < 0.001,
)
dark = until(
    "peak releases and both needles settle in silence",
    lambda d: d["held"] == [0, 0] and max(d["levels"]) < 0.001,
)
assert 0 < dark["t"] - held["t"] < 1
stop(other_mpv)
stop(music)
until("Pulse owner loss clears the meter", lambda d: not d["pid"] and not d["node"])

# Use the ordinary launcher, a private home and the default connection path.
# The private session has no user service, so mpv should keep its own defaults.
plugin = home / ".local/lib/silverface-mpv/mpris.so"
plugin.parent.mkdir(parents=True)
plugin.symlink_to(Path(sys.argv[1]).resolve())
launcher = ("tools/mpv-launcher.sh", "--ao=pipewire", "--really-quiet")
first_player = spawn(*launcher, "--pause", "--", str(home / "a.wav"))
until(
    "ordinary mpv launch connects on the default socket",
    lambda d: d["pid"] == first_player.pid and d["transport"] == "pause",
)
assert ipc("pid") == first_player.pid and not ipc("options/idle")
assert not ipc("options/force-window") and ipc("options/screen-name") != "DP-1"
second_player = spawn(*launcher, "--", str(home / "b.wav"))
row = until(
    "second launcher window has independent controls and isolated stereo",
    lambda d: d["pid"] == second_player.pid and d["api"] == "MPRIS2" and amplitude(d, 0.08, 0.48),
)
check_graph(row)
assert ipc("pid") == first_player.pid and ipc("pause") is True
stop(second_player)
until(
    "first player retains its socket after the second closes",
    lambda d: d["pid"] == first_player.pid and d["transport"] == "pause",
)
click("hit_play")
until(
    "rack resumes the original player and meters its channels",
    lambda d: d["pid"] == first_player.pid and d["transport"] == "play" and amplitude(d, 0.3, 0.1),
)
stop(first_player)
assert unrelated.poll() is None
stop(app)
assert app.returncode == 0, app.returncode
errors = [
    line
    for line in (cache / "app.log").read_text().splitlines()
    if any(key in line for key in ("Silverface PipeWire:", "qrc:/src/", "Invalid Foley asset"))
]
assert not errors, errors
first, last = rows()[2], rows()[-1]
rate = (last["frame"] - first["frame"]) / (last["t"] - first["t"])
assert rate > 55, rate
print("Average stage rate", round(rate, 2), flush=True)
print(len(reports), "live checks passed")
(root / "qa/live.json").write_text(
    json.dumps({"checks": reports, "virtual_sink": True, "stage_rate": round(rate, 2)}, indent=2)
    + "\n"
)
