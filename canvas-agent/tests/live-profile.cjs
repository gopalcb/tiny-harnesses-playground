// Optional live prompts. Each turn exercises model selection and browser verification.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function main() {
  const browser = await chromium.launch();
  const page = await browser.newPage({viewport:{width:1330,height:850}});
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  try {
    await page.goto(process.env.CANVAS_URL || "http://localhost:2030/");
    const cases = [
      ["Walk", "walk", "right"],
      ["Run to the left", "run", "left"],
      ["Do two push-ups", "pushup"],
      ["Slowly lift your near knee while extending both arms forward, then return to standing. Use a side view.", "custom"],
    ];
    for (const [message, action, direction] of cases) {
      const response = page.waitForResponse(r => r.url().endsWith("/api/chat"), {timeout:260000});
      await page.locator("#message").fill(message);
      await page.locator("#message").press("Enter");
      const events = (await (await response).text()).trim().split("\n").map(JSON.parse);
      const result = events.pop();
      console.log(message, result.actions, result.motion, result.reply, result.runtime?.logs);
      try {
        assert.ok(!result.error && result.runtime?.errors.length === 0);
        if (action === "custom") {
          assert.ok(result.motion.frames.length >= 3);
          const {customPose} = await import("../ui/kinematics.js");
          const poses = result.motion.frames.map((_,i) => customPose(result.motion, i / (result.motion.frames.length-1)));
          assert.ok(poses.some(p => poses[0].near.knee[1]-p.near.knee[1] > 40 &&
            p.near.wrist[0]-p.shoulder[0] > 90 && p.far.wrist[0]-p.shoulder[0] > 90),
            "Lift the near knee while reaching both hands forward");
        }
        else assert.equal(result.actions[0], action);
        if (direction) assert.equal(result.motion.facing, direction);
        if (action === "pushup") assert.equal(result.motion.reps * result.actions.length, 2);
        await page.waitForFunction(name => document.querySelector("#robot").dataset.action === name, action, {timeout:3000});
        if (action === "pushup") assert.equal(result.motion.loop, false);
        if (direction) assert.equal(result.motion.loop, true);
        if (result.motion?.loop) {
          await page.waitForTimeout(2450);
          assert.equal(await page.locator("#robot").getAttribute("data-action"), action);
          await page.locator("#message").fill("stop");
          await page.locator("#message").press("Enter");
        }
        await page.waitForFunction(() => document.querySelector("#robot").dataset.action === "idle", null, {timeout:20000});
      } catch (e) {
        errors.push(message + ": " + e.message);
      }
    }
    assert.deepEqual(errors, []);
  } finally {
    const id = await page.evaluate(() => localStorage.getItem("canvas-agent.memory"));
    if (id) await page.request.delete(new URL("./api/memory", page.url()).href, { headers: {"X-Canvas-Memory": id} });
    await browser.close();
  }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
