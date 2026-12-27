// Compare rendered frames, including two consecutive plays of the same WebP.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({
      viewport: { width: 1280, height: 800 },
      reducedMotion: "no-preference",
    });
    const folder = process.env.SCREENSHOT_DIR;
    await page.route("**/api/chat", route => route.fulfill({
      json: { reply: "Here goes!", actions: ["wave", "wave", "jump"] },
    }));
    if (folder) await mkdir(folder, { recursive: true });
    async function capture(name) {
      if (folder) await page.screenshot({ path: join(folder, name + ".png") });
    }
    await page.goto(process.env.CANVAS_URL || "http://localhost:2030");
    // Exercise the retained manual controls in this test only.
    await page.locator(".stage-footer").evaluate(el => { el.style.display = "flex"; });
    const stage = page.locator("#robot");
    const waitFor = (name) =>
      page.waitForFunction((value) => document.querySelector("#status").textContent === value, name);
    await page.waitForFunction(() => document.querySelector("#robot")?.currentSrc.startsWith("blob:"));
    assert.equal(await stage.getAttribute("data-character"), "figure");
    const start = await stage.screenshot();
    await page.waitForTimeout(750);
    assert(!start.equals(await stage.screenshot()), "idle animation did not move");
    await page.locator(".dock > [data-move=jump]").click();
    await waitFor("Jumping");
    await page.waitForTimeout(1750);
    assert.equal(await stage.getAttribute("data-action"), "jump");
    await page.locator("#message").fill("stop");
    await page.locator("#message").press("Enter");
    await waitFor("Idle");
    await page.locator("#character").selectOption("robot");
    await page.waitForFunction(() => document.querySelector("#robot").currentSrc.includes("idle.webp"));
    await page.locator("#message").fill("Wave twice, then jump");
    await page.locator("#send").click();
    await waitFor("Waving");
    const src = await stage.getAttribute("src");
    for (let i = 1; i <= 2; i++) {
      if (i === 2)
        await page.waitForFunction(
          (first) => document.querySelector("#robot").getAttribute("src") !== first,
          src,
        );
      await page.waitForTimeout(550);
      const frame = await stage.screenshot();
      await page.waitForTimeout(300);
      assert.equal(await page.locator("#status").textContent(), "Waving");
      assert(!frame.equals(await stage.screenshot()), "wave " + i + " did not move");
      await capture("wave-" + i);
    }
    await waitFor("Jumping");
    await page.waitForTimeout(760);
    await capture("jump");
    await waitFor("Idle");
    await page.locator("#more").click();
    const installed = await page.evaluate(async () => Object.keys((await import("/canvas-agent/motions/durations.js")).durations));
    assert.deepEqual(await page.locator("#moves button").evaluateAll(buttons => buttons.map(b => b.dataset.move)), installed);
    await page.locator('#moves [data-move="bow"]').click();
    await waitFor("Bowing");
    await page.locator("#motion").click();
    await waitFor("Paused");
    await page.locator('.dock > [data-move="heart"]').click();
    await waitFor("Love");
    assert.match(await stage.getAttribute("src"), /posters\/heart.webp/);
    await page.locator("#expand").click();
    assert(!(await page.locator("#conversation").isVisible()));
    await page.keyboard.press("Escape");
    assert(await page.locator("#conversation").isVisible());
    console.log("Playback and controls passed");
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
