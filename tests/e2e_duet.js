// The editor page for a duet: who sings each line (badge, buttons, a whole section), then an export with the transparent
// lyrics. Prints one JSON line with what it saw. Run by tests/test_k9.py.
const { chromium } = require("playwright");

(async () => {
  const [url, key, shot] = process.argv.slice(2);
  const out = { errors: [] };
  const browser = await chromium.launch();
  const pg = await browser.newPage({ viewport: { width: 1500, height: 950 } });
  pg.on("pageerror", (e) => out.errors.push("pageerror: " + e.message));
  pg.on("console", (m) => { if (m.type() === "error") out.errors.push("console: " + m.text()); });
  const project = () => pg.evaluate((k) => fetch("/api/project?key=" + encodeURIComponent(k),
    { headers: { "X-Bokin-Token": sessionStorage.getItem("bokin-token") } }).then((r) => r.json()), key);
  const roles = async () => (await project()).project.lines.map((l) => l.role).join(" ");
  const badges = () => pg.locator("#lines .singer").allTextContents();
  const saved = () => pg.waitForFunction(() => S.inflight === 0 && document.getElementById("saveState").textContent.startsWith("đã lưu"));
  try {
    await pg.goto(url);
    await pg.waitForSelector("#dirs li, #files");
    await pg.evaluate((k) => openProject(k), key);
    await pg.waitForSelector("#lines .chip");
    out.start = await badges();
    const before = await project();
    await pg.click("#lines .singer >> nth=0"); await saved();  // nam → nữ
    out.afterBadge = await roles();
    await pg.click("#undo"); await pg.waitForFunction((r) => S.rev !== r, before.project.revision + 1); await saved();
    out.afterUndo = await roles();
    await pg.click("#lines .line[data-line] >> nth=2 >> .chip >> nth=0");
    out.pressed = await pg.locator("#sing button[aria-pressed=true]").textContent();
    await pg.check("#singAll");
    await pg.click('#sing button[data-role="both"]'); await saved();
    out.afterSection = await roles();
    await pg.uncheck("#singAll");
    await pg.click('#sing button[data-role="female"]'); await saved();
    out.afterLine = await roles();
    const now = await project();
    out.timing = [before.project.timing_revision, now.project.timing_revision];
    out.badgeColour = await pg.evaluate(() => [...document.querySelectorAll("#lines .singer")].map((b) => getComputedStyle(b).color).slice(0, 3));
    if (shot) await pg.screenshot({ path: shot });
    await pg.click("#exportBtn");
    await pg.check("#expOverlay");
    await pg.click("#expGo");
    await pg.waitForFunction(() => /Xong|Chưa xuất|Đã dừng/.test(document.getElementById("expResult").textContent), null, { timeout: 420000 });
    out.result = await pg.locator("#expResult").textContent();
    if (shot) await pg.screenshot({ path: shot.replace(".png", "-xuat.png") });
  } catch (e) { out.errors.push(String(e)); }
  await browser.close();
  console.log(JSON.stringify(out));
})();
