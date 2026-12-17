# Silverface Hi-Fi Rack · interface contract 1

A dedicated SDR console for a 1920 × 1080 Wayland output. The program never
configures an output. It must fail closed if the requested output is missing,
has incompatible geometry or disappears. Preview is an explicitly windowed
16:9 stage. Only the two selected music players can receive transport commands.

## Repository

| Path | Contents |
| --- | --- |
| `assets/` | Shipping PNGs, `anchors.json` and declarative `cues.json` |
| `scripts/` | Blender scene, plate processing, Foley mastering and verification |
| `audio/` | 48 kHz, 24-bit PCM mechanical stems |
| `src/` | C++ application, Qt Quick components and motion |
| `shaders/` | GLSL sources compiled by Qt Shader Tools into the executable |
| `daemon/` | In-process MPRIS, mpv IPC, PipeWire and Foley bridge |
| `tools/` | Dependency helpers, tests, stage capture and recording |
| `qa/` | Six reference stills, alpha proofs, anchor overlay, video and reports |
| `build/`, `.cache/` | Disposable build output and 2× render intermediates, ignored by Git |
| root | `CMakeLists.txt`, `install.sh`, `README.md`, this contract and Git metadata |

## Projection

`assets/anchors.json` is generated, never hand positioned. Schema 1 uses
`size: [1920,1080]`, `rects`, `points`, `reels`, `meters`, `knob`,
`buttons` and `labels`. The orthographic Blender camera projects all geometry.
In normalized top-left coordinates +x runs right, +y runs down. Rectangles
are `{x,y,w,h}` and points are `{x,y}`. A radius is a fraction of frame
**width**, including when used on the vertical axis. Round the projected
crop outwards to integral stage pixels, then normalize it. The shipping
texture has exactly that extent. The texture PNGs use the explicit
`Silverface-Alpha=premultiplied` data convention. Color is filtered in
linear light weighted by coverage, transferred to SDR sRGB, then associated
for Qt Quick. The provider reinterprets the tagged RGBA bytes without
premultiplying twice. Ordinary viewers assume straight alpha. Use the
standard, opaque QA contact sheets to inspect edge quality.

- `rects` maps identifiers to plate crops, VFD and timer bounds, scale and
  legend areas and physical hitboxes including `source` and `volume`.
  `points` maps named mechanical or optical locations to points.
- `reels.L` and `reels.R` have `pivot`, `radius`, `core`, `full` and a
  `rect` key. Tape area is conserved, with squared wound radius interpolated
  between squared core and full radii in opposite directions.
- `meters.L` and `meters.R` have `pivot`, `radius`, `minAngle: -45`,
  `maxAngle: 45`, a `rect` key, projected scale marks and a projected
  shadow offset. Angles increase clockwise from vertical. Needle, shadow,
  ink and lighting remain independently composited.
- `knob` has a projected `pivot`, `radius`, angle limits and a `rect` key.
  `buttons` lists the transport identifiers in order, each with a plate
  rectangle and a hitbox key. `labels` lists live inscriptions referenced
  to projected bounds. Numeric layout values belong in Blender alone.
- Backplate contains no moving parts, glow or baked UI type. Physical plates
  come from Cycles. Shaders may light, mask and sample the plates, never
  synthesize a hardware model.

## State and routing

`assets/cues.json` contains a top-level `CUES` object with six exact keys
`idle`, `playing_audacious`, `playing_mpv`, `paused`, `seeking_ff`,
`peak_clip`. Each record supplies `player` (none/audacious/mpv),
`source` (auto/aud/mpv), `transport` (stop/play/pause/ff/rew),
`artist`, `title`, `position` and `duration` in seconds, `volume` and
`levels` in [0,1], boolean `clips`, reel `angles` in degrees and a
`marquee` offset in stage pixels. Pairs are [left,right]. Snapshots freeze
the clock and never connect to a player or sound server. Live playback uses
elapsed time, independent of frame count.

AUTO retains a playing player, then prefers a playing candidate and keeps a
paused selection available. Manual selection never falls through to another
app. Prefer MPRIS2 for Audacious and mpv, with an optional local JSON IPC
socket for mpv. Filter PipeWire by matching player identity and specific
output-stream node, link only its audio channels, clear stale samples on
switch or loss and never monitor a sink. Silence is correct if identity is
uncertain. Use separate L/R RMS integration (300 ms) and held sample peaks.
A separate tagged Foley playback stream must never be a capture source.

## Verification

Run these from the project root. Render and audio regeneration are optional
when using committed data.

```sh
scripts/fetch-materials.sh
blender -b --factory-startup --python-exit-code 1 -P scripts/render_deck.py
python3 scripts/process_plates.py
python3 scripts/verify_assets.py
python3 scripts/foley.py
python3 scripts/foley.py --verify
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build
ctest --test-dir build --output-on-failure
tools/snap-stage.sh all
tools/record-preview.sh
ffprobe -v error -select_streams v:0 -show_entries stream=width,height,avg_frame_rate qa/preview_60fps.mp4
```

Inspect every 1920 × 1080 still, the anchor overlay, all three alpha sheets
and the 60 fps video. A failed render, mismatched anchor, missing shader,
silent fall-through to a mixed input or missing frame is a failure. Protect
private media metadata by recording synthetic cues on a private compositor.

## Install and rollback

`./install.sh` builds and installs user-owned files only. Reinstall updates
the same paths. `./install.sh --rollback` stops and disables the rack's own
user unit if active, removes the rack launcher, payload, desktop entry and
unit and reloads the user manager. Repeating rollback must be harmless.
No package installation, changes to player config, desktop theme, cursor,
KWin rules, output layout, refresh rate, HDR or other services. Never delete
the checkout, a user's music, player socket or unrelated files.
