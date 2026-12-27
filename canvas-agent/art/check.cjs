const sharp = require("sharp");
const assert = require("node:assert/strict");
const { join } = require("node:path");
const { durations } = require("./motion.cjs");
(async () => {
  for (const [name, seconds] of Object.entries(durations)) {
    const src = sharp(join(__dirname, "../ui/motions", name + ".webp"), { animated: true });
    const { width, pageHeight, delay, loop, hasAlpha } = await src.metadata();
    assert(hasAlpha && delay.length > 1, name);
    assert.equal(
      delay.reduce((a, b) => a + b),
      seconds * 1000,
      name,
    );
    assert.equal(loop, name === "idle" ? 0 : 1, name);
    const data = await src.extractChannel("alpha").raw().toBuffer();
    for (let i = 0; i < delay.length; i++) {
      const begin = i * width * pageHeight;
      for (let row = 0; row < pageHeight; row++) {
        const k = begin + row * width;
        assert(!data[k] && !data[k + width - 1], name + " clipped sides at " + i);
        if (!row || row === pageHeight - 1)
          assert(!data.subarray(k, k + width).some(Boolean), name + " clipped top/bottom at " + i);
      }
    }
    console.log(name, delay.length);
  }
})();
