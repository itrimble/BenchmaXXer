// Swing input -> {power, accuracy}. Times in seconds, mouse positions in CSS pixels (y grows downwards).
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

// Three-click: click 1 starts the power meter, which rises 0 -> 1 in 1.0 s and falls back in 1.0 s (repeating).
// Click 2 sets power. The accuracy marker then sweeps from left to right and crosses centre 0.4 s after click 2;
// accuracy = clamp((t3 - t2 - 0.4) / 0.4, -1, 1): early is left (negative), late is right (positive).
export function threeClick(clicks) {
  if (!Array.isArray(clicks) || clicks.length !== 3 || !(clicks[0] <= clicks[1] && clicks[1] <= clicks[2])) {
    throw new Error("three_click needs three increasing click times");
  }
  const u = (clicks[1] - clicks[0]) % 2;
  const power = u <= 1 ? u : 2 - u;
  const accuracy = clamp((clicks[2] - clicks[1] - 0.35) / 0.4, -1, 1);
  return { power, accuracy };
}

// TrueSwing: samples [[t, x, y], ...] while the button is held. Pull the mouse down (backswing), then push it up.
// power = clamp((y_peak - y_start) / 300, 0, 1), where the peak is the first sample with the largest y.
// The forward stroke ends at the first sample after the peak with y <= y_start (or the last sample).
// accuracy = clamp((x_end - x_peak) / 150, -1, 1). A forward stroke slower than 0.6 s loses 20% of its power.
export function trueSwing(samples) {
  if (!Array.isArray(samples) || samples.length < 2) throw new Error("true_swing needs at least two samples");
  const [, , y0] = samples[0];
  let peak = 0;
  samples.forEach((s, i) => { if (s[2] > samples[peak][2]) peak = i; });
  let end = samples.length - 1;
  for (let i = peak + 1; i < samples.length; i++) if (samples[i][2] <= y0) { end = i; break; }
  let power = clamp((samples[peak][2] - y0) / 300, 0, 1);
  if (samples[end][0] - samples[peak][0] > 0.6) power *= 0.8;
  const accuracy = clamp((samples[end][1] - samples[peak][1]) / 150, -1, 1);
  return { power, accuracy };
}

export function swingToShot(swing) {
  if (swing.mode === "three_click") return threeClick(swing.clicks);
  if (swing.mode === "true_swing") return trueSwing(swing.samples);
  if (swing.mode === "direct") return { power: clamp(swing.power, 0, 1), accuracy: clamp(swing.accuracy, -1, 1) };
  throw new Error(`unknown swing mode ${swing.mode}`);
}
