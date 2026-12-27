// Run against the local app with Playwright and Chromium installed.
// Set SCREENSHOT_DIR to keep desktop and mobile captures.
const assert = require("node:assert/strict");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require("playwright");

const url = process.env.CANVAS_URL || "http://localhost:2030";
const screenshots = process.env.SCREENSHOT_DIR;

async function exercise(browser, name, viewport) {
  const mobile = name === "mobile";
  const page = await browser.newPage({
    viewport,
    isMobile: mobile,
    hasTouch: mobile,
    reducedMotion: "no-preference",
  });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/api/model/status", route => route.fulfill({
    json: { status: "running", model: "Example-Model" },
  }));
  // Movement tests exercise UI playback without depending on a particular model.
  await page.route("**/api/chat", route => {
    const { message } = route.request().postDataJSON();
    const actions = message === "hi" ? ["wave"] : ["jump"];
    return route.fulfill({ json: { reply: "Here goes!", actions, motion: {loop:false} } });
  });
  const input = page.locator("#message");
  const questions = page.locator("#transcript .question");
  const answers = page.locator("#transcript .answer");

  async function motion(action) {
    await page.waitForFunction(
      (expected) => {
        const img = document.querySelector("#robot");
        return (
          img?.complete &&
          img.naturalWidth > 0 &&
          img.naturalHeight > 0 &&
          img.dataset.action === expected && img.dataset.character === "figure" && img.src.startsWith("blob:")
        );
      },
      action,
      { timeout: 20_000 },
    );
  }

  async function checkLayout(state) {
    assert.ok(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `${name} has horizontal overflow`,
    );
    for (const selector of ["#robot", "#message", "#send"]) {
      const box = await page.locator(selector).boundingBox();
      assert.ok(
        box &&
          box.width &&
          box.height &&
          box.x >= -1 &&
          box.y >= -1 &&
          box.x + box.width <= viewport.width + 1 &&
          box.y + box.height <= viewport.height + 1,
        `${name} ${selector} outside viewport: ${JSON.stringify(box)}`,
      );
    }
    assert.ok(await page.locator(".stage-footer").isHidden());
    if (screenshots) await page.screenshot({ path: join(screenshots, `${name}-${state}.png`) });
  }

  async function send(text, action, index) {
    await input.fill(text);
    if (mobile) await page.locator("#send").tap();
    else await input.press("Enter");
    await motion(action);
    assert.equal(await questions.nth(index).innerText(), text);
    assert.ok((await answers.nth(index).innerText()).trim());
    assert.equal(await input.inputValue(), "");
  }

  await page.goto(url);
  await motion("idle");
  await page.locator('#model-status[data-status="running"]').waitFor();
  assert.equal(await page.locator("#model-name").textContent(), "Example-Model");
  assert.deepEqual(await page.locator("#composer button").evaluateAll(nodes => nodes.map(n => n.id)),
    ["clear", "memory", "send"]);
  assert.equal(await page.locator("#composer svg, #conversation header button").count(), 0);
  assert.deepEqual(await page.locator(".prompts button").allTextContents(), [
    "Dance like Michael Jackson", "Run to the left", "Do 20 push-ups", "Draw a night sky",
  ]);
  await checkLayout("idle");
  await input.fill("A draft");
  await page.locator("#memory").click();
  await page.locator("#memory-dialog button[autofocus]").click();
  assert.equal(await input.inputValue(), "A draft");
  assert.equal(await questions.count(), 0);
  await send("hi", "wave", 0);
  await checkLayout("wave");
  await motion("idle");
  await send("jump", "jump", 1);
  await motion("idle");
  await send("hi", "wave", 2);
  await page.locator("#clear").click();
  await motion("idle");
  assert.equal(await questions.count(), 0);
  assert.equal(await answers.count(), 0);
  assert.deepEqual(errors, []);
  await page.close();
  console.log(`${name} passed`);
}

async function main() {
  if (screenshots) await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch();
  try {
    await exercise(browser, "desktop", { width: 1440, height: 900 });
    await exercise(browser, "mobile", { width: 390, height: 844 });
    await require("./browser-feedback.cjs")(browser, url);
    await require("./profile-player.cjs")(browser, url);
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
