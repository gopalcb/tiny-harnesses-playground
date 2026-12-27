// Optional end-to-end check. Requires a running model with tool calling enabled.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

async function main() {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1360, height: 850 } });
  try {
    const errors = [];
    const feedback = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("response", res => {
      if (res.url().endsWith("/api/feedback")) feedback.push(res);
    });
    await page.goto(process.env.CANVAS_URL || "http://localhost:2030/");
    // Exercise the retained manual controls in this test only.
    await page.locator(".stage-footer").evaluate(el => { el.style.display = "flex"; });
    const input = page.locator("#message");
    const frame = page.frameLocator("#preview");
    async function edit(message) {
      const response = page.waitForResponse(r => r.url().endsWith("/api/chat"), { timeout: 255000 });
      const start = feedback.length;
      await input.fill(message);
      await input.press("Enter");
      const res = await response;
      assert.equal(res.status(), 200);
      const events = (await res.text()).trim().split("\n").map(line => JSON.parse(line));
      const { canvas, reply } = events.pop();
      assert.ok(events.some(e => e.probe), "Expected the model or cache to request browser feedback");
      console.log(events.map(e => e.status || "probe"), reply);
      assert.ok(canvas);
      assert.ok(canvas.checks.every(check => !check.errors.length));
      await page.waitForFunction(doc => document.getElementById("preview").srcdoc === doc, canvas.document);
      assert.ok(feedback.length > start && feedback.slice(start).every(res => res.ok()));
      await frame.locator("img#robot").waitFor();
      await page.waitForFunction(() => document.getElementById("preview")
        .contentDocument?.querySelector("img#robot")?.naturalWidth > 0);
      const box = await page.locator("#preview").boundingBox();
      assert.ok(Math.abs(box.width - canvas.checks[0].width) <= 1);
      assert.ok(Math.abs(box.height - canvas.checks[0].height) <= 1);
      return canvas;
    }
    // The WebP contains transparent margins. Test the robot's center on both viewports.
    const center = ({ robot, width }) => (robot.x + robot.width / 2) / width;
    const first = await edit("Change the canvas background to a blue gradient and put the robot on the right.");
    assert.ok(first.checks.every(check => center(check) > .60));
    assert.match(first.source.css, /gradient/i);
    const second = await edit("Keep the same background but move the robot to the left.");
    assert.ok(second.checks.every(check => center(check) < .40));
    assert.match(second.source.css, /gradient/i);
    await page.locator("#view-source").click();
    assert.equal(await page.locator("#source").innerText(), second.document);
    await page.locator("#view-source").click();
    await page.locator('[data-move="wave"]').first().click();
    await page.waitForFunction(() => document.querySelector("#robot").dataset.action === "wave"
      && document.querySelector("#preview").contentDocument.querySelector("img#robot").src.startsWith("blob:"));
    await page.locator("#reset-canvas").click();
    assert.ok(await page.locator("#robot").isVisible());
    assert.ok(await page.locator("#preview").isHidden());
    assert.deepEqual(errors, []);
    console.log("Preview, follow-up, code, animation and reset passed");
  } finally {
    const id = await page.evaluate(() => localStorage.getItem("canvas-agent.memory"));
    if (id) await page.request.delete(new URL("./api/memory",page.url()).href, {headers:{"X-Canvas-Memory":id}});
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
