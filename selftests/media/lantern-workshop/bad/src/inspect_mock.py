# Mock viewer: measures the GLB with a stdlib parser (a real candidate loads it in Godot with GLTFDocument).
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import measure
d = measure.validate(Path(sys.argv[1]).read_bytes(), "lantern")["measured"]
out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
g, _ = measure.parse(Path(sys.argv[1]).read_bytes())
json.dump({"nodes": [n.get("name") for n in g["nodes"]], "aabb": d["aabb"], "panel_hinge": d["panel_hinge"], "panel_open_deg": d["panel_open_deg"],
           "triangles": d["triangles"], "light": d["light"], "textures": len(d["textures"])}, open(out / "inspect.json", "w"))
