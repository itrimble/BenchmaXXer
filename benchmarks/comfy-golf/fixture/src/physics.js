// Shot model (metres, seconds). +z down-range, +x right, +y up; ground is flat at y = 0.
export const DT = 1 / 120;
export const G = 9.81;
export const DRAG_K = 0.004;
export const ELEVATION = (24 * Math.PI) / 180;
export const DEFAULT_CONDITIONS = { roll_decel: 4.0, bounce_h: 0.35, bounce_v: 0.25 };

export function surfaceAt(hole, x, z) {
  for (const a of hole.areas) {
    if (a.shape === "rect" && x >= a.x0 && x <= a.x1 && z >= a.z0 && z <= a.z1) return a.kind;
    if (a.shape === "circle" && Math.hypot(x - a.cx, z - a.cz) <= a.r) return a.kind;
  }
  return hole.outside;
}

function fly(pos, vel, wind, track) {
  let [x, y, z] = pos;
  let [vx, vy, vz] = vel;
  for (;;) {
    const rx = vx - wind[0], ry = vy, rz = vz - wind[1];
    const s = Math.sqrt(rx * rx + ry * ry + rz * rz);
    vx += -DRAG_K * s * rx * DT;
    vy += (-G - DRAG_K * s * ry) * DT;
    vz += -DRAG_K * s * rz * DT;
    const nx = x + vx * DT, ny = y + vy * DT, nz = z + vz * DT;
    if (ny <= 0) {
      const f = y !== ny ? y / (y - ny) : 1;
      const c = [x + f * (nx - x), 0, z + f * (nz - z)];
      track.push(c);
      return { contact: c, vel: [vx, vy, vz] };
    }
    x = nx; y = ny; z = nz;
    track.push([x, y, z]);
  }
}

// lie: [x, z]. wind: {speed_mps, toward_deg} (direction the wind blows towards, clockwise from +z).
export function simulateShot(lie, power, accuracy, wind, hole, conditions = DEFAULT_CONDITIONS) {
  const c = { ...DEFAULT_CONDITIONS, ...conditions };
  const [lx, lz] = lie;
  const aim = Math.atan2(hole.pin[0] - lx, hole.pin[1] - lz);
  const az = aim + (6 * accuracy * Math.PI) / 180;
  const v0 = 22 + 30 * power;
  const vel = [v0 * Math.cos(ELEVATION) * Math.sin(az), v0 * Math.sin(ELEVATION), v0 * Math.cos(ELEVATION) * Math.cos(az)];
  const th = ((wind?.toward_deg ?? 0) * Math.PI) / 180;
  const w = [(wind?.speed_mps ?? 0) * Math.sin(th), (wind?.speed_mps ?? 0) * Math.cos(th)];
  const track = [[lx, 0, lz]];
  if (surfaceAt(hole, lx, lz) === "green") {
    // a putt: no flight, the ball rolls straight from the lie at 1 + 11 * power m/s
    const v = 1 + 11 * power, d = (v * v) / (2 * c.roll_decel);
    const rest = [lx + Math.sin(az) * d, lz + Math.cos(az) * d];
    track.push([rest[0], 0, rest[1]]);
    return { putt: true, landing: [lx, lz], carry_m: 0, lateral_drift_m: 0, roll_m: d, rest,
      surface: surfaceAt(hole, rest[0], rest[1]), track };
  }
  const first = fly([lx, 0, lz], vel, w, track);
  const landing = first.contact;
  const carry = Math.hypot(landing[0] - lx, landing[2] - lz);
  const rx = Math.cos(aim), rz = -Math.sin(aim);
  const drift = (landing[0] - lx) * rx + (landing[2] - lz) * rz;
  // one bounce on any surface, then fly to the second contact
  const v = [first.vel[0] * c.bounce_h, -c.bounce_v * first.vel[1], first.vel[2] * c.bounce_h];
  const second = fly(landing, v, w, track);
  // roll in a straight line until the ball stops
  const hs = Math.hypot(second.vel[0], second.vel[2]);
  const dist = (hs * hs) / (2 * c.roll_decel);
  const ux = hs > 0 ? second.vel[0] / hs : 0, uz = hs > 0 ? second.vel[2] / hs : 0;
  const rest = [second.contact[0] + ux * dist, second.contact[2] + uz * dist];
  track.push([rest[0], 0, rest[1]]);
  return {
    putt: false, landing: [landing[0], landing[2]], carry_m: carry, lateral_drift_m: drift, roll_m: dist, rest,
    surface: surfaceAt(hole, rest[0], rest[1]), track,
  };
}
