# Mock "game": the Python state model standing in for the Godot project (the Mac has no Godot).
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import station
if (Path(__file__).parent / "BUG").exists():
    orig = station.Station.set_power
    def set_power(self, p):
        self.s["power"] = p
        self.s["since_blackout"] = 0.0 if p == "EMERGENCY" and self.s["encounter"] == "active" else None
    station.Station.set_power = set_power
    _reload = station.Station.reload
    def reload(self):
        p = self.s["power"]; _reload(self); self.s["power"] = p
    station.Station.reload = reload
script, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
(out / "states.json").write_text(json.dumps({"engine": "mock", "states": station.run(json.loads(script.read_text()))}, indent=1))
