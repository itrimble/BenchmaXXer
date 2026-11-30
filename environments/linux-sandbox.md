## Your environment

A Linux container (Arch Linux, x86_64), user `bench`, no sudo, **no network access** except to the model you are
talking to. A virtual display is running (`DISPLAY=:99`, 1920x1080) for anything with a window; there is no GPU.
Your workspace is the current directory.

Installed and on `PATH`:

| Area | Tools |
|---|---|
| C/C++ | gcc 16, clang 23, cmake 4.4 (use `cmake_minimum_required(VERSION 3.20)`), ninja, make, pkg-config; SDL2, SDL3, raylib 6.2, glfw 3.5, glew 2.3, OpenAL, libsndfile |
| Game engine | Godot 4.7.2 (`godot`, runs headless with `--headless --audio-driver Dummy`; Linux export templates installed; check `--import` output for `SCRIPT ERROR` or run the scene headless once, because a GDScript parse error exits 0) |
| Web | Node 26 and npm (offline: only packages already in the npm cache install), Chromium (launch with `--no-sandbox --disable-dev-shm-usage` inside this container), Playwright 1.65.1 (installed globally, so `require("playwright")` fails until you run `npm install --offline playwright@1.65.1` in your project or set `NODE_PATH=$(npm root -g)`) |
| Python | Python 3.14 with the standard library, `uv` (offline: no new packages) |
| Media | ffmpeg 9, Blender 5.3.0 (`blender --background`; slotted actions have no `action.fcurves`, Principled BSDF uses `Transmission Weight` / `Emission Color` / `Emission Strength`, and `export_scene.gltf` needs explicit `export_lights=True`) |
| Other | git, jq, bash |

Graphics and sound: windows render in software (Mesa `llvmpipe` on `DISPLAY=:99`, no Vulkan/GPU) — expect about 30 fps,
use `--rendering-driver opengl3` (`gl_compatibility`) for windowed Godot, treat container frame times as container-only,
and make frame-counted runs long enough at ~30 fps. There is no sound card: audio falls back to a dummy driver and ALSA
prints "cannot find card 0" errors you can ignore (produce audio you need to check as files).

Screenshots and window capture: `ffmpeg -f x11grab -video_size WxH -i :99 -frames:v 1 shot.png`, Playwright's
`page.screenshot()`, or your engine's own capture (Godot: `get_viewport().get_texture().get_image().save_png()`).

Not available: internet, package installs, GPUs, sound hardware, the host's files, C++ third-party libraries
(`nlohmann_json`, `GTest`/`Catch2`, `SDL_ttf`, `glm` — no `FetchContent` offline; write a small JSON helper, plain CTest
executables, and use raylib or `/usr/share/fonts/TTF/DejaVuSans.ttf`), `sox` (present but broken: a missing library; use
`ffmpeg` or Python `wave`/`struct`), `xdotool`, `xdpyinfo`, `xwd`, `scrot`, ImageMagick. If something you would
normally install is missing, use what is here or write it yourself, and say so in `bench/REPORT.md`. Do not retry a
missing tool or a network install: it will not appear.
