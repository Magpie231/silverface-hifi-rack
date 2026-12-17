# Silverface Hi-Fi Rack

A dedicated 1920 × 1080 stereo console for Audacious and mpv on KDE Wayland.
The RT-77 tape deck and SR-77 receiver are original designs. Cycles renders
the equipment, and Qt Quick animates the moving parts and lights at playback time.

[![The tape deck and receiver playing Night Ferry](qa/playing_audacious.png)](qa/playing_audacious.png)

[Download the 11-second, 60 fps preview](https://github.com/Magpie231/silverface-hifi-rack/raw/refs/heads/main/qa/preview_60fps.mp4)
· [Check the camera overlay](qa/anchors_overlay.png)
· [Read the interface contract](CONTRACT.md)

## Run from a checkout

The production plates, projection, and stereo Foley masters ship in the repository.
You can build the player without Blender, source textures, or a rendering pass.

```sh
gh repo clone Magpie231/silverface-hifi-rack
cd silverface-hifi-rack
tools/build.sh
ctest --test-dir build --output-on-failure
./build/silverface-hifi-rack --windowed
```

For the dedicated console, close the preview and run the following command.

```sh
./build/silverface-hifi-rack --output HDMI-A-1
```

The dedicated mode uses a Wayland layer surface on the named output. It
leaves keyboard focus with your current app until you click the rack.
Use a 1920 × 1080 SDR screen at 100% scale and 60 Hz. The program
refuses `DP-1`, a missing output, or incompatible geometry. It closes if the
target disappears. It makes no display configuration requests and leaves
video placement to mpv. The resizable preview keeps a 16:9 image inside its
window, adding black bars when needed.

For a demonstration without players or audio, run
`./build/silverface-hifi-rack --windowed --demo`. A live rack showing
**STANDBY** is waiting for a supported player.

## Install or remove

Run the installer as the signed-in desktop user. Choose one installation mode.

| Command | Result |
| --- | --- |
| `./install.sh` | Build, test, and install the launcher, payload, user service, and KDE menu entry. Restart the rack if already active. |
| `./install.sh --start` | Also show the console on HDMI-A-1 now. Leave the existing login preference unchanged. |
| `./install.sh --enable` | Also start now and enable the user service for future graphical logins. |
| `./install.sh --rollback` | Stop and disable the rack service and remove the managed files. Repeating this is safe. |

Open **Hi-Fi Rack** in the application menu to start the installed service.
To close it, click a blank part of the rack and press **Esc**. Playback
continues in mpv or Audacious. The menu also has a **Close Hi-Fi Rack**
action. The same operations are available in a terminal.

```sh
systemctl --user start silverface-hifi-rack.service
systemctl --user stop silverface-hifi-rack.service
journalctl --user -u silverface-hifi-rack.service -n 20
```

The installed command is `~/.local/bin/silverface-hifi-rack`. Use
`--mute-foley` for silent controls or `--hiss` for the low tape bed, which
defaults to off. Stop the service before starting another live copy.

The installer checks file ownership markers and the installed payload manifest
before replacing or removing files. It does not edit KDE themes, cursors,
window rules, player configuration, system packages, or the checkout.

## Connect the players

### Audacious

Enable **MPRIS 2 Server** in Audacious's general plugins and select its PipeWire
output. Debian ships both in `audacious-plugins`. A local PulseAudio output
through `pipewire-pulse` also works. The rack discovers the active D-Bus owner
even if Audacious starts after the rack.

### mpv

#### Automatic connection on Debian

Run `tools/setup-mpv.sh` once as your desktop user. Open videos as usual
from Dolphin, the application menu, or a terminal. The launcher uses
`~/.local/bin/mpv`, so `~/.local/bin` must come before `/usr/bin` in your
desktop session's `PATH`.

* **Hi-Fi Rack open** — mpv requests DP-1, displays its window immediately
  and stays open after playback. Leave **SOURCE** on **AUTO** or select **MPV**.
* **Hi-Fi Rack closed** — mpv uses its normal window and exit behavior.
  Starting mpv never starts the rack. You can open the rack later to connect
  to an existing player without moving its window or restarting playback.

The launcher checks the installed user service at startup. The first player
offers a local control socket at `$XDG_RUNTIME_DIR/mpv.sock` in either mode.
Additional windows use [mpv-mpris](https://github.com/hoyon/mpv-mpris) so
they can register independently without taking over the first socket.
Setup copies that plugin and its copyright file from Debian's installed
package or extracts them locally with `apt-get download mpv-mpris`.
It leaves `mpv.conf`, the system mpv binary, and display settings alone.

Use `/usr/bin/mpv` to bypass the launcher for one invocation. Explicit IPC
options, `--no-config`, and headless jobs such as `--vo=null` also bypass it.
Run `tools/setup-mpv.sh --rollback` to remove only the automatic connection.
Full rack removal with `./install.sh --rollback` includes this step.

#### Manual connection

The rack watches for [mpv-mpris](https://github.com/hoyon/mpv-mpris) and
checks the usual user and system script directories at startup. For a
permanent MPRIS connection, install Debian's optional
[mpv-mpris package](https://packages.debian.org/sid/mpv-mpris) with
`sudo apt install mpv-mpris`, then restart mpv. The running D-Bus service
determines availability. The rack prefers MPRIS when both interfaces belong
to the same player process.

Without that plugin, start the desired mpv instance with a private
[JSON IPC socket](https://mpv.io/manual/stable/#json-ipc). This works with
the normal rack service and needs no package installation.

```sh
mpv --input-ipc-server="$XDG_RUNTIME_DIR/mpv.sock" -- /path/to/movie.mkv
```

Keep the socket in your private runtime directory. For a different socket,
use the same path in mpv and the rack's `--mpv-socket PATH` option or
`SILVERFACE_MPV_SOCKET` environment variable. Use `--mpv-socket off` for
MPRIS only. An existing mpv process needs at least one of these interfaces.
The rack never moves the video window.

## Controls

| Control | Action |
| --- | --- |
| **Esc** | Close the focused rack or preview. Click the faceplate first to give it focus. |
| **SOURCE** | Click a detent or drag the switch. Click the current detent to cycle. The two illuminated nameplates are also selectable. |
| **AUTO** | Follow the current playing source. If it pauses and the other starts playing, hand off. A manual selection stays on that family even if absent. |
| **PREV / NEXT** | Ask the selected player to change playlist entries. |
| **REW / FF** | Jump ten seconds. Hold to repeat in 2.5-second steps. Scrubbing in the player also winds the reels. |
| **PLAY / PAUSE / STOP** | Use the selected player's transport. The player's own stop and playlist semantics apply. |
| **VOLUME** | Drag up or right to increase, down or left to decrease. Wheel steps are two percentage points. The range is 0–100% of the player volume. |

The mechanical counter shows elapsed tenths modulo 10,000. The amber readout
shows elapsed and total minutes and seconds, expanding for long films. Long
artist and title strings scroll across the etched display. The sample metadata
in the preview and frozen cues is fictional.

## Signal path

The bridge runs inside the rack process. It resolves a supported MPRIS owner
or a same-user mpv socket peer to a PID and checks the executable. PipeWire
protocol credentials identify native streams. For the local Pulse broker the
bridge checks the broker process and the original client identity.

Only the chosen process's unambiguous `Stream/Output/Audio` node can supply
the two passive links to `silverface.vu`. No sink monitor is opened. Stereo
uses FL and FR, mono is mirrored, and a multichannel stream contributes its
front pair. A missing channel, ambiguous owner, or extra meter link closes
the input gate. Switching sources invalidates queued audio and resets the
energy history. The separately tagged `silverface.foley` playback stream
routes to the normal output and is excluded from capture.

Each channel integrates the previous 300 ms of squared samples at the graph
rate. A damped moving coil drives the pointer and its projected shadow.
The scale uses −14 dBFS RMS at 0 VU and +3 VU at full travel. A sample peak
at −0.2 dBFS or above holds that channel's red lamp for 820 ms. The mastered
Foley stems are attenuated independently in the playback mixer.

If the display responds but the meters stay dark, check the player interface
and its audio backend. Use `pw-link -l` to inspect the two tap links. An
unsupported executable, an inaccessible process identity, or audio bypassing
PipeWire leaves the meters idle.

## Debian dependencies

The tested machine runs Debian forky/sid, Plasma and LayerShellQt 6.7.4,
Qt 6.11.2, PipeWire 1.6.12, and an RX 7900 XT. The source build requires
C++20, CMake 3.22+, Qt 6.8+, LayerShellQt 6.7+, and PipeWire 1.2+.
On a new Debian installation, this command supplies the build and runtime packages.

```sh
sudo apt install build-essential cmake ninja-build pkg-config python3 \
  qt6-base-dev qt6-declarative-dev qt6-shadertools-dev qt6-shader-baker \
  qt6-wayland qml6-module-qtquick qml6-module-qtqml-workerscript \
  liblayershellqtinterface-dev layer-shell-qt libpipewire-0.3-dev \
  libspa-0.2-dev pipewire wireplumber fonts-lato fonts-dejavu-core
```

When the matching PipeWire runtime is already installed, `tools/headers.sh`
can download the two matching Debian header packages into `.cache/headers`
without privileges. The build helper runs this automatically if needed.
The installer never runs `apt install`.

## Reproduce the checks

The private stage needs Sway, wf-recorder, FFmpeg with libx264rgb, NumPy, and
Pillow. The integration suite also uses mpv, Audacious, `audacious-plugins`,
`pipewire-bin`, `pipewire-pulse`, `dbus-daemon`, `libwayland-dev`, and
`libwayland-bin`. If needed, the helpers unpack Sway, the `wtype` test
keyboard or the mpv MPRIS test plugin under `.cache/` using the configured Debian package
sources. Sway's shared-library dependencies must be available.

```sh
tools/build.sh
ctest --test-dir build --output-on-failure
python3 scripts/verify_assets.py
python3 scripts/foley.py --verify
tools/snap-stage.sh all
tools/with-stage.sh python3 tools/check-window.py
tools/check-live.sh
tools/record-preview.sh
python3 tools/check-video.py
```

The six [frozen states](assets/cues.json) are
[idle](qa/idle.png), [playing_audacious](qa/playing_audacious.png),
[playing_mpv](qa/playing_mpv.png), [paused](qa/paused.png),
[seeking_ff](qa/seeking_ff.png), and [peak_clip](qa/peak_clip.png).
For a single image use `tools/snap-stage.sh peak_clip`. The checks measure
the shaft position, source lamps, peak indicators, timer, and exposure in
the [final rendered pixels](qa/stills.json).

The [live test](qa/live.json) creates its own session bus, home directory,
virtual stereo sink, and headless Wayland seat. It uses real players,
competing audio, an additional mpv, and virtual mouse input. The test-only
[virtual pointer protocol](tools/protocol/wlr-virtual-pointer-unstable-v1.xml)
carries its upstream license.

The silent [recording](qa/preview_60fps.mp4) comes from wf-recorder on a
private 1080p output. The animated score advances by 1/60 second per frame.
The encoder assigns consecutive 60 Hz timestamps to the captured frames.
The [video check](qa/video.json) decodes all 660 frames and follows both
flanges by angular correlation. It checks every presentation timestamp,
braking reversals, winding speed, discontinuities, and SDR black levels.

To separately test the physical display, stop the service and run
`python3 tools/check-hdmi.py`. This briefly shows the rack on HDMI-A-1.
It compares the application's own capture with the reference, counts
Qt frame swaps against elapsed wall time, and checks that the KScreen
output configuration is unchanged. See the [hardware report](qa/hdmi.json).

## Rebuild the physical plates and sound

The production art used Blender 5.3.1 in background mode. Regeneration
requires Blender, curl, unzip, Python, `python3-numpy`, `python3-pil`,
`python3-pyqt6`, and FFmpeg. The material helper checks every download against
[the pinned hashes](scripts/materials.sha256).

```sh
scripts/fetch-materials.sh
blender -b --factory-startup --python-exit-code 1 -P scripts/render_deck.py
python3 scripts/process_plates.py
python3 scripts/verify_assets.py
python3 scripts/verify_edges.py
python3 scripts/foley.py
python3 scripts/foley.py --verify
```

The 3840 × 2160 orthographic camera exports every control, pivot, legend,
and crop. Cycles renders transparent 16-bit plates with studio lighting,
beveled metalwork, punched spokes, lathed hubs, knurling, oxide layers,
and curved glass. The projection is shared across all passes. Filtering
uses coverage-weighted linear light and Lanczos downsampling. The shipping
textures use associated RGBA, decoded by the Qt image provider. Inspect
the [gray](qa/contact_gray.png), [cyan](qa/contact_cyan.png), and
[magenta](qa/contact_magenta.png) composites for correct edge appearance.
An [independent edge check](qa/edges.json) uses FFmpeg and a direct
12 × 12 reconstruction of the original Cycles pixels.

For a resumable backplate, append `-- --tile-back` to the Blender command
and run `python3 scripts/stitch.py` before plate processing. This preserves
the projection with overlapping borders. Clear the disposable
`.cache/cycles/tiles/` directory before reusing this option after a scene
change. `-- --projection-only` exports just the camera manifest.

The [Foley report](qa/foley.json) measures all seven synthesized stereo
masters after 24-bit quantization at 48 kHz. The target is −14 LUFS integrated
with a −1 dBTP ceiling. It also checks loop-boundary slopes and curvature.

### Material credits

The scene uses [ambientCG's CC0 materials](https://docs.ambientcg.com/license/)
[Metal009](https://ambientcg.com/view?id=Metal009),
[Metal011](https://ambientcg.com/view?id=Metal011),
[Paper001](https://ambientcg.com/view?id=Paper001),
[Plastic001](https://ambientcg.com/view?id=Plastic001), and
[Smear001](https://ambientcg.com/view?id=Smear001).
Poly Haven supplies the [Smoked Walnut Veneer](https://polyhaven.com/a/smoked_walnut_veneer)
by Jenelle van Heerden and the [Studio Small 09](https://polyhaven.com/a/studio_small_09)
lighting environment under its [CC0 license](https://polyhaven.com/license).
