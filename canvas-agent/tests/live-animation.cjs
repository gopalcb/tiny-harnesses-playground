// Optional real-model loop. A new Playwright profile isolates and clears its own memory.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function main() {
  const browser = await chromium.launch();
  const page = await browser.newPage({viewport: {width: 1350, height: 880}, reducedMotion: "no-preference"});
  page.on("pageerror", e => console.error(e.message));
  page.on("response", r => {
    if (r.url().endsWith("/feedback")) console.log("Browser report", r.status());
  });
  async function ask(query) {
    const response = page.waitForResponse(r => r.url().endsWith("/api/chat"), {timeout: 260000});
    await page.locator("#message").fill(query);
    await page.locator("#message").press("Enter");
    const res = await response;
    const events = (await res.text()).trim().split("\n").map(line => JSON.parse(line));
    const result = events.pop();
    console.log(events.map(e => e.status || "probe"), result.reply, result.actions, result.memory,
      result.runtime?.animations);
    assert.equal(res.status(), 200);
    assert.ok(!result.error);
    await page.locator("#messages .answer").last().waitFor();
    return result;
  }
  try {
    await page.goto(process.env.CANVAS_URL || "http://localhost:2030/");
    const query = "Animate the robot gently floating up and down by 10px forever using CSS @keyframes. Keep it centered.";
    const first = await ask(query);
    assert.ok(first.canvas.source.robot);
    assert.ok(first.runtime.animations.some(a => a.changed));
    assert.ok(first.runtime.samples > 1);
    assert.ok(first.canvas.checks.every(c => c.errors.length === 0));
    await page.locator("#clear").click();
    await page.waitForFunction(() => document.querySelector("#robot").dataset.action === "idle");
    const replay = await ask(query);
    assert.equal(replay.memory, "exact");
    assert.deepEqual(replay.canvas.source, first.canvas.source);
    assert.ok(replay.runtime.samples > 1);
    await page.locator("#clear").click();
    const greeting = await ask("Hi!");
    assert.ok(greeting.actions.includes("wave"));
    assert.ok(greeting.runtime.actions.includes("wave"));
    console.log("Live animation, browser measurement, exact replay, and greeting passed");
  } finally {
    const id = await page.evaluate(() => localStorage.getItem("canvas-agent.memory"));
    if (id) await page.request.delete(new URL("./api/memory",page.url()).href, { headers: {"X-Canvas-Memory": id} });
    await browser.close();
  }
}
main().catch(e => { console.error(e); process.exitCode=1; });
