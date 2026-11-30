"""Reference model of the Blackout on Platform 7 state rules (evaluator-only; follows task.md literally).

run(script) -> list of snapshots, one per action. Hidden scripts keep every timer comparison at least 0.1 s away
from its threshold, so a 60 Hz tick implementation and this continuous-time model agree.
"""
import copy

ROOM = {"switch_room", "breaker", "restore_panel"}
MARKERS = {"spawn", "platform", "rail", "walkway", "main_gate", "ticket_hall", "emergency_stair", "stair_top"} | ROOM
HOLD_S, STUN_S, COOLDOWN_S, DORMANT_S = 1.5, 3.0, 2.5, 2.0
DRONES = ("d1", "d2", "d3")


class Station:
    def __init__(self):
        self.t = 0.0
        self.s = {"player": "spawn", "power": "REGULAR", "doors": {"main_gate": "closed", "emergency_stair": "closed"},
                  "encounter": "idle", "stun": {d: 0.0 for d in DRONES}, "since_blackout": None, "health": 3,
                  "checkpoint": "cp1", "cooldown": 0.0}
        self.deaths, self.escaped = 0, None
        self.saved = {"cp1": copy.deepcopy(self.s)}

    # ---- derived state
    def drone(self, d):
        if self.s["encounter"] == "idle":
            return "idle"
        if self.s["encounter"] == "cleared":
            return "dormant"
        return "stunned" if self.s["stun"][d] > 1e-9 else "attack"

    def snapshot(self, step, action, event):
        s = self.s
        return {"step": step, "action": action.get("do"), "event": event, "t": round(self.t, 3), "player": s["player"],
                "power": s["power"], "rail_live": s["power"] == "REGULAR",
                "lights": "main" if s["power"] == "REGULAR" else "emergency", "doors": dict(s["doors"]),
                "encounter": s["encounter"], "drones": {d: self.drone(d) for d in DRONES}, "health": s["health"],
                "deaths": self.deaths, "checkpoint": s["checkpoint"], "escaped": self.escaped}

    # ---- time
    def advance(self, dt):
        s = self.s
        self.t += dt
        for d in DRONES:
            s["stun"][d] = max(0.0, s["stun"][d] - dt)
        s["cooldown"] = max(0.0, s["cooldown"] - dt)
        if s["since_blackout"] is not None and s["encounter"] == "active":
            s["since_blackout"] += dt
            if s["since_blackout"] >= DORMANT_S:
                s["encounter"] = "cleared"

    # ---- rules
    def set_power(self, p):
        s = self.s
        s["power"] = p
        if p == "EMERGENCY":
            s["doors"]["main_gate"] = "closed"
            s["since_blackout"] = 0.0 if s["encounter"] == "active" else None
        else:
            s["doors"]["emergency_stair"] = "closed"
            s["since_blackout"] = None

    def die(self):
        self.deaths += 1
        self.reload()
        return "died"

    def reload(self):
        cp = self.s["checkpoint"]
        self.s = copy.deepcopy(self.saved[cp])
        self.s["health"], self.s["cooldown"] = 3, 0.0

    def hit(self, by):
        if by not in DRONES or self.drone(by) != "attack":
            return "no_effect"
        self.s["health"] -= 1
        return self.die() if self.s["health"] <= 0 else "hit"

    def enter(self, marker):
        s = self.s
        s["player"] = marker
        if marker in ROOM and s["encounter"] == "idle":
            s["encounter"] = "active"
            s["doors"]["main_gate"] = "closed"
            if "cp2" not in self.saved:
                s["checkpoint"] = "cp2"
                saved = copy.deepcopy(s)
                saved["player"] = "switch_room"
                self.saved["cp2"] = saved

    def act(self, a):
        s, do = self.s, a.get("do")
        if self.escaped:
            return "ignored"
        if do == "wait":
            self.advance(float(a["s"]))
            return "ok"
        if do == "retry":
            self.reload()
            return "reloaded"
        if do == "pulse":
            if s["cooldown"] > 1e-9:
                return "denied"
            s["cooldown"] = COOLDOWN_S
            if s["player"] in ROOM:
                for d in DRONES:
                    if self.drone(d) == "attack":
                        s["stun"][d] = STUN_S
            return "ok"
        if do == "hurt":
            return self.hit(a.get("by"))
        if do == "teleport":
            to = a["to"]
            if to not in MARKERS:
                return "denied"
            if (to == "ticket_hall" and s["doors"]["main_gate"] != "open") or (to == "stair_top" and s["doors"]["emergency_stair"] != "open"):
                return "blocked"
            self.enter(to)
            if to == "rail" and s["power"] == "REGULAR":
                return self.die()
            if to in ("ticket_hall", "stair_top"):
                self.escaped = "regular" if to == "ticket_hall" else "emergency"
                return "escaped"
            return "ok"
        if do == "interact":
            target = a.get("target")
            if s["player"] != target:
                return "denied"
            if target == "main_gate":
                if s["power"] == "REGULAR" and s["encounter"] != "active":
                    s["doors"]["main_gate"] = "open"
                    return "ok"
                return "denied"
            if target == "emergency_stair":
                if s["power"] == "EMERGENCY":
                    s["doors"]["emergency_stair"] = "open"
                    return "ok"
                return "denied"
            if target in ("breaker", "restore_panel"):
                need = "REGULAR" if target == "breaker" else "EMERGENCY"
                if s["power"] != need:
                    return "denied"
                hold, done = float(a.get("hold_s", 0)), 0.0
                for h in sorted(a.get("hits", []), key=lambda x: x["at_s"]):
                    if h["at_s"] >= hold:
                        break
                    self.advance(h["at_s"] - done)
                    done = h["at_s"]
                    ev = self.hit(h.get("by"))
                    if ev != "no_effect":
                        return "died" if ev == "died" else "interrupted"
                self.advance(hold - done)
                if hold + 1e-9 < HOLD_S:
                    return "interrupted"
                self.set_power("EMERGENCY" if target == "breaker" else "REGULAR")
                return "ok"
            return "denied"
        return "denied"


def run(script):
    st = Station()
    return [st.snapshot(i, a, st.act(a)) for i, a in enumerate(script["actions"], 1)]
