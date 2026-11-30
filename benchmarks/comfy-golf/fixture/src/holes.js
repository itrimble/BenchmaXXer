// Courses and holes. Areas are tested in order; anything else is the hole's `outside` surface.
// In this prototype every surface plays the same (one bounce, then a roll).
export const COURSES = {
  meadow: {
    name: "Meadow Links",
    holes: [
      { id: "meadow-1", name: "Birch Corner", par: 3, tee: [0, 0], pin: [5, 112], outside: "rough",
        areas: [{ kind: "tee", shape: "rect", x0: -8, x1: 8, z0: -4, z1: 12 },
                { kind: "green", shape: "circle", cx: 2, cz: 110, r: 14 },
                { kind: "fairway", shape: "rect", x0: -12, x1: 12, z0: 12, z1: 95 }] },
      { id: "meadow-2", name: "Long Hedge", par: 4, tee: [0, 0], pin: [-10, 250], outside: "rough",
        areas: [{ kind: "tee", shape: "rect", x0: -8, x1: 8, z0: -4, z1: 12 },
                { kind: "green", shape: "circle", cx: -8, cz: 248, r: 16 },
                { kind: "fairway", shape: "rect", x0: -20, x1: 20, z0: 12, z1: 235 }] },
    ],
  },
};

export const PRESETS = {
  calm: { wind: { speed_mps: 0, toward_deg: 0 }, conditions: { roll_decel: 4.0, bounce_h: 0.35, bounce_v: 0.25 } },
  breezy: { wind: { speed_mps: 4, toward_deg: 270 }, conditions: { roll_decel: 4.0, bounce_h: 0.35, bounce_v: 0.25 } },
};

export function getHole(course, number) {
  const c = COURSES[course];
  if (!c) throw new Error(`unknown course ${course}`);
  const h = c.holes[number - 1];
  if (!h) throw new Error(`course ${course} has no hole ${number}`);
  return h;
}
