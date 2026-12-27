// Times are in seconds. Angles are absolute, measured outward from vertical.
export const profiles = {
  profile: 2.4,
  walk: 2.2,
  run: 1.5,
  pushup: 2.1,
  plank: 3,
  squat: 2.2,
  lunge: 2.3,
  kneel: 2.6,
  kick: 1.6,
  situp: 2.2,
};
const clamp = (v) => Math.max(0, Math.min(1, v));
const ease = (v) => 0.5 - 0.5 * Math.cos(Math.PI * clamp(v));
const cycle = (t) => Math.sin(t * 2 * Math.PI);
export function pose(action, t) {
  const a = ease(Math.min(t, 1 - t) * 4.4);
  const p = {
    x: 0,
    y: 260,
    tilt: 0,
    gaze: 0,
    nod: 0,
    open: 0,
    lean: 0,
    height: 1,
    face: "idle",
    shadow: 1,
    arms: {},
    legs: {},
  };
  for (const s of [-1, 1]) {
    p.arms[s] = { upper: 13, lower: 4, wrist: -5 };
    p.legs[s] = { lift: 0, spread: 0, kick: 0, toe: 0 };
  }
  function reach(s, upper, lower, wrist = lower, open = true, length = 1, point = false) {
    const arm = p.arms[s];
    arm.upper += (upper - arm.upper) * a;
    arm.lower += (lower - arm.lower) * a;
    arm.wrist += (wrist - arm.wrist) * a;
    arm.reach = 1 + (length - 1) * a;
    arm.open = open && a > 0.45;
    arm.point = point && a > 0.45;
  }
  const both = (...args) => [-1, 1].forEach((s) => reach(s, ...args));
  const beat = cycle(t * 3);
  if (a > 0.4) p.face = action;
  switch (action) {
    case "idle":
      p.height += 0.014 * cycle(2 * t);
      p.x = 3.5 * cycle(t);
      p.tilt = 1.3 * cycle(t);
      for (const s of [-1, 1]) p.arms[s].upper += 1.5 * cycle(2 * t) - s * cycle(t);
      break;
    case "wave":
      reach(1, 70 + 4 * beat, 162 + 19 * beat, 171 + 30 * beat);
      p.tilt = -10 * a;
      p.lean = -3 * a;
      break;
    case "jump": {
      const flight = clamp((t - 0.24) / 0.48);
      const air = 4 * flight * (1 - flight);
      const bend =
        32 *
        (Math.sin(Math.PI * clamp(t / 0.24)) ** 2 +
          0.72 * Math.sin(Math.PI * clamp((t - 0.72) / 0.28)) ** 2);
      p.y += bend - 105 * air;
      p.shadow -= 0.45 * air;
      for (const s of [-1, 1]) {
        p.legs[s] = {
          lift: air * (126 + s * 14),
          spread: air * 24,
          kick: air * 15,
          toe: air * (14 + s * 6),
        };
        reach(s, 18 + 64 * air, 26 + 86 * air, 24 + 100 * air);
      }
      break;
    }
    case "dance":
      p.x = 26 * beat * a;
      p.lean = 9 * beat * a;
      p.tilt = 10 * cycle(t * 6) * a;
      p.y += 15 * a * Math.abs(beat);
      for (const s of [-1, 1]) {
        reach(s, 58 + 38 * s * beat, 117 + 50 * s * beat, 115 + 60 * s * beat);
        p.legs[s].lift = 32 * a * Math.max(0, -s * beat);
        p.legs[s].spread = 20 * a;
      }
      break;
    case "clap":
      both(5, -138 + beat * 16, -163 + beat * 5, true, 0.78);
      p.nod = 3 * a * beat;
      break;
    case "bow":
      p.height -= 0.21 * a;
      p.nod = 8 * a;
      both(12, -14, -20, false);
      break;
    case "nod":
      p.nod = (4 + 5 * beat) * a;
      p.height -= 0.026 * a * (1 + beat);
      break;
    case "shake":
      p.gaze = 8 * beat * a;
      p.tilt = 6 * beat * a;
      p.lean = 2 * beat * a;
      break;
    case "think":
      p.tilt = 10 * a;
      p.gaze = -5 * a;
      p.nod = -3 * a;
      reach(1, 8, -146, -157, false, 1.08, true);
      reach(-1, 4, -100, -102, false);
      break;
    case "smile":
      p.tilt = 8 * a;
      p.height += 0.02 * a;
      both(21, 13, 8);
      break;
    case "sad":
      p.nod = 7 * a;
      p.tilt = 12 * a;
      p.height -= 0.058 * a;
      both(9, -6, -4, false);
      break;
    case "angry":
      p.lean = a * beat;
      p.nod = 4 * a;
      both(35, -54, -67, false);
      break;
    case "surprised":
      p.height += 0.045 * a;
      p.nod = -4 * a;
      both(19, -152, -168);
      break;
    case "laugh":
      p.height += 0.03 * a * cycle(t * 5);
      p.lean = 6 * a;
      p.tilt = -9 * a;
      both(12, -122, -110, false, 0.88);
      break;
    case "wink":
      p.tilt = -11 * a;
      reach(1, 48, 160, 164, false, 1, true);
      break;
    case "heart":
      both(19, -128, -113, false, 0.79);
      p.heart = a * (1 + 0.11 * beat);
      p.tilt = a * 5;
      break;
    case "point":
      reach(1, 76, 92, 92, false, 0.88, true);
      p.gaze = 6 * a;
      p.tilt = 5 * a;
      p.lean = -3 * a;
      break;
    case "shrug":
      both(19, 127, 106);
      p.tilt = 12 * a;
      p.nod = -3 * a;
      break;
    case "march":
    case "jog": {
      const fast = action === "jog";
      const stride = cycle(t * (fast ? 4 : 2));
      p.y += a * (fast ? 13 : 6) * Math.cos(t * 2 * Math.PI * (fast ? 8 : 4));
      p.lean = 4 * a * stride;
      p.x = a * stride * 10;
      for (const s of [-1, 1]) {
        const lift = a * Math.max(0, s * stride);
        p.legs[s] = {
          lift: (fast ? 72 : 42) * lift,
          spread: -10 * lift,
          kick: 3 * lift,
          toe: -12 * lift,
        };
        reach(
          s,
          20 - 10 * s * stride,
          (fast ? -66 : -10) + s * stride * 35,
          -20 + s * stride * 45,
          false,
          1 - 0.3 * Math.max(0, s * stride),
        );
      }
      break;
    }
    case "cheer":
      both(124 + 12 * beat, 160 + 9 * beat, 159 + 14 * beat);
      p.y += a * 14 * (beat + 1);
      break;
    case "sleep":
      p.tilt = -24 * a;
      p.height -= a * (0.045 + 0.018 * beat);
      both(8, -7, -4, false);
      break;
    case "talk":
      p.open = 5 * a * (1 + cycle(t * 6)) * 0.5;
      p.tilt = a * beat * 4;
      reach(1, 27, 84 + beat * 18, 91 + beat * 18, true, 0.82);
      reach(-1, 19, 6);
      break;
    case "stretch":
      both(147, 181, 193);
      p.lean = 9 * a * cycle(t);
      p.height += 0.04 * a;
      break;
  }
  return p;
}
