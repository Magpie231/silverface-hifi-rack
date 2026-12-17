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
| `tools/` | Dependency helpers, optional mpv launcher, tests, stage capture and recording |
| `qa/` | Six reference stills, alpha proofs, anchor overlay, video and reports |
| `build/`, `.cache/` | Disposable build output and 2× render intermediates, ignored by Git |
| root | `CMakeLists.txt`, `install.sh`, `README.md`, this contract, formatting and Git metadata |

## Projection

`assets/anchors.json` is generated, never hand positioned. Schema 1 uses
`size: [1920,1080]`, `rects`, `points`, `reels`, `meters`, `knob`,
`buttons`, `source`, `counter`, `plates` and `labels`. The orthographic Blender
camera projects all geometry. The postprocessor adds `renderSize: [3840,2160]`,
`alpha: "premultiplied"` and the coverage mask registration.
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
- `plates` maps PNG stems to `rects` keys. The tungsten LUT is a separate
  256 × 1 texture. `source` stores the `auto`, `aud` and `mpv` detents with
  pivot and hitbox for each. `counter` is an ordered list of four drum keys.
  The two reels reuse one punched metal plate and tape plate in the identical
  local crops specified by their respective `rect` keys.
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
elapsed time, independent of frame count. Only the disconnected animated
demo permits `--fixed-step`, for one simulation step per captured frame.

AUTO retains a playing player, then prefers a playing candidate and keeps a
paused selection available. Manual selection never falls through to another
app. Prefer MPRIS2 for Audacious and mpv, with an optional local JSON IPC
socket for mpv. Filter PipeWire by matching player identity and specific
output-stream node, link only its audio channels, clear stale samples on
switch or loss and never monitor a sink. Silence is correct if identity is
uncertain. A local PulseAudio broker must match the installed PipeWire
executable and report the original process. Both input links must match the
selected node before opening the sample gate. Use separate L/R RMS
integration (300 ms), 0 VU at −14 dBFS RMS, +3 VU at full travel and 820 ms
peak hold at −0.2 dBFS. A separate tagged `silverface.foley` playback stream
must never be a capture source.

Opening the dedicated rack must preserve keyboard focus in the current app.
One click on the rack gives it focus and still operates the clicked control.
Esc closes only the focused rack or preview, exits successfully and leaves
player playback alone. Never register a global shortcut.

## Verification

Run these from the project root. Render and audio regeneration are optional
when using committed data.

```sh
scripts/fetch-materials.sh
blender -b --factory-startup --python-exit-code 1 -P scripts/render_deck.py
python3 scripts/process_plates.py
python3 scripts/verify_assets.py
python3 scripts/verify_edges.py
python3 scripts/foley.py
python3 scripts/foley.py --verify
tools/build.sh
ctest --test-dir build --output-on-failure
tools/snap-stage.sh all
tools/with-stage.sh python3 tools/check-window.py
tools/check-live.sh
tools/record-preview.sh
python3 tools/check-video.py
ffprobe -v error -select_streams v:0 -show_entries stream=width,height,avg_frame_rate qa/preview_60fps.mp4
```

For the guarded tile variant, append `-- --tile-back` to the Blender command
and run `python3 scripts/stitch.py` before processing. The edge reconstruction
requires the original 16-bit captures. To check shipped data alone, omit the
downloads, rendering, plate processing, edge reconstruction and Foley generation.
Keep both verification scripts for the shipped PNG and WAV assets.

The optional physical test `python3 tools/check-hdmi.py` requires an inactive
rack service. It presents synthetic content on HDMI-A-1, compares the Qt
capture to the headless reference, measures swaps against a wall clock and
compares the KScreen configuration before and after. All other visual and
player tests run against a private headless output.

Inspect every 1920 × 1080 still, the anchor overlay, all three alpha sheets
and the 60 fps video. A failed render, mismatched anchor, missing shader,
silent fall-through to a mixed input or missing frame is a failure. Protect
private media metadata by recording synthetic cues on a private compositor.

## Install and rollback

`./install.sh` builds and installs user-owned files only. Reinstall updates
the same paths. `./install.sh --rollback` stops and disables the rack's own
user unit if active, removes the rack launcher, payload, desktop entry and
unit and reloads the user manager. It also rolls back the optional mpv
launcher. Repeating rollback must be harmless.
No package installation, changes to player config, desktop theme, cursor,
KWin rules, output layout, refresh rate, HDR or other services. Never delete
the checkout, a user's music, player socket or unrelated files.

`tools/setup-mpv.sh` opts into automatic connection for ordinary mpv
launches. Only an active installed rack service enables the immediate
window, DP-1 preference and idle mode. Keep the first player's IPC socket
private and preserve it across concurrent launches. Subsequent players can
register via MPRIS. Never start the rack from mpv. Standalone removal with
`tools/setup-mpv.sh --rollback` must leave the rack and running players alone.

## Managed user paths

| Path | Role |
| --- | --- |
| `~/.local/bin/silverface-hifi-rack` | Link to the installed binary |
| `~/.local/lib/silverface-hifi-rack/` | Binary, assets, icon, Foley and payload checksums |
| `~/.local/bin/mpv` | Optional link to the per-user mpv launcher |
| `~/.local/lib/silverface-mpv/` | Optional launcher, mpv-mpris plugin, copyright and checksums |
| `$XDG_CONFIG_HOME/systemd/user/silverface-hifi-rack.service` | Dedicated user service |
| `$XDG_DATA_HOME/applications/io.github.Magpie231.Silverface.desktop` | Application launcher and stop action |

The XDG defaults are `~/.config` and `~/.local/share`. An installation with
`--start` runs now. Only `--enable` opts into subsequent graphical logins.
A conflicting launcher, foreign service, unmanaged payload, or changed
payload manifest stops removal before files are modified.
