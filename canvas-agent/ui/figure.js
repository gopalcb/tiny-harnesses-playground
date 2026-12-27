// The line figure and the robot share the same pose curves, floor and strides.
import { pose, profiles } from "./front-pose.js";
import { customPose, profilePose } from "./kinematics.js";
import { danceBeats, skeleton } from "./afterglow.js";

const radians = Math.PI / 180;
const rounded = n => Math.round(n * 10) / 10;
const point = p => p.map(rounded).join(",");
const line = (...points) => `<path d="M${points.map(point).join(" ")}"/>`;
const at = ([x, y], angle, drawing) =>
  `<g transform="translate(${point([x,y])}) rotate(${rounded(angle)})">${drawing}</g>`;
const swing = ([x,y], length, angle) =>
  [x + length * Math.sin(angle * radians), y + length * Math.cos(angle * radians)];

function head(face, shift = 0, nod = 0, open = 0) {
  const closed = face === "sleep";
  const eye = x => closed || (x > 0 && face === "wink")
    ? line([x-6, 5], [x+6, 5])
    : line([x, -4], [x, 5]);
  const mouths = {
    smile: "M-12 18Q0 30 12 18",
    laugh: "M-14 17H14Q0 38 -14 17Z",
    sad: "M-12 24Q0 12 12 24",
    angry: "M-27 -16L-9 -10M9 -10L27 -16",
    surprised: "M0 17V24",
    talk: `M-10 18Q0 ${18 + rounded(3 * open)} 10 18`,
  };
  const eyes = face === "side" ? eye(27) : eye(-16) + eye(16);
  const mouth = Object.hasOwn(mouths, face) ? `<path d="${mouths[face]}" stroke-width="6"/>` : "";
  return `<circle r="49" fill="#1e2129"/><g stroke="#79edd8" stroke-width="11">
    ${at([shift, nod], 0, eyes + mouth)}</g>`;
}

function side({ hip, shoulder, head: pitch, near, far }) {
  const lean = Math.atan2(shoulder[0]-hip[0], hip[1]-shoulder[1]) / radians;
  const center = swing(shoulder, -80, -lean);
  function limbs({knee, ankle, foot, elbow, wrist, palm}) {
    // Center the rounded stroke 7 units above the rig's heel and toe contacts.
    const sole = swing([0, 24], -7, foot);
    const leg = line(hip, knee, ankle) + at(ankle, foot,
      line([0, 0], sole) + line([sole[0]-19, sole[1]], [sole[0]+42, sole[1]]));
    const hand = palm ? line(wrist, [wrist[0], 481], [wrist[0]+31, 481]) : "";
    return leg + line(shoulder, elbow, wrist) + hand;
  }
  return outline("far", limbs(far), "#96aec6") +
    outline("figure", line(hip, center) + limbs(near) + at(center, pitch, head("side")));
}

function front(p) {
  const hip = [p.x, p.y];
  const shoulder = [0, -134 * p.height];
  const center = [0, -215 * p.height + p.nod];
  let legs = "", arms = "";
  for (const s of [-1, 1]) {
    const {lift, spread, kick, toe} = p.legs[s];
    const ankle = [s * (57 + spread), 481 - lift];
    const bend = kick + Math.max(0, p.y - 260 + lift) * .47;
    legs += line(hip, [(p.x + ankle[0])/2 + s*bend, (p.y + ankle[1])/2], ankle,
      swing(ankle, 26, s * (90 - toe)));

    // A line figure's arms meet at the spine. Retain the forearm and hand
    // angles from the wider robot, projecting its shoulder width into the elbow.
    const {upper, lower, wrist, reach = 1, point} = p.arms[s];
    const elbow = swing([s*50, shoulder[1]], 80, s*upper);
    const hand = swing(elbow, 80*reach, s*lower);
    const tip = swing(hand, (point ? 38 : 20)*reach, s*wrist);
    arms += line(shoulder, elbow, hand, tip);
  }
  const heart = p.heart ? `<path transform="translate(0 -95) scale(${rounded(p.heart)})"
    fill="#ff748d" stroke="none" d="M0 22C-55 -8 -15 -36 0 -15C15 -36 55 -8 0 22Z"/>` : "";
  return outline("figure", legs + at(hip, p.lean, line([0,0], center) + arms + heart +
    at(center, p.tilt, head(p.face, p.gaze * 1.6, p.nod, p.open))));
}

// A keyline separates overlapping limbs and preserves contrast on light sets.
function outline(id, drawing, ink = "#f0f5fc") {
  return `<defs><g id="${id}">${drawing}</g></defs>
    <use href="#${id}" stroke="#1e2129" stroke-width="20"/>
    <use href="#${id}" stroke="${ink}" stroke-width="14"/>`;
}

// Project the dance onto the normal figure's 481 ground line. Keep the same
// head, strokes and image bounds. Pan within the transparent frame on wide
// moves, and limit jump altitude only where fingertips would leave the frame.
function dance(t, remix, loop) {
  const rig = skeleton(t * danceBeats, remix, loop);
  const points = rig.limbs.flatMap(limb => [...limb.arm, ...limb.leg]);
  const scale = 1.72;
  const left = Math.min(...points.map(p => p[0] * scale), rig.head[0] * scale - 49);
  const right = Math.max(...points.map(p => p[0] * scale), rig.head[0] * scale + 49);
  const top = Math.max(...points.map(p => p[1] * scale), rig.head[1] * scale + 49);
  const dx = Math.max(-299 - left, Math.min(0, 299 - right));
  const ground = 481 + Math.max(0, top - 595);
  const project = ([x,y]) => [x * scale + dx, ground - y * scale];
  const limb = ({ arm, leg }) => line(...leg.map(project)) + line(...arm.map(project));
  const far = rig.facing > .15 ? 0 : 1;
  const face = rig.turn < -.5 ? '<circle r="49" fill="#1e2129"/>' :
    rig.turn < .5 ? `<g transform="scale(${Math.sign(rig.facing)} 1)">${head("side")}</g>`
      : head("idle", rig.facing * 11);
  return outline("far", limb(rig.limbs[far]), Math.abs(rig.facing) > .5 ? "#96aec6" : "#f0f5fc") +
    outline("figure", line(...[rig.hip, rig.waist, rig.shoulder, rig.head].map(project)) +
      limb(rig.limbs[1 - far]) + at(project(rig.head), rig.angle, face));
}

// Facing is applied once by the player. Only numeric coordinates from the
// motion plan reach the SVG.
export function figureSVG(name, t, plan) {
  const drawing = name === "dance" && plan?.dance ? dance(t, plan.dance, plan.loop)
    : name === "custom" ? side(customPose(plan, t))
    : Object.hasOwn(profiles, name) ? side(profilePose(name, t)) : front(pose(name, t));
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-310 -125 620 640" width="930" height="960"
    fill="none" stroke-linejoin="round" stroke-linecap="round">${drawing}</svg>`;
}
