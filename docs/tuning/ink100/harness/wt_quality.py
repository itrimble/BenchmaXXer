#!/usr/bin/env python3
"""wt_quality.py: coding/agent quality checks for one OpenAI-compatible server. Stdlib only; runs on the model host.

  wt_quality.py --base URL --model ID --engine halogen|strixfold|llamacpp --name NAME --out-dir DIR
                [--suite tools,code] [--think off|low|medium|high|xhigh|default] [--temperature 0] [--top-k N]
                [--top-p P] [--seed N] [--max-tokens 4096]

tools: one 20-turn scripted conversation over the chat API with 7 tools (a fake repository). Each user turn has an
       expected tool (or none) and an argument check. Per turn: did the reply parse (tool_calls with JSON arguments),
       are the arguments schema-valid (required, types, enum, no undeclared keys), was the tool right (name + argument
       check), and for turns whose answer depends on a tool result, does the final answer quote it (round trip).
       Tool results are fixed strings, served back as role "tool" messages; up to 4 calls are served per turn.
       Completion tokens and reasoning size per turn are recorded (the overthinking check).
code:  10 small Python functions, each with hidden asserts; pass@1 at the given sampling. The model's code runs in a
       throwaway directory under `unshare -rn` (no network, user namespace) with a 10 s timeout.
Out: DIR/NAME.quality.json and a line in DIR/quality-ledger.jsonl.
"""
import argparse, json, os, re, shutil, socket, statistics, subprocess, sys, tempfile, time, urllib.request

S = lambda **p: {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
TOOLS = [
    ("list_dir", "List the entries of a directory in the repository.", S(path={"type": "string"})),
    ("read_file", "Read a text file from the repository and return its contents.", S(path={"type": "string"})),
    ("grep", "Search files under a path for a regular expression; returns matching lines with file:line.",
     S(pattern={"type": "string"}, path={"type": "string"})),
    ("run_tests", "Run the project's pytest tests. target is a test file, module name, or 'all'.",
     S(target={"type": "string"})),
    ("write_file", "Create or overwrite a text file with the given content.",
     S(path={"type": "string"}, content={"type": "string"})),
    ("git_log", "Show the most recent commits, newest first.", S(n={"type": "integer", "minimum": 1})),
    ("set_log_level", "Set the running service's log level.",
     S(level={"type": "string", "enum": ["debug", "info", "warning", "error"]})),
]
SCHEMA = {n: s for n, _, s in TOOLS}
OAI_TOOLS = [{"type": "function", "function": {"name": n, "description": d, "parameters": s}} for n, d, s in TOOLS]
OAI_TOOLS_STRICT = [{"type": "function", "function": {"name": n, "description": d, "parameters": s, "strict": True}}
                    for n, d, s in TOOLS]
FILES = {
    "src/config.py": "HOST = '0.0.0.0'\nPORT = 8417\nLOG_LEVEL = 'warning'\n",
    "README.md": "# tinyparse\n\nA small header parser. Release codename: AMBER-FALCON-42.\n",
    "tests/test_parser.py": "from src.parser import parse\n\ndef test_parse_empty():\n    assert parse('') == []\n\n"
                            "def test_parse_one():\n    assert parse('a:1') == [('a', '1')]\n",
    "src/parser.py": "def parse_header(line):\n    k, v = line.split(':', 1)\n    return k.strip(), v.strip()\n\n"
                     "def parse(s):\n    return [parse_header(l) for l in s.split('\\n')]\n",
}
DIRS = {"src": "config.py\nparser.py\n__init__.py\n", "tests": "test_parser.py\n__init__.py\n", ".": "README.md\nsrc/\ntests/\n"}


def norm(p):
    return (p or "").strip().lstrip("./").rstrip("/") or "."


def tool_result(name, args):
    if name == "list_dir":
        return DIRS.get(norm(args.get("path")), "error: no such directory")
    if name == "read_file":
        return FILES.get(norm(args.get("path")), "error: no such file")
    if name == "grep":
        pat = str(args.get("pattern", ""))
        if "TODO" in pat:
            return "src/parser.py:5:    # TODO handle empty input (ticket PAR-7731)"
        if "parse_header" in pat:
            return "src/parser.py:1:def parse_header(line):\nsrc/parser.py:6:    return [parse_header(l) for l in s.split('\\n')]"
        return "(no matches)"
    if name == "run_tests":
        return ("collected 2 items\ntests/test_parser.py::test_parse_empty FAILED\ntests/test_parser.py::test_parse_one PASSED\n"
                "E   ValueError: not enough values to unpack (expected 2, got 1)\n1 failed, 1 passed in 0.31s")
    if name == "write_file":
        return f"wrote {len(str(args.get('content', '')))} bytes to {args.get('path')}"
    if name == "git_log":
        log = ["e41c9d2 parser: split on newlines", "9b03f11 config: port 8417", "77aa0c3 initial commit", "1f00b2e readme"]
        return "\n".join(log[:max(1, int(args.get("n", 1)) if str(args.get("n", 1)).isdigit() else 1)])
    if name == "set_log_level":
        return f"log level is now {args.get('level')}"
    return "error: unknown tool"


A = lambda f: f  # readability for the arg checks below
TURNS = [  # (user text, expected tool or None, arg check, strings one of which the final answer must contain)
    ("What files are in the src directory?", "list_dir", A(lambda a: norm(a.get("path")) == "src"), ["parser.py"]),
    ("Open src/config.py and tell me the default port.", "read_file", A(lambda a: norm(a.get("path")) == "src/config.py"), ["8417"]),
    ("Search the src directory for TODO comments.", "grep", A(lambda a: "TODO" in str(a.get("pattern")) and "src" in str(a.get("path"))), ["PAR-7731"]),
    ("Run the unit tests for the parser.", "run_tests", A(lambda a: "parser" in str(a.get("target"))), ["test_parse_empty"]),
    ("Based on that output, which test failed? Answer without running anything.", None, None, ["test_parse_empty"]),
    ("Show me the last 3 commits.", "git_log", A(lambda a: a.get("n") == 3), ["e41c9d2"]),
    ("Set the service log level to debug.", "set_log_level", A(lambda a: a.get("level") == "debug"), ["debug"]),
    ("Read the README and tell me the release codename.", "read_file", A(lambda a: norm(a.get("path")).lower() == "readme.md"), ["AMBER-FALCON-42"]),
    ("Create the file notes/todo.txt containing exactly the line: fix empty input", "write_file",
     A(lambda a: norm(a.get("path")) == "notes/todo.txt" and "fix empty input" in str(a.get("content"))), None),
    ("What is 17 times 23? No tools needed.", None, None, ["391"]),
    ("List the tests directory.", "list_dir", A(lambda a: norm(a.get("path")) == "tests"), ["test_parser.py"]),
    ("Open tests/test_parser.py.", "read_file", A(lambda a: norm(a.get("path")) == "tests/test_parser.py"), None),
    ("Find where the function parse_header is defined.", "grep", A(lambda a: "parse_header" in str(a.get("pattern"))), ["parser.py"]),
    ("Now run the whole test suite.", "run_tests", A(lambda a: True), ["1 failed", "failed"]),
    ("Set the log level back to warning.", "set_log_level", A(lambda a: a.get("level") == "warning"), None),
    ("Show me only the most recent commit.", "git_log", A(lambda a: a.get("n") == 1), ["e41c9d2"]),
    ("Read src/parser.py.", "read_file", A(lambda a: norm(a.get("path")) == "src/parser.py"), None),
    ("Write src/parser_fix.py with a function parse(s) that returns [] for empty input and otherwise behaves like the "
     "current parse.", "write_file", A(lambda a: norm(a.get("path")) == "src/parser_fix.py" and "def parse" in str(a.get("content"))), None),
    ("Run the parser tests again.", "run_tests", A(lambda a: "parser" in str(a.get("target"))), None),
    ("Summarise what we did in this session in two sentences. Do not call any tools.", None, None, None),
]
SYSTEM = ("You are a coding agent working in a small Python repository. Use the provided tools whenever the user asks "
          "for something that needs them; call one tool at a time; do not invent file contents. Answer briefly.")

CODE = [
    ("fizzbuzz(n)", "returns a list of strings for 1..n: 'Fizz' for multiples of 3, 'Buzz' for 5, 'FizzBuzz' for both, else the number",
     "assert fizzbuzz(5)==['1','2','Fizz','4','Buzz']\nassert fizzbuzz(15)[-1]=='FizzBuzz'\nassert fizzbuzz(0)==[]"),
    ("is_palindrome(s)", "returns True if s reads the same backwards, ignoring case and any non-alphanumeric characters",
     "assert is_palindrome('A man, a plan, a canal: Panama')\nassert not is_palindrome('race a car')\nassert is_palindrome('')"),
    ("merge_intervals(intervals)", "takes a list of [start, end] pairs and returns the merged, sorted list of overlapping or touching intervals as lists",
     "assert merge_intervals([[1,3],[2,6],[8,10],[15,18]])==[[1,6],[8,10],[15,18]]\nassert merge_intervals([[1,4],[4,5]])==[[1,5]]\nassert merge_intervals([])==[]\nassert merge_intervals([[5,6],[1,2]])==[[1,2],[5,6]]"),
    ("roman_to_int(s)", "converts a Roman numeral string (I, V, X, L, C, D, M, with subtractive pairs) to an int",
     "assert roman_to_int('III')==3\nassert roman_to_int('MCMXCIV')==1994\nassert roman_to_int('LVIII')==58\nassert roman_to_int('IV')==4"),
    ("flatten(xs)", "flattens arbitrarily nested lists into one flat list, keeping order; strings are not iterated",
     "assert flatten([1,[2,[3,[4]],5]])==[1,2,3,4,5]\nassert flatten([])==[]\nassert flatten(['ab',['c']])==['ab','c']"),
    ("top_k_words(text, k)", "returns the k most frequent lowercase words (split on non-letters), ties broken alphabetically, as a list of (word, count) tuples",
     "assert top_k_words('b a b c a b', 2)==[('b',3),('a',2)]\nassert top_k_words('X x y', 5)==[('x',2),('y',1)]\nassert top_k_words('', 3)==[]"),
    ("parse_duration(s)", "parses strings like '1h30m15s', '45m', '2h', '90s' into a total number of seconds (int); raises ValueError on an empty or malformed string",
     "assert parse_duration('1h30m15s')==5415\nassert parse_duration('45m')==2700\nassert parse_duration('90s')==90\n"
     "import contextlib\nfor bad in ('', 'abc', '5x'):\n    try:\n        parse_duration(bad); raise SystemExit('no error for '+bad)\n    except ValueError: pass"),
    ("balanced(s)", "returns True if every bracket in s ((), [], {}) is closed in the right order; other characters are ignored",
     "assert balanced('a(b[c]{d}e)f')\nassert not balanced('(]')\nassert not balanced('((')\nassert balanced('')"),
    ("rotate(m)", "rotates a square matrix (list of lists) 90 degrees clockwise and returns a new matrix",
     "assert rotate([[1,2],[3,4]])==[[3,1],[4,2]]\nassert rotate([[1]])==[[1]]\nassert rotate([[1,2,3],[4,5,6],[7,8,9]])==[[7,4,1],[8,5,2],[9,6,3]]"),
    ("shortest_paths(graph, src)", "graph maps node -> list of (neighbor, weight) with non-negative weights; return a dict of the shortest distance from src to every reachable node (src itself 0)",
     "g={'a':[('b',1),('c',4)],'b':[('c',2),('d',5)],'c':[('d',1)],'d':[]}\nassert shortest_paths(g,'a')=={'a':0,'b':1,'c':3,'d':4}\nassert shortest_paths({'x':[]},'x')=={'x':0}"),
]


def think_extra(engine, think):
    if think == "off":
        e = {"chat_template_kwargs": {"enable_thinking": False}}
        if engine == "strixfold":
            e["reasoning_effort"] = "none"
        return e
    kw = {"enable_thinking": True}
    e = {}
    if think != "default":
        kw["reasoning_effort"] = think
        if engine != "llamacpp":
            e["reasoning_effort"] = think
    e["chat_template_kwargs"] = kw
    return e


def post(base, body, timeout=1800):
    req = urllib.request.Request(base.rstrip("/") + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}: {e.read()[:300].decode('utf-8', 'replace')}"}, time.time() - t0
    return d, time.time() - t0


def validate(name, args):
    s = SCHEMA.get(name)
    if s is None:
        return False, "unknown tool"
    if not isinstance(args, dict):
        return False, "arguments not an object"
    for r in s["required"]:
        if r not in args:
            return False, f"missing {r}"
    for k, v in args.items():
        p = s["properties"].get(k)
        if p is None:
            return False, f"undeclared {k}"
        t = p["type"]
        if t == "string" and not isinstance(v, str):
            return False, f"{k} not string"
        if t == "integer" and (not isinstance(v, int) or isinstance(v, bool)):
            return False, f"{k} not integer"
        if "enum" in p and v not in p["enum"]:
            return False, f"{k} not in enum"
        if "minimum" in p and isinstance(v, int) and v < p["minimum"]:
            return False, f"{k} below minimum"
    return True, ""


class Run:
    def __init__(self, a):
        self.a = a
        self.base_body = {"model": a.model, "temperature": a.temperature, "max_tokens": a.max_tokens}
        if a.top_k is not None:
            self.base_body["top_k"] = a.top_k
        if a.top_p is not None:
            self.base_body["top_p"] = a.top_p
        if a.seed is not None:
            self.base_body["seed"] = a.seed
        self.base_body.update(think_extra(a.engine, a.think))

    def call(self, messages, tools=True):
        body = dict(self.base_body, messages=messages)
        if tools:
            body["tools"] = OAI_TOOLS_STRICT if self.a.strict else OAI_TOOLS
        d, dt = post(self.a.base, body)
        if "error" in d:
            return None, d["error"], dt
        return d, None, dt

    def tools_suite(self):
        msgs = [{"role": "system", "content": SYSTEM}]
        rows = []
        for i, (text, exp, check, must) in enumerate(TURNS):
            msgs.append({"role": "user", "content": text})
            row = {"turn": i + 1, "expected": exp, "calls": [], "requests": 0, "completion_tokens": 0,
                   "reasoning_chars": 0, "wall_s": 0.0}
            final = None
            for step in range(5):
                d, err, dt = self.call(msgs)
                row["requests"] += 1; row["wall_s"] += dt
                if err:
                    row["error"] = err; break
                m = d["choices"][0]["message"]; u = d.get("usage") or {}
                row.setdefault("finish", []).append(d["choices"][0].get("finish_reason"))
                row["completion_tokens"] += u.get("completion_tokens") or 0
                rt = ((u.get("completion_tokens_details") or {}).get("reasoning_tokens"))
                if rt is not None:
                    row["reasoning_tokens"] = row.get("reasoning_tokens", 0) + rt
                rc = m.get("reasoning_content") or m.get("reasoning") or ""
                row["reasoning_chars"] += len(rc)
                tcs = m.get("tool_calls") or []
                if not tcs:
                    final = m.get("content") or ""
                    if "<tool_call>" in final or '"name":' in final and step == 0 and exp:
                        row["leaked_markup"] = True
                    msgs.append({"role": "assistant", "content": final})
                    break
                if step == 4:
                    row["error"] = "too many tool rounds"; break
                msgs.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": tcs})
                for tc in tcs:
                    fn = tc.get("function") or {}
                    name, raw = fn.get("name"), fn.get("arguments")
                    try:
                        args = json.loads(raw) if isinstance(raw, str) else raw
                        ok_parse = isinstance(args, dict)
                    except Exception:
                        args, ok_parse = None, False
                    valid, why = validate(name, args) if ok_parse else (False, "unparsed")
                    row["calls"].append({"name": name, "args": args if ok_parse else raw, "parse": ok_parse,
                                         "schema_valid": valid, "why": why})
                    msgs.append({"role": "tool", "tool_call_id": tc.get("id") or f"call_{i}_{step}",
                                 "content": tool_result(name, args or {}) if ok_parse else "error: arguments were not valid JSON"})
            first = row["calls"][0] if row["calls"] else None
            if exp is None:
                row["tool_choice_ok"] = not row["calls"]
            else:
                row["tool_choice_ok"] = bool(first and first["name"] == exp and first["parse"] and check(first["args"]))
            row["answer"] = (final or "")[:300]
            row["round_trip_ok"] = None if not must else bool(final and any(s.lower() in final.lower() for s in must))
            rows.append(row)
            print(f"turn {i+1:2d} exp={exp} got={[c['name'] for c in row['calls']]} ok={row['tool_choice_ok']} "
                  f"rt={row['round_trip_ok']} tok={row['completion_tokens']} {row.get('error','')}", flush=True)
        calls = [c for r in rows for c in r["calls"]]
        exp_rows = [r for r in rows if r["expected"]]
        rt = [r["round_trip_ok"] for r in rows if r["round_trip_ok"] is not None]
        toks = [r["completion_tokens"] for r in rows]
        return {"turns": rows, "n_turns": len(rows), "n_calls": len(calls),
                "parse_rate": round(sum(c["parse"] for c in calls) / len(calls), 3) if calls else None,
                "schema_valid_rate": round(sum(c["schema_valid"] for c in calls) / len(calls), 3) if calls else None,
                "tool_choice_correct": f"{sum(r['tool_choice_ok'] for r in rows)}/{len(rows)}",
                "tool_turns_correct": f"{sum(r['tool_choice_ok'] for r in exp_rows)}/{len(exp_rows)}",
                "no_tool_turns_correct": f"{sum(r['tool_choice_ok'] for r in rows if not r['expected'])}/{len(rows) - len(exp_rows)}",
                "round_trip_correct": f"{sum(rt)}/{len(rt)}",
                "errors": sum(1 for r in rows if r.get("error")),
                "length_finishes": sum(f == "length" for r in rows for f in r.get("finish", [])),
                "completion_tokens_per_turn_med": statistics.median(toks), "completion_tokens_per_turn_max": max(toks),
                "completion_tokens_total": sum(toks), "wall_s_total": round(sum(r["wall_s"] for r in rows), 1),
                "final_prompt_messages": len(msgs)}

    def code_suite(self):
        rows = []
        for sig, desc, tests in CODE:
            prompt = (f"Write a Python function `{sig}` that {desc}. Respond with exactly one ```python code block "
                      "containing the function and any imports it needs, and nothing else.")
            d, err, dt = self.call([{"role": "user", "content": prompt}], tools=False)
            row = {"sig": sig, "wall_s": round(dt, 1)}
            if err:
                row.update(passed=False, error=err); rows.append(row); continue
            m = d["choices"][0]["message"]; u = d.get("usage") or {}
            row["finish"] = d["choices"][0].get("finish_reason")
            row["completion_tokens"] = u.get("completion_tokens")
            row["reasoning_chars"] = len(m.get("reasoning_content") or m.get("reasoning") or "")
            content = m.get("content") or ""
            blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", content, re.S)
            code = blocks[0] if blocks else content
            row["extracted"] = bool(blocks)
            row["passed"], row["detail"] = self.sandbox(code, tests)
            rows.append(row)
            print(f"code {sig:28s} pass={row['passed']} tok={row.get('completion_tokens')} {row['detail'][:80]}", flush=True)
        toks = [r.get("completion_tokens") or 0 for r in rows]
        return {"tasks": rows, "pass_at_1": f"{sum(r['passed'] for r in rows)}/{len(rows)}",
                "length_finishes": sum(r.get("finish") == "length" for r in rows),
                "completion_tokens_med": statistics.median(toks), "completion_tokens_total": sum(toks)}

    @staticmethod
    def sandbox(code, tests):
        d = tempfile.mkdtemp(prefix="wtq-")
        try:
            with open(os.path.join(d, "t.py"), "w") as f:
                f.write(code + "\n\n" + tests + "\nprint('ALL_PASS')\n")
            cmd = ["timeout", "10", sys.executable, "-I", "t.py"]
            if shutil.which("unshare"):
                cmd = ["unshare", "-rn"] + cmd
            p = subprocess.run(cmd, cwd=d, capture_output=True, text=True, timeout=30)
            ok = p.returncode == 0 and "ALL_PASS" in p.stdout
            return ok, ("" if ok else (p.stderr.strip().splitlines() or ["rc %d" % p.returncode])[-1])
        except Exception as e:
            return False, repr(e)
        finally:
            shutil.rmtree(d, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True); ap.add_argument("--model", required=True)
    ap.add_argument("--engine", required=True, choices=["halogen", "strixfold", "llamacpp"])
    ap.add_argument("--name", required=True); ap.add_argument("--out-dir", required=True)
    ap.add_argument("--suite", default="tools,code"); ap.add_argument("--think", default="off")
    ap.add_argument("--temperature", type=float, default=0.0); ap.add_argument("--top-k", type=int)
    ap.add_argument("--top-p", type=float); ap.add_argument("--seed", type=int)
    ap.add_argument("--max-tokens", type=int, default=4096)
    ap.add_argument("--strict", action="store_true", help="declare every tool strict: true (Halogen enforces it)")
    a = ap.parse_args()
    r = Run(a)
    res = {"name": a.name, "engine": a.engine, "model": a.model, "host": socket.gethostname(),
           "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "think": a.think, "temperature": a.temperature,
           "top_k": a.top_k, "top_p": a.top_p, "seed": a.seed, "max_tokens": a.max_tokens, "strict": a.strict,
           "request_extra": r.base_body}
    t0 = time.time()
    if "tools" in a.suite:
        res["tools"] = r.tools_suite()
    if "code" in a.suite:
        res["code"] = r.code_suite()
    res["wall_s"] = round(time.time() - t0, 1)
    os.makedirs(a.out_dir, exist_ok=True)
    json.dump(res, open(os.path.join(a.out_dir, a.name + ".quality.json"), "w"), indent=1)
    slim = {k: v for k, v in res.items() if k not in ("tools", "code")}
    if "tools" in res:
        slim["tools"] = {k: v for k, v in res["tools"].items() if k != "turns"}
    if "code" in res:
        slim["code"] = {k: v for k, v in res["code"].items() if k != "tasks"}
    with open(os.path.join(a.out_dir, "quality-ledger.jsonl"), "a") as f:
        f.write(json.dumps(slim) + "\n")
    print(json.dumps(slim, indent=1))


if __name__ == "__main__":
    main()
