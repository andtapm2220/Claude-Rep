// Prueba de humo con la extensión REAL cargada en Chromium: manifest, content scripts,
// almacenamiento del perfil y la orden "fill". Se omite si este Chromium no admite extensiones.
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const os = require("node:os");
const fs = require("node:fs");
const { chromium } = require("playwright");

const EXT = path.join(__dirname, "..");
const PROFILE = { first_name: "Ana", last_name: "Prueba Ejemplo", email: "ana.prueba@example.com", phone: "+591 70000000" };

test("la extensión cargada rellena una página usando el perfil guardado", async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "jobext-"));
  let ctx;
  try {
    ctx = await chromium.launchPersistentContext(dir, {
      channel: "chromium",
      headless: true,
      args: [`--disable-extensions-except=${EXT}`, `--load-extension=${EXT}`],
    });
  } catch (e) {
    return t.skip("este Chromium no pudo cargar la extensión: " + e.message.split("\n")[0]);
  }
  try {
    let sw = ctx.serviceWorkers()[0];
    if (!sw) sw = await ctx.waitForEvent("serviceworker", { timeout: 10000 }).catch(() => null);
    if (!sw) return t.skip("no apareció el service worker de la extensión");

    await sw.evaluate((p) => chrome.storage.local.set({ profile: p }), PROFILE);

    const page = await ctx.newPage();
    // Los content scripts solo corren en http(s): se sirve el fixture por HTTP local.
    const http = require("node:http");
    const html = fs.readFileSync(path.join(__dirname, "fixtures", "lever.html"));
    const srv = http.createServer((_, res) => { res.setHeader("content-type", "text/html"); res.end(html); });
    await new Promise((r) => srv.listen(0, "127.0.0.1", r));
    try {
      await page.goto(`http://127.0.0.1:${srv.address().port}/`);
      await page.waitForTimeout(500);
      await sw.evaluate(async () => {
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        await chrome.tabs.sendMessage(tab.id, { type: "fill" });
      });
      await page.waitForFunction(() => document.querySelector('[name="email"]').value !== "", null, { timeout: 5000 });
      assert.strictEqual(await page.inputValue('[name="name"]'), "Ana Prueba Ejemplo");
      assert.strictEqual(await page.inputValue('[name="email"]'), "ana.prueba@example.com");
      assert.strictEqual(await page.inputValue('[name="phone"]'), "+591 70000000");
    } finally {
      srv.close();
    }
  } finally {
    await ctx.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
