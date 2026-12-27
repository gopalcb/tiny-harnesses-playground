// Check every gesture, including CSS-independent one-way loops and custom poses.
const assert = require("node:assert/strict");
const { figureSVG } = require("../ui/figure.js");
const { durations } = require("../ui/motions/durations.js");

for (const name of Object.keys(durations)) {
  const frames = Array.from({ length: 101 }, (_, i) => figureSVG(name, i / 100));
  assert.equal(frames[0], frames.at(-1), name + " must loop without a jump");
  assert.ok(new Set(frames).size > 10, name + " must animate");
  for (const svg of frames) {
    assert.match(svg, /viewBox="-310 -125 620 640"/);
    assert.match(svg, /<circle /);
    assert.doesNotMatch(svg, /NaN|undefined|Infinity|<image|<script/);
  }
}

const plan = { frames: [Array(9).fill(0), [0,90,90,0,0,90,0,90,0]] };
assert.notEqual(figureSVG("custom", 0, plan), figureSVG("custom", 1, plan));
// Mirroring belongs to the player for both characters.
assert.equal(figureSVG("custom", 1, plan), figureSVG("custom", 1, {...plan, facing:"left"}));
console.log("Line figure loops and custom pose passed");
