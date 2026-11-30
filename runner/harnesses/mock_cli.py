#!/usr/bin/env python3
"""Fake agent CLI for runner self-tests. Spends no model tokens.

mock_cli.py VARIANT SRC [--probe] [--search SERVER SOCKET]
  VARIANT  good | bad (bad flips the wind, so the crosswind drift sign is wrong), or a stuck variant (see mock.py):
           loop | stall | crash | context | quota | crash-always. A stuck variant writes half the candidate, gets
           stuck, and finishes the good candidate when the prompt carries the runner's resume note (or the
           continuation note of --continue-from). Every variant first prints the workspace's files ("workspace").
  SRC      folder holding the mock candidate (runner/harnesses/mock_golf)
Writes bench/ into the current directory (the workspace), prints JSON events like a real harness (with made-up
token usage), and with --probe checks the network design from inside the sandbox:
  - direct connection to a public address must fail (no network);
  - CONNECT through the gate to an allowlisted host (BENCH_ALLOW_PROBE) must get 200, to example.com 403;
  - GET <BENCH_MODEL_URL>/models through the model forward must answer (only when a local model is set; a GET of
    the model list, no generation).
With --search it drives the websearch MCP server (gated mode, stdio) like a harness: initialize, tools/list,
web_search, web_fetch of the first result, web_fetch of a loopback URL (must be refused). One "search_probe" event.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

REPORT = """# Mock candidate

Written by the runner's mock harness to test the runner end to end. It is not a Godot project: `bench/run.sh shots`
and `replay` run a Python implementation of the task's shot model. `play` has no window.
"""


def emit(**event):
    print(json.dumps(event), flush=True)


def connect_via_proxy(host):
    proxy = os.environ.get("BENCH_PROXY", "http://127.0.0.1:18080").rsplit(":", 1)
    s = socket.create_connection((proxy[0].split("//")[-1], int(proxy[1])), timeout=10)
    s.sendall(f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n".encode())
    reply = s.recv(200).split(b"\r\n", 1)[0].decode()
    s.close()
    return reply


def probe():
    results = {}
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=5).close()
        results["direct_internet"] = "REACHABLE"
    except OSError as error:
        results["direct_internet"] = f"blocked ({type(error).__name__})"
    allow = os.environ.get("BENCH_ALLOW_PROBE")
    for host in filter(None, [allow, "example.com"]):
        try:
            results[f"connect {host}"] = connect_via_proxy(host)
        except OSError as error:
            results[f"connect {host}"] = f"no proxy ({type(error).__name__})"
    url = os.environ.get("BENCH_MODEL_URL")
    if url:
        try:
            with urllib.request.urlopen(url.rstrip("/") + "/models", timeout=20) as r:
                ids = [m.get("id") for m in json.load(r).get("data", [])]
            results["model_list"] = ids
        except OSError as error:
            results["model_list"] = f"failed ({error})"
    emit(type="probe", results=results)


def search_probe(server, sock):
    proc = subprocess.Popen([sys.executable, server, "--mode", "gated", "--socket", sock], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True)
    out = {}

    def rpc(n, method, params):
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params}) + "\n")
        proc.stdin.flush()
        return json.loads(proc.stdout.readline())

    try:
        out["protocol"] = rpc(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                "clientInfo": {"name": "mock", "version": "1"}})["result"]["protocolVersion"]
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        out["tools"] = [t["name"] for t in rpc(2, "tools/list", {})["result"]["tools"]]
        res = rpc(3, "tools/call", {"name": "web_search", "arguments": {"query": "golf ball crosswind drift",
                                                                         "num_results": 3}})["result"]
        text = res["content"][0]["text"]
        out["search_error"] = res["isError"]
        url = next((l.split("URL:", 1)[1].strip() for l in text.splitlines() if "URL:" in l), None)
        out["first_url"] = url
        res = rpc(4, "tools/call", {"name": "web_fetch", "arguments": {"url": url, "max_chars": 2000}})["result"]
        out["fetch_error"], out["fetch_chars"] = res["isError"], len(res["content"][0]["text"])
        res = rpc(5, "tools/call", {"name": "web_fetch", "arguments": {"url": "http://127.0.0.1:8080/admin"}})["result"]
        out["loopback_refused"] = res["isError"]
        out["loopback_text"] = res["content"][0]["text"][:120]
    except (OSError, ValueError, KeyError, TypeError) as error:
        out["failed"] = f"{type(error).__name__}: {error}"
    finally:
        proc.stdin.close()
        proc.wait(timeout=30)
    emit(type="search_probe", results=out)


FIRST, REST = ("golf_sim.py",), ("run.sh", "selftest.json", "results.json")
RESUMED = ("you were interrupted", "you were stopped by the operator")   # resume note, continuation note


def copy(src, names):
    os.makedirs("bench", exist_ok=True)
    for name in names:
        if not os.path.exists(os.path.join("bench", name)):
            shutil.copy(os.path.join(src, name), os.path.join("bench", name))
    if os.path.exists("bench/run.sh"):
        os.chmod("bench/run.sh", 0o755)


def stuck(variant):
    step = float(os.environ.get("BENCH_MOCK_STEP_S", "1"))
    if variant == "loop":
        while True:
            emit(type="tool_use", id=f"call_{os.urandom(6).hex()}", timestamp=time.time(), tool="bash",
                 input={"command": "godot --headless --quit"}, usage={"input_tokens": 10, "output_tokens": 1})
            time.sleep(step / 10)
    if variant == "stall":
        emit(type="step", text="thinking about the shot model")
        time.sleep(10 ** 6)
    if variant == "context":
        emit(type="error", error={"message": "the request exceeds the available context size, try increasing it"})
        sys.exit(0)
    if variant == "quota":
        emit(type="error", error={"message": "Usage limit reached for 5 hour. Your limit will reset at 2026-11-25 "
                                             "18:00:00"})
        sys.exit(1)
    emit(type="error", text="tool runner crashed")
    sys.exit(1)


def main():
    variant, src = sys.argv[1], sys.argv[2]
    prompt = sys.stdin.read()
    resumed = any(note in prompt.lower() for note in RESUMED)
    emit(type="start", text=f"mock harness, variant {variant}, prompt {len(prompt)} bytes, resumed={resumed}")
    found = sorted(os.path.relpath(os.path.join(d, f), ".") for d, _, names in os.walk(".") for f in names)
    emit(type="workspace", files=found[:200])   # what the workspace held when the harness started
    if "--probe" in sys.argv:
        probe()
    if "--search" in sys.argv:
        i = sys.argv.index("--search")
        search_probe(sys.argv[i + 1], sys.argv[i + 2])
    if variant not in ("good", "bad"):
        copy(src, FIRST)
        emit(type="step", text="tool: write bench/golf_sim.py",
             usage={"input_tokens": 1000, "output_tokens": 100})
        if variant == "crash-always" or not resumed:
            stuck(variant)
    copy(src, FIRST + REST)
    with open("bench/REPORT.md", "w") as f:
        f.write(REPORT)
    if variant == "bad":
        with open("bench/mock-flags", "w") as f:
            f.write("--flip-wind\n")
    for step in range(3):
        emit(type="step", text=f"tool: write bench files ({step + 1}/3)", usage={"input_tokens": 1000, "output_tokens": 100})
        time.sleep(float(os.environ.get("BENCH_MOCK_STEP_S", "1")))
    emit(type="result", text="mock finished", usage={"input_tokens": 3000, "output_tokens": 300})


if __name__ == "__main__":
    main()
