#!/usr/bin/env node
// Headless interface. `round IN.json OUT.json` plays one hole from scripted swings and writes the result.
// Input: {"course": "meadow", "hole": 1, "preset": "calm", "wind": {...optional override}, "swings": [...]}
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { getHole, PRESETS } from "../src/holes.js";
import { playHole } from "../src/round.js";
import { caddie } from "../src/caddie.js";

function roundCmd(inPath, outPath) {
  const inp = JSON.parse(readFileSync(inPath, "utf8"));
  const preset = PRESETS[inp.preset ?? "calm"];
  if (!preset) throw new Error(`unknown preset ${inp.preset}`);
  const hole = getHole(inp.course, inp.hole);
  const res = playHole(hole, inp.swings ?? [], { wind: inp.wind ?? preset.wind, conditions: preset.conditions });
  for (const s of res.strokes) delete s.track;
  mkdirSync(dirname(outPath), { recursive: true });
  writeFileSync(outPath, JSON.stringify({ course: inp.course, preset: inp.preset ?? "calm", ...res }, null, 1) + "\n");
}

function caddieCmd(inPath, outPath) {
  const inp = JSON.parse(readFileSync(inPath, "utf8"));
  const preset = PRESETS[inp.preset ?? "calm"];
  const res = caddie(getHole(inp.course, inp.hole), inp.lie, inp.wind ?? preset.wind, preset.conditions);
  mkdirSync(dirname(outPath), { recursive: true });
  writeFileSync(outPath, JSON.stringify(res, null, 1) + "\n");
}

const [cmd, ...args] = process.argv.slice(2);
if ((cmd === "round" || cmd === "replay") && args.length === 2) roundCmd(...args);
else if (cmd === "caddie" && args.length === 2) caddieCmd(...args);
else { console.error("usage: golf.js round IN.json OUT.json"); process.exit(64); }
