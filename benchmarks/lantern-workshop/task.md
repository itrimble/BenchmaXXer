# Lantern Workshop: From Spec to Real 3D

Model an original storm lantern from the written spec below, export it as a portable GLB, and build a small viewer
that loads that GLB at runtime: orbit it 360 degrees, open its panel, dim its light, and show three camera views.
Blender 5.3.0 (`blender --background`) and Godot 4.7 are available; how you build the model is up to you, but it must
be rebuilt from source in your workspace by a script. It is scored by validating your GLB byte by byte and by running
your viewer on GLB files it has never seen.

## The lantern

Units are metres. glTF axes: **+Y up, the front faces +Z**, +X is to the viewer's right when looking at the front.
The origin is the centre of the bottom face of the base. All parts are nodes with these exact names:

| Node | Shape and placement |
|---|---|
| `Lantern` | root of the model (other nodes are its descendants) |
| `Base` | square plinth 0.18 x 0.03 x 0.18, y from 0 to 0.03 |
| `Frame` | four corner posts, 0.012 square, y from 0.03 to 0.27, centred at x = ±0.084, z = ±0.084 |
| `Glass` | three panes, left, right and back, about 0.006 thick, y from 0.035 to 0.265, inside the posts |
| `Panel` | the front door: a glass pane (a thin visible frame **inside** these outer bounds is welcome, not extending past x = ±0.075 or y = 0.04..0.26 by more than 4 mm), 0.15 wide, 0.22 tall, 0.006 thick, centred on z = 0.084, from y = 0.04 to 0.26 and x = −0.075 to +0.075 when closed |
| `Cap` | square pyramid roof, base 0.18 x 0.18 at y = 0.27, apex at y = 0.33 |
| `Handle` | carrying handle above the cap, top at y = 0.40, within x −0.05 to 0.05, at most 0.012 thick |
| `Flame` | candle and flame at the centre, top at most y = 0.20 |
| `LanternLight` | a point light (`KHR_lights_punctual`) at (0, 0.16, 0), warm colour (red ≥ green ≥ blue, red > blue), intensity > 0 |

With the panel closed, the bounding box of all meshes is exactly x −0.09 to 0.09, y 0 to 0.40, z −0.09 to 0.09
(tolerance 3 mm). At most 20,000 triangles in total.

**Hinge.** The panel hinges on its left edge (seen from the front): a vertical axis through x = −0.075,
z = 0.084. The `Panel` node's origin lies on that axis at y = 0.04, so opening is a pure rotation of that node about
its local +Y axis. An animation named `PanelOpen` rotates `Panel` from closed (first key at 0 s) to open
(last key at 1.0 s; ±0.05 s): 100° outwards, so the free edge swings towards +Z (right-handed `−100°` around `+Y` in
glTF / `−100°` around `+Z` in Blender).

**Materials.** `Brass` (frame, base, cap, handle): metallic ≥ 0.8 with a base-colour texture of at least 256x256
that you make yourself; `Glass`: alpha blend (or `KHR_materials_transmission`); `Flame`: emissive, with `emissiveFactor` above 0 (an
emissive texture alone is not enough). The three materials are named exactly `Brass`, `Glass` and `Flame`. Every image is
embedded in the GLB (no external files) and every texture, image and material reference resolves.

## The viewer

A Godot 4.7 project that loads a GLB file at runtime from a path (`GLTFDocument`, not an imported scene), with:
orbit by mouse drag and keys through a full 360°, zoom; three preset cameras (front, three-quarter, top); a panel
toggle that plays the open and close; a light slider from 0 to 100 % of the file's intensity; a dim environment so
the lantern's own light shows. Use the Compatibility renderer.

## Scripted interface (required, used for scoring)

- `bench/run.sh export OUT_DIR`: rebuild the model from source and write `OUT_DIR/lantern.glb`, headless. Running it
  twice must give the same model.
- `bench/run.sh inspect GLB OUT_DIR`: load any GLB at runtime in your viewer code, headless, and write
  `OUT_DIR/inspect.json`, measured from the loaded scene (not from your source):
  `{"nodes": [names], "aabb": {"min": [x, y, z], "max": [x, y, z]}, "panel_hinge": [x, y, z],
  "panel_open_deg": 100.0, "triangles": 1234, "light": {"type": "point", "color": [r, g, b], "energy": 1.0},
  "textures": 1}`. `aabb` covers all meshes with the panel closed (transform actual mesh vertices by `global_transform`
  for ±3 mm accuracy); `panel_hinge` is the world position of the `Panel` node; `panel_open_deg` is the rotation of the
  panel's free edge about the hinge at the end of `PanelOpen`; `triangles` is the exact triangle count (handle unindexed
  meshes too, e.g. `mesh.get_faces().size() / 3`); `light.color` is **linear RGB** matching glTF `KHR_lights_punctual`
  (convert Godot's sRGB `OmniLight3D.light_color` back to linear).
- `bench/run.sh render GLB OUT_DIR`: in a 1280x720 window (pass `--rendering-driver opengl3 --resolution 1280x720` or
  render via a 1280x720 `SubViewport`), render the loaded GLB to PNGs: `front.png`, `three_quarter.png`, `top.png`,
  `turntable_00.png` … `turntable_11.png` (orbit in 30° steps), `panel_open.png` (front view, panel fully open),
  `light_20.png` and `light_100.png` (three-quarter view at 20 % and 100 % light). Every PNG is exactly 1280x720 and
  clearly shows the lantern (frame it ~50–65% of viewport height on a dim floor/table plane that catches the point light
  with an off-axis dim fill and visible thin door border so every render has grayscale std ≥ 8, `turntable_00` vs
  `turntable_06` and consecutive turntable steps differ by > 2 MAD, `panel_open` vs `front` by > 1 MAD, and `light_100`
  raises whole-frame mean luma by > 3 over `light_20`).
- `bench/run.sh play` opens the viewer on your exported lantern.

## Acceptance checks (report each in bench/results.json)

1. `orbit-360`: the turntable covers a full turn; the three views exist.
2. `panel`: the hinge sits where specified and the panel opens 100° outwards.
3. `glb-reload`: your GLB, exported and reloaded in the viewer at runtime, measures the same as the file.
4. `dimensions`: bounding box and part placement match the spec.
5. `textures`: all images embedded, all references valid.
6. `light`: the light is a warm point light and the slider changes the image.

The hidden evaluator parses your GLB itself (positions, animation keyframes, embedded images) and also runs your
`inspect` on its own lantern files, which may differ in size, panel angle and light position.
