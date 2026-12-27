// Run against the portfolio's Angular dev server with Tiny Harness available.
const assert = require("node:assert/strict");
const {chromium} = require("playwright");

async function main() {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: {width: 1350, height: 850} });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.setDefaultTimeout(8000);
  try {
    const path = "/tiny-harness-canvas-simulation";
    const url = process.env.CANVAS_URL || "http://127.0.0.1:4200" + path;
    await page.goto(new URL("/rag-agents", url).href);
    const harness = page.getByRole("link", {name: "tiny-harness", exact: true});
    await harness.waitFor();
    assert.equal(await harness.getAttribute("href"), path);
    const icon = await page.locator('link[rel="icon"]').getAttribute("href");
    await page.evaluate(() => { window.initialHeader = document.querySelector(".notes-navigation"); });
    async function checkPage() {
      await page.locator("#robot[data-action=idle]").waitFor();
      assert.equal(new URL(page.url()).pathname, path);
      assert.equal(await page.title(), "Tiny Harness");
      assert.equal(await page.locator("nav a[aria-current=page]").innerText(), "tiny-harness");
      assert.equal(await page.locator(".notes-navigation").count(), 1);
      assert.equal(await page.locator('link[rel="icon"]').getAttribute("href"), icon);
      assert.equal(await page.locator("#stage header button, #stage header #status").count(), 0);
      assert.equal(await page.locator(".stage-footer").evaluate(el => getComputedStyle(el).display), "none");
    }
    await harness.click();
    await checkPage();

    await page.goBack();
    await page.locator("#tiny-harness").waitFor({state:"detached"});
    await page.goForward();
    await checkPage();
    assert.ok(await page.evaluate(() => window.initialHeader === document.querySelector(".notes-navigation")));
    await page.goto(new URL("/", url).href);
    await checkPage();
    await page.goto(new URL("/canvas-agent/?source=bookmark#main", url).href);
    await checkPage();
    assert.equal(page.url(), new URL(path + "?source=bookmark#main", url).href);
    await page.goto(url);
    await checkPage();
    await page.reload();
    await checkPage();
    await page.route("**/canvas-agent/api/chat", route => {
      const events = Array.from({length:40}, (_, i) => ({trace: {kind:"model",title:"Step " + i}}));
      events.push({actions:["run"],motion:{loop:true},reply:"Running."});
      return route.fulfill({contentType:"application/x-ndjson",body:events.map(e => JSON.stringify(e)).join("\n")+"\n"});
    });
    await page.fill("#message","Test workflows");
    await page.press("#message","Enter");
    await page.locator(".details[open] li").last().waitFor();
    assert.match(await page.locator(".details[open] > summary").first().innerText(), /^Workflows/);
    await page.waitForFunction(() => {
      const pane = document.getElementById("transcript");
      return pane.scrollHeight > pane.clientHeight && pane.scrollHeight - pane.scrollTop - pane.clientHeight < 3;
    });
    await page.locator("#robot[data-action=run]").waitFor();
    assert.ok(await page.locator(".stage-footer").isHidden());
    await page.fill("#message","stop");
    await page.press("#message","Enter");
    await page.locator("#robot[data-action=idle]").waitFor();
    await page.locator('nav a[href="/rag-agents"]').click();
    await harness.click();
    await checkPage();
    assert.equal(await page.locator("#moves button").count(), Object.keys(require("../ui/motions/durations.js").durations).length);
    assert.deepEqual(errors, []);
    console.log("SPA navigation, shared favicon, stage header and live Workflows passed");
  } finally {
    await browser.close();
  }
}
main().catch(error => {console.error(error);process.exitCode=1;});
