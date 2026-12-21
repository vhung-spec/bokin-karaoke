// Drives the editor page in Chromium like a staff member: new song from files, tap along while it plays, drag a
// syllable on the waveform, undo, reload. Prints one JSON line with what it saw. Run by tests/test_editor.py.
const { chromium } = require("playwright");

(async () => {
  const [url, key] = process.argv.slice(2);
  const out = { errors: [] };
  const browser = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required"] });
  const pg = await browser.newPage({ viewport: { width: 1500, height: 950 } });
  pg.on("pageerror", (e) => out.errors.push("pageerror: " + e.message));
  pg.on("console", (m) => { if (m.type() === "error") out.errors.push("console: " + m.text()); });
  const project = () => pg.evaluate((k) => fetch("/api/project?key=" + encodeURIComponent(k),
    { headers: { "X-Bokin-Token": sessionStorage.getItem("bokin-token") } }).then((r) => r.json()), key);
  try {
    await pg.goto(url);
    out.hashGone = !pg.url().includes("#t=");
    await pg.waitForSelector("#dirs li");
    await pg.click('#dirs li:has-text("nhac")');
    await pg.waitForSelector('#files tbody tr:has-text("loi.txt")');
    await pg.waitForFunction(() => document.getElementById("curDir").textContent.includes("nhac"));
    for (const row of await pg.locator("#files tbody tr").all()) {
      const name = (await row.locator("td").first().textContent()).trim();
      await row.locator("select").selectOption(name === "dem.wav" ? "backing" : name === "loi.txt" ? "lyrics" : "");
    }
    out.chosen = await pg.evaluate(() => Object.keys(chosenFiles()).sort().join(","));
    await pg.fill("#newTitle", "Bài bấm tay");
    await pg.click("#create");
    await pg.waitForSelector("#lines .chip", { timeout: 30000 });
    out.chips = await pg.locator("#lines .chip").count();
    out.literalHtml = await pg.locator("#lines .chip", { hasText: "<i>bên</i>" }).count();
    out.injected = await pg.locator("#lines i").count();
    // tap along while it plays
    await pg.click("#lines .chip >> nth=0");
    await pg.keyboard.press("Space");
    await pg.waitForTimeout(1500);
    for (let i = 0; i < out.chips; i++) { await pg.keyboard.press("t"); await pg.waitForTimeout(350); }
    await pg.keyboard.press("Space");
    await pg.waitForFunction(() => document.getElementById("saveState").textContent.startsWith("đã lưu"));
    let p = await project();
    const toks = p.project.lines.flatMap((l) => l.tokens);
    out.tappedStarts = toks.filter((t) => t.start_ms !== null).length;
    out.tapSource = toks[0].source;
    out.increasing = toks.every((t, i) => i === 0 || t.start_ms > toks[i - 1].start_ms);
    // drag the first syllable's start 12 px left
    const first = toks[0];
    const box = await pg.locator("#timeline").boundingBox();
    const x = await pg.evaluate((ms) => { S.viewStart = Math.max(0, ms - 1000); return ((ms - S.viewStart) / spanMs()) * (document.getElementById("timeline").width / devicePixelRatio); }, first.start_ms);
    await pg.waitForTimeout(100);
    await pg.mouse.move(box.x + x, box.y + 150);
    await pg.mouse.down();
    await pg.mouse.move(box.x + x - 12, box.y + 150, { steps: 4 });
    await pg.mouse.up();
    await pg.waitForFunction((r) => S.rev > r && !S.inflight, p.project.revision);
    p = await project();
    out.dragDelta = p.project.lines[0].tokens[0].start_ms - first.start_ms;
    // nudge with Alt+Right twice (+20 ms), then undo once
    await pg.keyboard.press("Alt+ArrowRight");
    await pg.keyboard.press("Alt+ArrowRight");
    await pg.waitForFunction(() => !S.inflight);
    p = await project();
    out.afterNudge = p.project.lines[0].tokens[0].start_ms - first.start_ms;
    await pg.keyboard.press("Control+z");
    await pg.waitForFunction((r) => S.rev > r, p.project.revision);
    p = await project();
    out.afterUndo = p.project.lines[0].tokens[0].start_ms - first.start_ms;
    // the second syllable comes in 10 ms earlier: the first one, touching it, ends there too
    const second = p.project.lines[0].tokens[1];
    out.touching = p.project.lines[0].tokens[0].end_ms === second.start_ms;
    await pg.click("#lines .chip >> nth=1");
    await pg.keyboard.press("Alt+ArrowLeft");
    await pg.waitForFunction((r) => S.rev > r && !S.inflight, p.project.revision);
    p = await project();
    out.secondMoved = p.project.lines[0].tokens[1].start_ms - second.start_ms;
    out.stillTouching = p.project.lines[0].tokens[0].end_ms === p.project.lines[0].tokens[1].start_ms;
    await pg.click("#lines .chip >> nth=0");
    // lock, then a drag must not move it
    await pg.keyboard.press("k");
    await pg.waitForFunction(() => !S.inflight);
    p = await project();
    out.locked = p.project.lines[0].tokens[0].locked;
    // template of the song, a listener's verdict, then a section anchor (A) that makes the verdict stale
    await pg.selectOption("#tplSel", "tv-blue-v1");
    await pg.waitForFunction(() => S.p.template === "tv-blue-v1" && !S.inflight);
    out.techText = await pg.textContent("#stTech");
    await pg.fill("#lsName", "Người nghe thử");
    await pg.click("#lsOk");
    await pg.waitForFunction(() => S.view.status.listening.state === "approved" && !S.inflight);
    out.listenText = await pg.textContent("#stListen");
    p = await project();
    const k = 8, before = p.project.lines.flatMap((l) => l.tokens);
    await pg.click(`#lines .chip >> nth=${k}`);
    await pg.evaluate((ms) => seekTo(ms), before[k].start_ms + 100);
    await pg.waitForTimeout(200);
    await pg.keyboard.press("a");
    await pg.waitForFunction((r) => S.rev > r && !S.inflight, p.project.revision);
    p = await project();
    const after = p.project.lines.flatMap((l) => l.tokens);
    out.anchorDeltas = after.map((t, i) => t.start_ms - before[i].start_ms);
    out.staleText = await pg.textContent("#stListen");
    // the line card goes straight to the one line that changed: nudge it +20 ms, then "Đúng" approves the song again
    await pg.waitForFunction(() => !document.getElementById("rvBox").hidden);
    out.rvSummary = await pg.textContent("#rvSummary");
    out.rvBefore = await pg.evaluate(() => S.view.review_summary);
    out.rvLine = await pg.evaluate(() => S.rv.line);
    out.changedLine = p.project.lines.find((l) => l.tokens.some((t) => t.id === after[k].id)).id;
    const r0 = p.project.revision;
    await pg.click('#rvNudge button[data-d="20"]');
    await pg.waitForFunction((r) => S.rev > r && !S.inflight, r0);
    await pg.keyboard.press("Space").catch(() => {});
    p = await project();
    let j = 0;
    out.nudgeDeltas = Object.fromEntries(p.project.lines.map((l) => [l.id, l.tokens.map((t) => t.start_ms - after[j++].start_ms)]));
    await pg.click("#rvOk");
    await pg.waitForFunction(() => S.view.status.listening.state === "approved" && !S.inflight);
    out.reheardText = await pg.textContent("#stListen");
    out.rvAfter = await pg.evaluate(() => S.view.review_summary);
    out.rvStates = await pg.evaluate(() => Object.fromEntries(S.view.review.map((x) => [x.line_id, x.state])));
    out.gates = await pg.locator("#gates > li").allTextContents();
    // reopen: same times
    await pg.reload();
    await pg.waitForSelector("#lines .chip");
    const again = await project();
    out.sameAfterReload = JSON.stringify(again.project.lines) === JSON.stringify(p.project.lines);
  } catch (e) {
    out.errors.push("test: " + e.message);
    out.toast = await pg.textContent("#toast").catch(() => "");
    await pg.screenshot({ path: process.env.SHOT || "/tmp/bokin-editor-fail.png" }).catch(() => {});
  }
  console.log(JSON.stringify(out));
  await browser.close();
})();
