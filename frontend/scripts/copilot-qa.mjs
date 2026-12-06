/* global console, process, URL, window, document, localStorage, getComputedStyle */
// Visual QA of the Copilot screens in a visible browser: the Ask tab (an answer with citations and a question with no
// answer), the Documents tab (ready, failed and restricted documents) and the purchasing recommendation on a request
// (a starter's view and an approver's view, with the approve and reject panel). Light and dark, at 375 px and 1920 px.
// Needs a backend with the Copilot on (fake providers are fine) and the data made for it, and the dev server running.
//   node scripts/copilot-qa.mjs --request 1 [--base http://127.0.0.1:5180] [--out ../docs/copilot/screens]
// Passwords come from the environment: QA_ADMIN_EMAIL, QA_ADMIN_PASSWORD (a user who may ask and manage documents),
// QA_USER_PASSWORD (the starter officer.qa@example.com and the approver manager.qa@example.com).
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const require = createRequire(import.meta.url);
const AXE_SOURCE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const args = process.argv.slice(2);
const option = (name, fallback) => (args.includes(`--${name}`) ? args[args.indexOf(`--${name}`) + 1] : fallback);
const OUT = path.resolve(option("out", fileURLToPath(new URL("../../docs/copilot/screens", import.meta.url))));
const BASE = option("base", "http://127.0.0.1:5180");
const REQUEST = option("request", "1");
const CREDENTIALS = {
  admin: [process.env.QA_ADMIN_EMAIL ?? "admin@example.com", process.env.QA_ADMIN_PASSWORD],
  officer: ["officer.qa@example.com", process.env.QA_USER_PASSWORD],
  manager: ["manager.qa@example.com", process.env.QA_USER_PASSWORD],
};
const VIEWPORTS = [
  { name: "375", width: 375, height: 812 },
  { name: "1920", width: 1920, height: 1080 },
];
const QUESTION = "What are the payment terms, net how many days from the invoice date?";
const NO_ANSWER = "Zyxqv wvutsr qponml kjihgf dcbaz xwvuts rqponm?";
const report = [];

async function inspect(page, label, errors) {
  await page.addScriptTag({ content: AXE_SOURCE });
  const found = await page.evaluate(async () => {
    const result = await window.axe.run(document, { resultTypes: ["violations"] });
    const doc = document.documentElement;
    return {
      violations: result.violations
        .filter((v) => v.impact === "serious" || v.impact === "critical")
        .map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, sample: v.nodes[0]?.target.join(" ") })),
      overflowX: doc.scrollWidth - doc.clientWidth,
    };
  });
  report.push({ label, ...found, errors: [...errors] });
}

async function shot(page, file, label, errors) {
  await page.waitForTimeout(500);
  // The shell scrolls inside a viewport-high container; grow the window by the hidden height so the image shows all.
  const hidden = await page.evaluate(() =>
    Math.max(
      0,
      ...[...document.querySelectorAll("*")]
        .filter((el) => /auto|scroll/.test(getComputedStyle(el).overflowY) && el.clientHeight > 300)
        .map((el) => el.scrollHeight - el.clientHeight),
    ),
  );
  const size = page.viewportSize();
  if (hidden > 0) await page.setViewportSize({ width: size.width, height: Math.min(size.height + hidden, 7000) });
  await page.waitForTimeout(300);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  await page.screenshot({ path: file, fullPage: true });
  await inspect(page, label, errors);
  await page.setViewportSize(size);
}

async function open(browser, viewport, theme, who) {
  const context = await browser.newContext({
    viewport: { width: viewport.width, height: viewport.height },
    colorScheme: theme,
  });
  await context.addInitScript((value) => localStorage.setItem("pf-theme", value), theme);
  const page = await context.newPage();
  const errors = [];
  page.on(
    "console",
    (m) => m.type() === "error" && !/401 \(Unauthorized\)/.test(m.text()) && errors.push(m.text().slice(0, 200)),
  );
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message.slice(0, 200)}`));
  const [email, password] = CREDENTIALS[who];
  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await page.fill("#email", email);
  await page.fill("#password", password);
  await page.locator("form button[type=submit]").click();
  await page.waitForURL((url) => !url.pathname.startsWith("/login"), { timeout: 20000 });
  errors.length = 0; // the login page asks for demo accounts, which a server with demo mode off answers with 404
  return { context, page, errors };
}

const browser = await chromium.launch({ headless: false });
const combos = VIEWPORTS.flatMap((viewport) => ["light", "dark"].map((theme) => ({ viewport, theme })));
for (const [index, { viewport, theme }] of combos.entries()) {
  const tag = `${viewport.name}-${theme}`;
  const file = (name) => path.join(OUT, `${name}-${tag}.png`);

  // Ask tab and Documents tab, as someone who may manage documents.
  {
    const { context, page, errors } = await open(browser, viewport, theme, "admin");
    await page.goto(`${BASE}/copilot`, { waitUntil: "networkidle" });
    await shot(page, file("ask-empty"), `ask empty ${tag}`, errors);
    await page.fill("#copilot-question", QUESTION);
    await page.locator("#copilot-question").locator("xpath=ancestor::form").locator("button[type=submit]").click();
    await page.locator('section[aria-label="Answer"]').waitFor({ timeout: 20000 });
    await shot(page, file("ask-answer-with-citations"), `answer ${tag}`, errors);
    await page.fill("#copilot-question", NO_ANSWER);
    await page.locator("#copilot-question").locator("xpath=ancestor::form").locator("button[type=submit]").click();
    await page.getByText(/could not find this in the documents/i).waitFor({ timeout: 20000 });
    await shot(page, file("ask-no-answer"), `no answer ${tag}`, errors);
    await page.getByRole("tab", { name: "Documents" }).click();
    await page.getByText("Scanned contract").first().waitFor({ timeout: 20000 });
    await shot(page, file("documents-list"), `documents ${tag}`, errors);
    await context.close();
  }

  // The starter's view of the recommendation (the first pass starts the run).
  {
    const { context, page, errors } = await open(browser, viewport, theme, "officer");
    await page.goto(`${BASE}/requests/${REQUEST}`, { waitUntil: "networkidle" });
    const start = page.getByRole("button", { name: "Get a recommendation" });
    const orders = page.locator('section[aria-label^="Order for"]').first();
    await start.or(orders).waitFor({ timeout: 30000 });
    if (await start.isVisible()) await start.click();
    await orders.waitFor({ timeout: 30000 });
    await shot(page, file("recommendation-starter"), `starter ${tag}`, errors);
    await context.close();
  }

  // The approver's view, with the approve and reject panel; the last pass approves.
  {
    const { context, page, errors } = await open(browser, viewport, theme, "manager");
    await page.goto(`${BASE}/requests/${REQUEST}`, { waitUntil: "networkidle" });
    const approve = page.getByRole("button", { name: "Approve and create draft orders" });
    await approve.waitFor({ timeout: 30000 });
    await shot(page, file("recommendation-approver"), `approver ${tag}`, errors);
    await approve.click();
    await page.waitForTimeout(600);
    await shot(page, file("approve-confirmation"), `confirm ${tag}`, errors);
    if (index === combos.length - 1) {
      await page.getByRole("dialog").getByRole("button", { name: "Create draft orders", exact: true }).click();
      await page.getByText(/Draft purchase orders created/).waitFor({ timeout: 30000 });
      await shot(page, file("recommendation-approved"), `approved ${tag}`, errors);
    }
    await context.close();
  }
}
await browser.close();
fs.mkdirSync(OUT, { recursive: true });
fs.writeFileSync(path.join(OUT, "report.json"), JSON.stringify(report, null, 2));
for (const r of report.filter((r) => r.violations.length || r.overflowX > 0 || r.errors.length)) {
  console.log(`${r.label}:${r.overflowX > 0 ? ` overflowX=${r.overflowX}` : ""}`);
  for (const v of r.violations) console.log(`   axe ${v.impact} ${v.id} x${v.nodes} ${v.sample}`);
  for (const e of r.errors) console.log(`   console ${e}`);
}
console.log(`${report.length} captures`);
