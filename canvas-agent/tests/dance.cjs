const assert = require("node:assert/strict");
const { skeleton, danceDuration } = require("../ui/afterglow.js");
const { figureSVG } = require("../ui/figure.js");
const { score } = require("../ui/dance-music.js");
const mix = { steps: "BWLPWBPL", bpm:128, tone:"funk", melody:"32102", accents:"01324567" };
const frame = (t, dance) => figureSVG("dance", t, {dance});
assert.equal(danceDuration(mix), 30000);
assert.notEqual(frame(.05, mix), frame(.05, {...mix, steps:"LLWWBBBB"}));
assert.notEqual(frame(.05, mix), frame(.05, {...mix, accents:"41025367"}));
for (let i=0; i<8; i++) {
  const plan = {...mix, accents:String(i).repeat(8)};
  for (let tick=0; tick<=640; tick++) {
    const svg = frame(tick/640,plan);
    assert.match(svg,/viewBox="-310 -125 620 640"/);
    assert.match(svg,/<circle r="49"/);
    assert.doesNotMatch(svg,/NaN|undefined|Infinity|<image|<script|<rect/);
    const b=tick/10;
    if (b>=40 && b<=44) assert.deepEqual(skeleton(b,plan),skeleton(b));
  }
}

// The Web Audio buffer is just a mono Float32Array at synthesis time.
global.AudioBuffer = class {
  constructor({length}) {this.data = new Float32Array(length);}
  getChannelData() {return this.data;}
};
const samples = options => score({...mix,...options}).getChannelData(0);
const base = samples();
assert.equal(base.length, 30 * 32000);
assert.ok(base.every(n=>Number.isFinite(n) && Math.abs(n)<1));
assert.ok(base.some(n=>Math.abs(n)>.01));
for (const change of [{tone:"house"},{melody:"10231"},{accents:"43762105"}]) {
  const changed = samples(change);
  assert.ok(base.some((n,i)=>Math.abs(n-changed[i])>.01));
}
console.log("Dance frame, handstand contacts, score timing and music variations passed");

// Ensure the re-ordered combinations blend through the loop boundary and keep
// their floor contacts even when the cartwheel arrives on a different beat.
for (const order of ["34590187","28345607","89345127","69813457","08934517"]) {
  const remix={...mix,order};
  assert.deepEqual(skeleton(0,remix,true),skeleton(64,remix,true));
  let prev;
  for(let tick=0;tick<=3840;tick++) {
    const b=tick/60;
    const rig=skeleton(b,remix,true);
    const points=rig.limbs.flatMap(limb=>[...limb.arm,...limb.leg]);
    assert.ok(points.every(([x,y])=>Number.isFinite(x+y) && y>=-1));
    if(prev) points.forEach(([x,y],i)=>{
      assert.ok(Math.hypot(x-prev[i][0],y-prev[i][1])<55,order+" at beat "+b);
    });
    prev=points;
  }
  const cartwheel = skeleton(order.indexOf("5")*8+2,remix);
  for(const {arm} of cartwheel.limbs) assert.equal(arm[2][1],0);
}
const sounds = new Set();
for(const groove of ["half-time","shuffle","breakbeat","four-on-the-floor"]){
  const audio=samples({groove,order:"89345127",transpose:3});
  assert.equal(audio.length,base.length);
  assert.ok(audio.every(n=>Number.isFinite(n)&&Math.abs(n)<1));
  sounds.add(require("node:crypto").createHash("sha256").update(audio).digest("hex"));
}
assert.equal(sounds.size,4);
console.log("Reordered phrases, continuous joins, four distinct backing rhythms passed");
