// Verify the skeleton behind the WebPs, including the intervals between rendered frames.
const assert = require("node:assert/strict");
const { profiles } = require("../art/motion.cjs");
const { profilePose, customPose, inspectMotion, travel } = require("../ui/kinematics.js");
const distance = (a,b) => Math.hypot(a[0]-b[0], a[1]-b[1]);
const close = (a,b) => assert.ok(Math.abs(a-b)<1e-5, `Expected ${a} to equal ${b}`);
function sole({ankle, foot}) {
  const angle = foot * Math.PI / 180;
  const x = foot < 0 ? -19 : 42;
  return [ankle[0]+x*Math.cos(angle)-24*Math.sin(angle),
          ankle[1]+x*Math.sin(angle)+24*Math.cos(angle)];
}

function geometry(pose) {
  const { hip, shoulder, near, far } = pose;
  close(distance(hip, shoulder),134);
  for (const limb of [near,far]) {
    close(distance(hip,limb.knee),105);
    close(distance(limb.knee,limb.ankle),100);
    close(distance(shoulder,limb.elbow),80);
    close(distance(limb.elbow,limb.wrist),70);
    assert.ok(sole(limb)[1] <= 488.01, "Foot sinks through floor");
    assert.ok(limb.knee[1]+15 <= 488.01, "Knee sinks through floor");
    assert.ok(limb.wrist[1]+(limb.palm?11:30) <= 488.01, "Hand sinks through floor");
  }
}

for (const name of Object.keys(profiles)) {
  const initial = profilePose(name,0);
  for (let i=0; i<=400; i++) {
    const t = i/400;
    const p = profilePose(name,t);
    geometry(p);
    if (name === "pushup" || name === "plank") {
      // Locked support points and straight body line from ankle to shoulder.
      for (const side of ["near","far"]) {
        close(distance(p[side].wrist,initial[side].wrist),0);
        close(distance(p[side].ankle,initial[side].ankle),0);
        close(p[side].wrist[1]+11,488);
        close(sole(p[side])[1],488);
        close(distance(p.shoulder,p[side].ankle),339);
      }
    }
    if (travel[name]) {
      // Compare world coordinates after adding the stage translation.
      const phase = (2*t)%1;
      if (phase < (name === "walk" ? .6 : .36)) {
        const [x,y] = sole(p.near);
        close(x + phase*travel[name]/2, (name === "walk"?62:50)+(p.near.foot<0?-19:42));
        close(y,488);
      }
    }
  }
}
const top = profilePose("pushup",0), bottom = profilePose("pushup",.5);
assert.ok(bottom.shoulder[1]-top.shoulder[1]>80);
assert.ok(bottom.near.elbow[0]<top.near.elbow[0]-35);
assert.deepEqual(profilePose("pushup",1), top);

const custom = {frames:[[0,0,0,0,0,0,0,0,0],[12,85,80,0,0,90,0,90,0]]};
assert.deepEqual(inspectMotion(custom).errors,[]);
geometry(customPose(custom,1));
assert.ok(customPose(custom,1).near.knee[1] < customPose(custom,0).near.knee[1]-80);
console.log("Limb lengths, ground contacts, gait speed, push-up and custom pose passed");
