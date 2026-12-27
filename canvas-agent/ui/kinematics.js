// Profile coordinates share the front view's 620 × 640 frame and ground line.
// The artwork is authored in mechanical segments, never deformed as a bitmap.
import { profile } from "./profile.js";

const ground = 488;
const rad = Math.PI / 180;
const sin = a => Math.sin(a * rad);
const cos = a => Math.cos(a * rad);
const clamp = t => Math.max(0, Math.min(1, t));
const ease = t => (1 - cos(180 * clamp(t))) / 2;
const add = ([x,y], dx, dy) => [x + dx, y + dy];
const swing = (p, length, angle) => add(p, length * sin(angle), length * cos(angle));
const spine = (hip, lean) => add(hip, 134 * sin(lean), -134 * cos(lean));
const lerp = (a, b, f) => a + (b - a) * f;

// Two-link inverse kinematics, choosing the forward knee or trailing elbow.
function hinge([x,y], [u,v], upper, lower, side) {
  const dx = u - x, dy = v - y;
  const d = Math.hypot(dx,dy);
  const along = (upper**2 - lower**2 + d*d) / (2*d);
  const offset = side * Math.sqrt(Math.max(0, upper**2 - along**2));
  return [x + (along*dx + offset*dy) / d, y + (along*dy - offset*dx) / d];
}

function arm(shoulder, upper, bend) {
  const elbow = swing(shoulder, 80, upper);
  return { elbow, wrist: swing(elbow, 70, upper + bend) };
}

function stance(hip, ankle, foot = 0) {
  return { ankle, foot, knee: hinge(hip, ankle, 105, 100, 1) };
}

// Roll about the heel at contact and the toe on departure. x is the
// ankle's position if the foot were flat, so the support point stays put.
function contact(x, foot) {
  const pivot = foot < 0 ? -19 : 42;
  return [x + pivot * (1 - cos(foot)) + 24 * sin(foot),
          ground - pivot * sin(foot) - 24 * cos(foot)];
}

function arc(t, ...points) {
  while (points.length > 1) {
    points = points.slice(1).map(([x,y], i) =>
      [lerp(points[i][0], x, t), lerp(points[i][1], y, t)]);
  }
  return points[0];
}

// Two strides per clip. The player's ground speed matches the planted foot.
export const travel = { walk: 456, run: 940 };

function gait(name, t) {
  const running = name === "run";
  const phase = (2 * t) % 1;
  const duty = running ? .36 : .6;
  const stride = travel[name] / 2;
  const front = running ? 50 : 62;
  const heel = running ? -4 : -16;
  const toe = running ? 63 : 38;
  const bounce = cos(720 * (phase - (running ? .15 : .05)));
  const hip = [0, running ? 275 + 17 * bounce : 268 + 6 * bounce];
  const lean = running ? 16 + 2 * bounce : 4 + bounce;
  const shoulder = spine(hip, lean);
  function limb(u) {
    let ankle, foot;
    if (u < duty) {
      foot = heel * (1 - ease(u / .09)) + toe * ease((u / duty - .67) / .33);
      ankle = contact(front - u * stride, foot);
    } else {
      const s = (u - duty) / (1 - duty);
      const start = contact(front - stride * duty, toe);
      const end = contact(front, heel);
      if (running) {
        // Heel recovery, forward knee drive, then active strike under the hip.
        if (s < .43) ankle = arc(s / .43, start, [-140,406], [-163,326], [-85,331]);
        else ankle = arc((s - .43) / .57, [-85,331], [-5,336], [106,444], end);
        foot = toe + 20* Math.sin(Math.PI*s) - (toe - heel) * ease((s - .19) / .77);
      } else {
        ankle = arc(s, start, [-92,407], [19,417], [87,454], end);
        foot = lerp(toe, heel, ease((s - .06) / .85));
      }
    }
    const pump = cos(360 * (u - (running ? 0 : .035)));
    const upper = running ? -34 - 40 * pump : -6 - 24 * pump;
    const bend = running ? 83 - 12 * pump : 18 - 9 * pump;
    return { ...stance(hip, ankle, foot), ...arm(shoulder, upper, bend) };
  }
  return {hip, shoulder, head: lean * .26, near: limb(phase), far: limb((phase + .5) % 1)};
}

function plank(name, t) {
  // Pivot a rigid shoulder-to-ankle line around fixed toes. Solve the two
  // elbows independently with both palm support points locked to the floor.
  const down = name === "pushup" ? ease((t - .06) / .43) - ease((t - .55) / .39)
                                 : .035 * (1 - cos(360 * t));
  const foot = 73;
  const ankle = contact(-272, foot);
  const pitch = Math.asin((ankle[1] - lerp(330, 412, down)) / 339);
  const hip = add(ankle, 205 * Math.cos(pitch), -205 * Math.sin(pitch));
  const shoulder = spine(hip, 90 - pitch / rad);
  function limb(x) {
    const wrist = [x, ground - 11];
    return { ankle, knee: add(ankle, 100 * Math.cos(pitch), -100 * Math.sin(pitch)),
      foot, palm: true, wrist, elbow: hinge(shoulder, wrist, 80, 70, -1) };
  }
  return { hip, shoulder, head: 82 - pitch / rad, near: limb(80), far: limb(110) };
}

function exercise(name,t) {
  const f = ease((t - .04) / .41) - ease((t - .55) / .41);
  let hip = [0,260], lean = 2, head = 0;
  let front = 12, back = -12, toe = 0, lift = 0;
  let upper = -8, bend = 15;
  switch (name) {
    case "profile":
      lean += 1.1 * sin(360*t);
      upper += 2 * sin(360*t);
      break;
    case "squat":
      hip = [-60*f, 260+109*f];
      lean += 32*f;
      head = 7*f;
      upper += 92*f;
      break;
    case "lunge":
    case "kneel": {
      const kneel = name === "kneel";
      hip = [-20*f, 260+(kneel ? 108 : 95)*f];
      lean += (kneel ? -1 : 16)*f;
      front += 95*ease(f/.8);
      back -= (kneel ? 176 : 180)*f;
      toe = 74*f;
      lift = 18*sin(180*clamp(f/.8));
      upper += 9*f;
      bend += 97*f;
      break;
    }
    case "kick":
      hip = [-10*f,260+5*f];
      lean -= 13*f;
      head = 2*f;
      upper -= 16*f;
      bend += 111*f;
      break;
    case "situp":
      hip = [-4,446];
      lean = -88 + 101*f;
      head = lean + 17;
      front = 163;
      back = 140;
      upper = 111 - 39*f;
      bend = 14;
      break;
  }
  const shoulder = spine(hip, lean);
  function limb(side) {
    const near = side === 1;
    const ankle = near ? [front,464-lift] : contact(back,toe);
    let leg = stance(hip, ankle, near ? 0 : toe);
    if (near && name === "kick") {
      const drive = ease((t-.12)/.32)-ease((t-.59)/.32);
      const extend = ease((t-.31)/.15)-ease((t-.52)/.16);
      const knee = swing(hip,105, 9.8 + 92.2*drive);
      leg = {knee, ankle:swing(knee,100,-2 + 99*extend), foot:-23*extend};
    }
    return {...leg, ...arm(shoulder, upper + side * (name === "situp" ? 5 : 9), bend)};
  }
  return {hip, shoulder, head, near:limb(1), far:limb(-1)};
}

export function profilePose(name,t) {
  if (Object.hasOwn(travel,name)) return gait(name,t);
  if (name === "pushup" || name === "plank") return plank(name,t);
  return exercise(name,t);
}

// Custom moves are numeric joint programs. No model markup is interpolated.
export function customPose({frames}, t) {
  const u = clamp(t) * (frames.length - 1);
  const i = Math.min(Math.floor(u), frames.length - 2);
  const values = frames[i].map((v,k) => lerp(v, frames[i+1][k], ease(u-i)));
  const [lean, thigh1, knee1, thigh2, knee2, arm1, bend1, arm2, bend2] = values;
  const hip = [0,0], shoulder = spine(hip, lean);
  function limb(thigh,bend,upper,elbow) {
    const knee = swing(hip,105,thigh);
    return {knee, ankle:swing(knee,100,thigh-bend),foot:0,...arm(shoulder,upper,elbow)};
  }
  const near = limb(thigh1,knee1,arm1,bend1);
  const far = limb(thigh2,knee2,arm2,bend2);
  const floor = l => Math.max(l.ankle[1]+24,l.knee[1]+15,l.wrist[1]+30,l.elbow[1]+12);
  const offset = ground - Math.max(24,floor(near),floor(far),shoulder[1]+48);
  for (const p of [hip,shoulder, ...[near,far].flatMap(l=>[l.knee,l.ankle,l.elbow,l.wrist])]) p[1] += offset;
  return {hip, shoulder, head:lean*.55, near,far};
}

export function customSVG(motion,t) {
  const svg = profile(customPose(motion,t));
  return motion.facing === "left"
    ? svg.replace("</defs>", '</defs><g transform="scale(-1 1)">').replace("</svg>", "</g></svg>")
    : svg;
}

export function inspectMotion(motion) {
  const errors = new Set();
  const span = motion.frames.length - 1;
  const start = customPose(motion,0);
  const peaks = {near:{knee:0,reach:0,lift:0},far:{knee:0,reach:0,lift:0}};
  for (let i=0;i<=span*4;i++) {
    const p = customPose(motion,i/(span*4));
    for (const side of ["near","far"]) {
      const limb = p[side], peak = peaks[side];
      peak.knee = Math.max(peak.knee,start[side].knee[1]-limb.knee[1]);
      peak.reach = Math.max(peak.reach,limb.wrist[0]-p.shoulder[0]);
      peak.lift = Math.max(peak.lift,start[side].wrist[1]-limb.wrist[1]);
      for (const [x,y] of [limb.knee,limb.ankle,limb.elbow,limb.wrist]) {
        if (!Number.isFinite(x+y) || Math.abs(x)>268 || y< -90)
          errors.add("Limb extends outside the frame. Reduce the reach or torso angle.");
      }
    }
  }
  if (motion.frames.every(row=>row.every((value,j)=>value===motion.frames[0][j])))
    errors.add("The poses are identical. Vary the joint angles to show movement.");
  const logs = [`Checked ${span*4+1} poses for joint reach and ground contact.`];
  for (const [side, peak] of Object.entries(peaks)) {
    logs.push(`${side}: knee raised ${Math.round(peak.knee)} units (105 to hip height from standing), hand reached ${Math.round(peak.reach)} forward of shoulder (150 at full extension), hand rose ${Math.round(peak.lift)} units.`);
  }
  return {errors:[...errors],logs};
}
