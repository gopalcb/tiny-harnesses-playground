// Exercise a real model against a fault present only inside the first UI probe.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

async function main() {
  const browser = await chromium.launch();
  const page = await browser.newPage({viewport:{width:1320,height:860}});
  try {
    await page.goto(process.env.CANVAS_URL || "http://localhost:2030/");
    await page.evaluate(() => {
      // Simulate an incompatible host layout. Production probes stay unmodified.
      function interfere(event) {
        if (!event.target.matches?.("iframe.probe")) return;
        document.removeEventListener("load", interfere, true);
        const doc = event.target.contentDocument;
        doc.body.style.setProperty("min-width","1800px","important");
      }
      document.addEventListener("load", interfere, true);
    });
    const reports = [];
    page.on("request", req => {
      if (req.url().endsWith("/api/feedback")) {
        const { report } = req.postDataJSON();
        reports.push(report);
        console.log("Browser report", report.errors);
      }
    });
    const response = page.waitForResponse(r => r.url().endsWith("/api/chat"), {timeout: 255000});
    await page.locator("#message").fill("Give the robot a teal background. Fix any overflow by making the body fit the viewport.");
    await page.locator("#message").press("Enter");
    const events = (await (await response).text()).trim().split("\n").map(line => JSON.parse(line));
    const result = events.pop();
    console.log(result.reply, result.tools);
    assert.ok(reports[0].errors.some(message => message.includes("overflow")));
    assert.ok(reports.length >= 2 && !reports.at(-1).errors.length);
    assert.ok(result.canvas.attempts >= 2);
    const probes = events.filter(e => e.probe).map(e => e.probe.document);
    assert.notEqual(probes[0], result.canvas.document);
    await page.waitForFunction(doc => document.querySelector("#preview").srcdoc === doc, result.canvas.document);
    console.log("Live model corrected a browser-only failure.");
  } finally {
    const id = await page.evaluate(() => localStorage.getItem("canvas-agent.memory"));
    if (id) await page.request.delete(new URL("./api/memory",page.url()).href, {headers:{"X-Canvas-Memory":id}});
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
