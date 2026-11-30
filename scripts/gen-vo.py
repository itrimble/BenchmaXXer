#!/usr/bin/env python3
"""Write dialogue lines to WAV with the local Kokoro weights on CPU.

The sheet is a JSON list of {"id", "voice", "text"} or a CSV with those
headers. Voice names resolve to files under the model directory. A missing
voice file is an error, so this script does not download weights. Torch is
imported only while synthesizing, and only after the process is pinned to CPU.

--serve PATH listens on an absolute Unix socket and answers POST /speak with a
mono 24 kHz WAV. It does not bind a TCP port. The sandbox reaches it through
relay.py on 127.0.0.1:18082, and only the pinned English voices in VOICES are accepted: each voice file is
checked against its SHA-256 before first use. --check-voices verifies all of them and exits non-zero if any is
missing or changed.
"""
import argparse
import csv
import io
import json
import os
import re
import socket
import sys
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

# Pinned before any library can see the GPU. ROCm reports itself as CUDA.
os.environ["CUDA_VISIBLE_DEVICES"] = ""

MODEL = Path.home() / "models/extras/kokoro-82m"
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
RATE = 24000
CEILING = 0.89
# The sandbox can ask for these names only. Adding a file on disk does not widen the set, and a file whose hash
# differs is refused. American (a) and British (b) English only: other languages need G2P packages not installed.
# hexgrad/Kokoro-82M at f3ff3571791e39611d31c381e3a41a3af07b4987: SHA-256 from that commit's LFS records; accent,
# gender and the overall grade (an estimate of training-data quality and quantity) from its VOICES.md.
VOICES = {
    "af_alloy": ("6d877149dd8b348fbad12e5845b7e43d975390e9f3b68a811d1d86168bef5aa3", "American", "female", "C"),
    "af_aoede": ("c03bd1a4c3716c2d8eaa3d50022f62d5c31cfbd6e15933a00b17fefe13841cc4", "American", "female", "C+"),
    "af_bella": ("8cb64e02fcc8de0327a8e13817e49c76c945ecf0052ceac97d3081480e8e48d6", "American", "female", "A-"),
    "af_heart": ("0ab5709b8ffab19bfd849cd11d98f75b60af7733253ad0d67b12382a102cb4ff", "American", "female", "A"),
    "af_jessica": ("cdfdccb8cc975aa34ee6b89642963b0064237675de0e41a30ae64cc958dd4e87", "American", "female", "D"),
    "af_kore": ("8bfbc512321c3db49dff984ac675fa5ac7eaed5a96cc31104d3a9080e179d69d", "American", "female", "C+"),
    "af_nicole": ("c5561808bcf5250fe8c5f5de32caf2d94f27e57e95befdb098c5c85991d4c5da", "American", "female", "B-"),
    "af_nova": ("e0233676ddc21908c37a1f102f6b88a59e4e5c1bd764983616eb9eda629dbcd2", "American", "female", "C"),
    "af_river": ("e149459bd9c084416b74756b9bd3418256a8b839088abb07d463730c369dab8f", "American", "female", "D"),
    "af_sarah": ("49bd364ea3be9eb3e9685e8f9a15448c4883112a7c0ff7ab139fa4088b08cef9", "American", "female", "C+"),
    "af_sky": ("c799548aed06e0cb0d655a85a01b48e7f10484d71663f9a3045a5b9362e8512c", "American", "female", "C-"),
    "am_adam": ("ced7e284aba12472891be1da3ab34db84cc05cc02b5889535796dbf2d8b0cb34", "American", "male", "F+"),
    "am_echo": ("8bcfdc852bc985fb45c396c561e571ffb9183930071f962f1b50df5c97b161e8", "American", "male", "D"),
    "am_eric": ("ada66f0eefff34ec921b1d7474d7ac8bec00cd863c170f1c534916e9b8212aae", "American", "male", "D"),
    "am_fenrir": ("98e507eca1db08230ae3b6232d59c10aec9630022d19accac4f5d12fcec3c37a", "American", "male", "C+"),
    "am_liam": ("c82550757ddb31308b97f30040dda8c2d609a9e2de6135848d0a948368138518", "American", "male", "D"),
    "am_michael": ("9a443b79a4b22489a5b0ab7c651a0bcd1a30bef675c28333f06971abbd47bd37", "American", "male", "C+"),
    "am_onyx": ("e8452be16cd0f6da7b4579eaf7b1e4506e92524882053d86d72b96b9a7fed584", "American", "male", "D"),
    "am_puck": ("dd1d8973f4ce4b7d8ae407c77a435f485dabc052081b80ea75c4f30b84f36223", "American", "male", "C+"),
    "am_santa": ("7f2f7582fa2b1f160e90aafe6d0b442a685e773608b6667e545d743b073e97a7", "American", "male", "D-"),
    "bf_alice": ("d292651b6af6c0d81705c2580dcb4463fccc0ff7b8d618a471dbb4e45655b3f3", "British", "female", "D"),
    "bf_emma": ("d0a423deabf4a52b4f49318c51742c54e21bb89bbbe9a12141e7758ddb5da701", "British", "female", "B-"),
    "bf_isabella": ("cdd4c37003805104d1d08fb1e05855c8fb2c68de24ca6e71f264a30aaa59eefd", "British", "female", "C"),
    "bf_lily": ("6e09c2e481e2d53004d7e5ae7d3a325369e130a6f45c35a6002de75084be9285", "British", "female", "D"),
    "bm_daniel": ("fc3fce4e9c12ed4dbc8fa9680cfe51ee190a96444ce7c3ad647549a30823fc5d", "British", "male", "D"),
    "bm_fable": ("d44935f3135257a9064df99f007fc1342ff1aa767552b4a4fa4c3b2e6e59079c", "British", "male", "C"),
    "bm_george": ("f1bc812213dc59774769e5c80004b13eeb79bd78130b11b2d7f934542dab811b", "British", "male", "C"),
    "bm_lewis": ("b5204750dcba01029d2ac9cec17aec3b20a6d64073c579d694a23cb40effbd0e", "British", "male", "D+"),
}
ALLOWED_VOICES = frozenset(VOICES)
_VERIFIED = set()
MAX_TEXT = 400
MAX_BODY = 4096


def load_sheet(path):
    path = Path(path)
    text = path.read_text()
    if path.suffix.lower() == ".json":
        rows = json.loads(text)
        if not isinstance(rows, list):
            raise SystemExit("JSON sheet must be a list")
    else:
        rows = list(csv.DictReader(text.splitlines()))
    clean = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise SystemExit(f"row {index} is not an object")
        line_id = str(row.get("id", "")).strip()
        voice = str(row.get("voice", "")).strip() or "af_heart"
        spoken = str(row.get("text", "")).strip()
        if not ID.fullmatch(line_id):
            raise SystemExit(f"row {index} has an unsafe id {line_id!r}")
        if not spoken:
            raise SystemExit(f"row {index} ({line_id}) has no text")
        if "/" in voice or voice.startswith("."):
            raise SystemExit(f"row {index} voice must be a file name, not a path")
        clean.append({"id": line_id, "voice": voice, "text": spoken})
    if len({row["id"] for row in clean}) != len(clean):
        raise SystemExit("duplicate id in the sheet")
    return clean


def voice_file(model_dir, voice):
    path = Path(model_dir) / "voices" / f"{voice}.pt"
    if not path.is_file():
        raise SystemExit(f"voice file is not installed: {path}")
    return path


def file_sha256(path):
    import hashlib
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def pinned_voice_file(model_dir, voice):
    """The voice file for a pinned name, checked against its SHA-256 once per process."""
    if voice not in VOICES:
        raise ValueError(f"voice {voice!r} is not pinned")
    path = Path(model_dir) / "voices" / f"{voice}.pt"
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"voice file is not installed: {voice}")
    if voice not in _VERIFIED:
        if file_sha256(path) != VOICES[voice][0]:
            raise ValueError(f"voice file does not match its pin: {voice}")
        _VERIFIED.add(voice)
    return path


def voice_problems(model_dir):
    """Every pinned voice that is missing or differs from its pin. Empty means all are ready."""
    problems = []
    for name in sorted(VOICES):
        try:
            pinned_voice_file(model_dir, name)
        except ValueError as error:
            problems.append(str(error))
    return problems


def voice_list():
    return [{"name": name, "accent": accent, "gender": gender, "grade": grade}
            for name, (_sha, accent, gender, grade) in sorted(VOICES.items())]


def plan(rows, out_dir, model_dir):
    out_dir = Path(out_dir)
    return [{"id": row["id"], "text": row["text"], "voice": voice_file(model_dir, row["voice"]),
             "wav": out_dir / f"{row['id']}.wav"} for row in rows]


def peak_normalize(samples, ceiling=CEILING):
    peak = 0.0
    for sample in samples:
        peak = max(peak, abs(float(sample)))
    if peak == 0.0 or peak <= ceiling:
        return [float(sample) for sample in samples]
    scale = ceiling / peak
    return [float(sample) * scale for sample in samples]


def wav_bytes(samples, rate=RATE):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        frames = bytearray()
        for sample in samples:
            clipped = max(-1.0, min(1.0, sample))
            frames += int(clipped * 32767).to_bytes(2, "little", signed=True)
        handle.writeframes(frames)
    return buf.getvalue()


def write_wav(path, samples, rate=RATE):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(wav_bytes(samples, rate))


class Speaker:
    """One CPU Kokoro model, loaded on the first line and reused after that."""

    def __init__(self, model_dir):
        self.root = Path(model_dir)
        self.model = None
        self.pipelines = {}
        self.np = None

    def _load(self):
        if self.model is not None:
            return
        import numpy as np
        import torch
        from kokoro import KPipeline
        from kokoro.model import KModel

        self.np = np
        self.pipeline_cls = KPipeline
        torch.set_default_device("cpu")
        self.model = KModel(repo_id="hexgrad/Kokoro-82M", config=str(self.root / "config.json"),
                            model=str(self.root / "kokoro-v1_0.pth")).to("cpu").eval()

    def samples(self, text, voice_name):
        self._load()
        path = pinned_voice_file(self.root, voice_name) if voice_name in VOICES else voice_file(self.root, voice_name)
        lang = path.name[0]
        if lang not in self.pipelines:
            self.pipelines[lang] = self.pipeline_cls(lang_code=lang, repo_id="hexgrad/Kokoro-82M",
                                                     model=self.model, device="cpu")
        chunks = []
        for result in self.pipelines[lang](text, voice=str(path), speed=1):
            if result.audio is None:
                continue
            chunks.append(result.audio.detach().cpu().numpy())
        if not chunks:
            raise RuntimeError(f"no audio for {voice_name}")
        return peak_normalize(self.np.concatenate(chunks).tolist())

    def wav(self, text, voice_name):
        return wav_bytes(self.samples(text, voice_name))


def synthesize(jobs, model_dir):
    """Run Kokoro on CPU. Imported here so planning and tests stay off the GPU."""
    speaker = Speaker(model_dir)
    for job in jobs:
        name = job["voice"].name
        voice_name = name[:-3] if name.endswith(".pt") else name
        job["wav"].parent.mkdir(parents=True, exist_ok=True)
        job["wav"].write_bytes(speaker.wav(job["text"], voice_name))
        print(job["wav"])


def socket_path(path):
    """An absolute filesystem path. This server does not listen on TCP."""
    path = Path(path)
    text = str(path)
    if not path.is_absolute() or "\x00" in text or "\n" in text:
        raise SystemExit("voice socket path must be an absolute file path")
    if path.is_symlink():
        raise SystemExit("refusing to bind a symlink")
    if not path.parent.is_dir():
        raise SystemExit("voice socket directory does not exist")
    return path


class UnixHTTPServer(HTTPServer):
    address_family = socket.AF_UNIX
    allow_reuse_address = False

    def server_bind(self):
        if os.path.exists(self.server_address):
            os.unlink(self.server_address)
        old = os.umask(0o077)
        try:
            self.socket.bind(self.server_address)
        finally:
            os.umask(old)
        self.server_address = self.socket.getsockname()


class SpeakHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, payload):
        self._send(code, "application/json", json.dumps(payload).encode())

    def do_GET(self):
        if self.path.split("?", 1)[0] != "/voices":
            self._json(404, {"error": "not found"})
            return
        self._json(200, {"voices": sorted(ALLOWED_VOICES), "details": voice_list(), "device": "cpu", "rate": RATE,
                         "source": "hexgrad/Kokoro-82M VOICES.md (grade = training-data quality estimate)"})

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/speak":
            self._json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._json(400, {"error": "bad content length"})
            return
        if length <= 0 or length > MAX_BODY:
            self._json(413, {"error": "body is empty or too large"})
            return
        try:
            payload = json.loads(self.rfile.read(length))
        except ValueError:
            self._json(400, {"error": "body is not json"})
            return
        if not isinstance(payload, dict):
            self._json(400, {"error": "body must be an object"})
            return
        voice_name = str(payload.get("voice") or "af_heart")
        text = payload.get("text")
        if voice_name not in ALLOWED_VOICES:
            self._json(400, {"error": "voice is not installed; GET /voices lists the ones that are"})
            return
        if not isinstance(text, str) or "\x00" in text or not text.strip() or len(text) > MAX_TEXT:
            self._json(400, {"error": f"text must be 1 to {MAX_TEXT} characters"})
            return
        try:
            wav = self.server.synth(text.strip(), voice_name)
        except Exception as error:
            sys.stderr.write(f"speak failed: {type(error).__name__}: {error}\n")
            self._json(500, {"error": "synthesis failed"})
            return
        sys.stderr.write(f"speak voice={voice_name} chars={len(text.strip())} bytes={len(wav)}\n")
        self._send(200, "audio/wav", wav)


def bind_server(sock_path, synth):
    """Listen on voice.sock. The bind uses the file name, because a long run directory exceeds the AF_UNIX limit."""
    path = socket_path(sock_path)
    here = os.getcwd()
    os.chdir(path.parent)
    try:
        httpd = UnixHTTPServer(path.name, SpeakHandler)
    finally:
        os.chdir(here)
    httpd.synth = synth
    return httpd


def serve(sock_path, model_dir):
    speaker = Speaker(model_dir)
    httpd = bind_server(sock_path, speaker.wav)
    httpd.serve_forever()


def ask(sock_path, method, url_path, payload=None):
    """One HTTP request over an AF_UNIX socket. Used by tests and --ask."""
    body = b"" if payload is None else json.dumps(payload).encode()
    lines = [f"{method} {url_path} HTTP/1.1", "Host: localhost", "Connection: close"]
    if payload is not None:
        lines.append("Content-Type: application/json")
        lines.append(f"Content-Length: {len(body)}")
    raw = ("\r\n".join(lines) + "\r\n\r\n").encode() + body
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    conn.settimeout(180)
    conn.connect(str(sock_path))
    try:
        conn.sendall(raw)
        data = b""
        while True:
            chunk = conn.recv(65536)
            if not chunk:
                break
            data += chunk
    finally:
        conn.close()
    head, _, rest = data.partition(b"\r\n\r\n")
    status = int(head.split()[1])
    headers = {}
    for line in head.decode("iso-8859-1").split("\r\n")[1:]:
        key, _, value = line.partition(":")
        headers[key.lower()] = value.strip()
    if "content-length" in headers:
        rest = rest[:int(headers["content-length"])]
    return status, rest, headers.get("content-type", "")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sheet", type=Path, nargs="?")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--model-dir", type=Path, default=MODEL)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--serve", type=Path, help="listen on this absolute Unix socket; POST /speak returns a WAV")
    parser.add_argument("--ask", type=Path, help="send one line to a running --serve socket and write the WAV")
    parser.add_argument("--text")
    parser.add_argument("--voice", default="af_heart")
    parser.add_argument("--check-voices", action="store_true", help="verify every pinned voice file and exit")
    args = parser.parse_args()
    if args.check_voices:
        problems = voice_problems(args.model_dir)
        for problem in problems:
            print(problem)
        print(f"{len(VOICES) - len(problems)} of {len(VOICES)} pinned voices ready")
        sys.exit(1 if problems else 0)
    if args.serve:
        if args.sheet or args.dry_run or args.ask:
            sys.exit("--serve does not take a sheet")
        serve(args.serve, args.model_dir)
        return
    if args.ask:
        if not args.text or not args.out:
            sys.exit("--ask needs --text and --out")
        status, body, ctype = ask(args.ask, "POST", "/speak", {"text": args.text, "voice": args.voice})
        if status != 200 or ctype != "audio/wav":
            sys.exit(f"speak failed: {status} {body[:200]!r}")
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_bytes(body)
        print(args.out)
        return
    if not args.sheet or not args.out:
        sys.exit("a sheet and --out are required")
    jobs = plan(load_sheet(args.sheet), args.out, args.model_dir)
    if args.dry_run:
        for job in jobs:
            print(f"{job['id']}\t{job['voice'].name}\t{job['wav']}")
        return
    synthesize(jobs, args.model_dir)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)
