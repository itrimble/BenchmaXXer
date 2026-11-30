#!/usr/bin/env python3
"""Hidden scorer for benchmarks/kanban-board (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Copies WORKSPACE, runs `bench/run.sh build`, `ops` (hidden operation lists vs reference_board.py) and `serve` driven
by ui_check.mjs (Playwright from the image's global npm root) inside the sandbox image (see sandbox.py). Scores the
scripted 70 of 100; production-task clarity (20) and evidence (10) are judged and reported as "manual".
"""
import argparse
import json
import socket
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_board as ref  # noqa: E402
from sandbox import Sandbox, add_args, claims, copy_workspace, read_json  # noqa: E402

MANUAL = {"production_task_clarity": 20, "evidence": 10}
LISTS = ["moves", "crud", "columns", "search", "errors"]
UI_POINTS = {"load": 3, "drag": 4, "keyboard": 5, "column": 3, "search": 5, "reload_page": 2, "restart_and_cli": 3}
UI_SH = ('set -m; mkdir -p .bench-out; bash bench/run.sh serve "$2" "$3" > "$3.serve.log" 2>&1 & pid=$!; '
         'node "$1" "$4" "http://127.0.0.1:$2/" "$3/board.json" > "$5"; rc=$?; kill -- -$pid 2>/dev/null; kill $pid 2>/dev/null; exit $rc')


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return str(sock.getsockname()[1])


def ops_of(name):
    return json.loads((HERE / "inputs" / f"{name}.json").read_text())["ops"]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    add_args(ap)
    a = ap.parse_args()
    box = Sandbox(a.image, a.unsafe_local)
    box.require("kanban-board", a.out, MANUAL)
    report = {"benchmark": "kanban-board", "checks": {}, "points": {}, "manual": MANUAL}
    with tempfile.TemporaryDirectory(prefix="kanban-score-") as tmp:
        ws = Path(tmp) / "ws"
        copy_workspace(a.workspace, ws)
        code, log = box.run(ws, ["bash", "bench/run.sh", "build"], a.timeout * 2)
        build_ok = code == 0
        report["checks"]["build"] = {"pass": build_ok, "log": log[-600:]}

        def ops(name, state, out_name=None):
            out = f".bench-out/{out_name or name}"
            code, log = box.run(ws, ["bash", "bench/run.sh", "ops", "@IN", out, state], a.timeout,
                                inp=HERE / "inputs" / f"{name}.json")
            path = ws / out / "result.json"
            return read_json(path), (path.read_bytes() if path.exists() else None), read_json(ws / state / "board.json")

        res_ok = res_total = board_ok = 0
        per, raw = {}, {}
        for name in LISTS:
            want_res, want_board = ref.apply(ref.seed(), ops_of(name))
            got, data, disk = ops(name, f".bench-out/state-{name}")
            raw[name] = data
            gres = got.get("results") if isinstance(got, dict) and isinstance(got.get("results"), list) else []
            ok = sum(1 for i, w in enumerate(want_res) if i < len(gres) and gres[i] == w)
            bok = isinstance(got, dict) and got.get("board") == want_board and disk == want_board
            res_ok, res_total, board_ok = res_ok + ok, res_total + len(want_res), board_ok + bok
            bad = [{"op": ops_of(name)[i], "got": gres[i] if i < len(gres) else None, "want": w}
                   for i, w in enumerate(want_res) if i >= len(gres) or gres[i] != w][:4]
            per[name] = {"results": f"{ok}/{len(want_res)}", "board_ok": bok, "first_differences": bad}
        report["checks"]["ops"] = per
        # persistence across two processes sharing one STATE_DIR
        _, b1 = ref.apply(ref.seed(), ops_of("split_a"))
        want_res, want_board = ref.apply(b1, ops_of("split_b"))
        ops("split_a", ".bench-out/state-split")
        got, _, disk = ops("split_b", ".bench-out/state-split")
        split_ok = isinstance(got, dict) and got.get("results") == want_res and got.get("board") == want_board and disk == want_board
        report["checks"]["persistence_across_runs"] = split_ok
        again = ops("crud", ".bench-out/state-crud-again", "crud-again")[1]
        det = raw.get("crud") is not None and again == raw["crud"]
        report["checks"]["determinism"] = det
        errors_ok = per["errors"]["results"] == f"{len(ops_of('errors'))}/{len(ops_of('errors'))}" and per["errors"]["board_ok"]
        # browser: phase 1 on a fresh state, CLI change while the server is down, phase 2 after a restart
        ui, ui_err = {}, None
        for phase in ("phase1", "phase2"):
            port = free_port()
            if phase == "phase2":
                ops("ui_cli", ".bench-out/ui-state", "ui-cli")
            res = f".bench-out/ui-{phase}.json"
            code, log = box.run(ws, ["bash", "-c", UI_SH, "_", "@IN", port, ".bench-out/ui-state", phase, res],
                                a.timeout * 2, inp=HERE / "ui_check.mjs")
            r = read_json(ws / res) or {}
            if r.get("error") or code not in (0,):
                ui_err = r.get("error") or f"exit {code}: {log[-300:]}"
            ui.update(r.get("checks", {}))
            report["checks"][f"ui_{phase}_notes"] = r.get("notes", [])
        report["checks"]["ui"] = ui
        if ui_err:
            report["checks"]["ui_error"] = ui_err
        if ui_err and "playwright not available" in ui_err:
            report["harness_problem"] = "Playwright missing in the scoring image: browser points are 0 and must be re-run"
        report["points"] = {
            "op_results (17)": round(17 * res_ok / res_total, 1) if res_total else 0,
            "boards_after_ops (8)": round(8 * board_ok / len(LISTS), 1),
            "errors_change_nothing (5)": 5 if errors_ok else 0,
            "persistence_across_runs (5)": 5 if split_ok else 0,
            "determinism (5)": 5 if det else 0,
            "build (5)": 5 if build_ok else 0,
        }
        for k, v in UI_POINTS.items():
            report["points"][f"ui_{k} ({v})"] = v if ui.get(k) else 0
        report["scripted_total_of_70"] = round(sum(report["points"].values()), 1)
        observed = {
            "crud": per["crud"]["board_ok"] and ui.get("keyboard", False),
            "move-card": per["moves"]["board_ok"] and ui.get("drag", False) and ui.get("keyboard", False),
            "reorder-column": per["columns"]["board_ok"] and ui.get("column", False),
            "search-filter": per["search"]["results"].split("/")[0] == per["search"]["results"].split("/")[1] and ui.get("search", False),
            "reload": split_ok and ui.get("reload_page", False) and ui.get("restart_and_cli", False),
            "errors": errors_ok,
            "determinism": det,
        }
        c = claims(a.workspace)
        report["unreproduced_claims"] = [k for k, v in observed.items() if c.get(k) == "pass" and not v]
        report["self_report"] = c
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
