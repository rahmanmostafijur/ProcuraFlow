/* global console, process, URL */
// Verifies WCAG AA for every text/background and UI pairing used by the semantic tokens, in both themes.
// Reads the real values from src/styles/tokens.css and chart-tokens.css so the check cannot drift from what ships.
// No dependencies.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const readStyles = (name) => readFileSync(fileURLToPath(new URL(`../src/styles/${name}`, import.meta.url)), "utf8");
const css = readStyles("tokens.css");
const chartCss = readStyles("chart-tokens.css");

const TEXT = 4.5; // normal text
const UI = 3; // large text, focus rings, control borders, icons

/** Pull "--name: value;" declarations out of a block body. */
function declarations(body) {
  const vars = {};
  for (const [, name, value] of body.matchAll(/(--[\w-]+):\s*([^;]+);/g)) vars[name] = value.trim();
  return vars;
}

/** The text between the first "{" after `header` and its matching "}". */
function block(header, source = css) {
  const start = source.indexOf(header);
  if (start < 0) throw new Error(`missing block "${header}"`);
  const open = source.indexOf("{", start);
  let depth = 0;
  for (let i = open; i < source.length; i++) {
    if (source[i] === "{") depth++;
    if (source[i] === "}" && --depth === 0) return source.slice(open + 1, i);
  }
  throw new Error(`unbalanced block "${header}"`);
}

const raw = declarations(block(":root {"));
// The chart series live in their own file and reference the raw scales above.
const light = { ...raw, ...declarations(block(":root {")), ...declarations(block(":root {", chartCss)) };
const dark = {
  ...raw,
  ...declarations(block(':root[data-theme="dark"] {')),
  ...declarations(block(':root[data-theme="dark"] {', chartCss)),
};
const systemDark = {
  ...raw,
  ...declarations(block(":root:not([data-theme]) {")),
  ...declarations(block(":root:not([data-theme]) {", chartCss)),
};

function resolve(vars, name, seen = []) {
  let value = vars[name];
  if (value === undefined) throw new Error(`Unknown token ${name}`);
  const ref = /^var\((--[\w-]+)\)$/.exec(value);
  if (!ref) return value;
  if (seen.includes(ref[1])) throw new Error(`Token cycle at ${name}`);
  return resolve(vars, ref[1], [...seen, name]);
}

function luminance(hex) {
  const n = Number.parseInt(hex.replace("#", ""), 16);
  const channel = (v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel((n >> 16) & 255) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255);
}

function ratio(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// [foreground token, background token, minimum ratio, what it is]
const PAIRINGS = [
  ["--text-primary", "--bg", TEXT, "Body text on page"],
  ["--text-primary", "--surface", TEXT, "Body text on card"],
  ["--text-primary", "--surface-raised", TEXT, "Body text on modal/menu"],
  ["--text-secondary", "--bg", TEXT, "Secondary text on page"],
  ["--text-secondary", "--surface", TEXT, "Secondary text on card"],
  ["--text-secondary", "--surface-raised", TEXT, "Secondary text on modal/menu"],
  ["--text-muted", "--bg", TEXT, "Muted text/placeholder on page"],
  ["--text-muted", "--surface", TEXT, "Muted text/placeholder on card"],
  ["--text-muted", "--surface-raised", TEXT, "Muted text on modal/menu"],
  ["--brand", "--bg", TEXT, "Link / brand text on page"],
  ["--brand", "--surface", TEXT, "Link / brand text on card"],
  ["--brand", "--brand-subtle", TEXT, "Link on brand tint"],
  ["--brand-hover", "--surface", TEXT, "Link hover on card"],
  ["--on-brand", "--brand", TEXT, "Primary button label"],
  ["--on-brand", "--brand-hover", TEXT, "Primary button label, hover"],
  ["--brand-subtle-fg", "--brand-subtle", TEXT, "Selected nav / brand tint label"],
  ["--on-accent", "--accent", TEXT, "Accent button label"],
  ["--on-danger-solid", "--danger-solid", TEXT, "Danger button label"],
  ["--success-fg", "--success-bg", TEXT, "Success badge"],
  ["--warning-fg", "--warning-bg", TEXT, "Warning badge"],
  ["--danger-fg", "--danger-bg", TEXT, "Danger badge"],
  ["--attention-fg", "--attention-bg", TEXT, "Attention badge"],
  ["--info-fg", "--info-bg", TEXT, "Info badge"],
  ["--focus", "--bg", UI, "Focus ring on page"],
  ["--focus", "--surface", UI, "Focus ring on card"],
  ["--focus", "--surface-raised", UI, "Focus ring on modal/menu"],
  ["--border-strong", "--surface", UI, "Input / control border on card"],
  ["--border-strong", "--bg", UI, "Control border on page"],

  // Added with the teal redesign.
  // Brand button: label in every state (default and hover are above; the pressed state darkens by 5%, so it only
  // needs the hover pairing), and the brand fill itself against the surface it sits on.
  ["--brand", "--surface", UI, "Primary button / switch fill against card"],
  ["--brand", "--bg", UI, "Primary button / switch fill against page"],
  ["--brand", "--surface-raised", TEXT, "Link / brand text on modal/menu"],
  ["--brand-hover", "--brand-subtle", TEXT, "Link hover on brand tint"],
  ["--text-primary", "--brand-subtle", TEXT, "Selected table row text"],
  // Status chips: one pair per tone, plus the neutral chip (text on the page tint with a decorative border).
  ["--text-secondary", "--bg", TEXT, "Neutral chip (draft, pending, inactive)"],
  ["--success-fg", "--surface", TEXT, "Success text on card (stat trend up, favourable)"],
  ["--danger-fg", "--surface", TEXT, "Danger text on card (stat trend down, error message)"],
  ["--danger-fg", "--bg", TEXT, "Error message on page"],
  ["--warning-fg", "--surface", TEXT, "Warning text on card"],
  ["--info-fg", "--surface", TEXT, "Info text on card"],
  ["--attention-fg", "--surface", TEXT, "Attention text on card"],
  // Sidebar.
  ["--text-secondary", "--sidebar-bg", TEXT, "Sidebar item"],
  ["--text-muted", "--sidebar-bg", TEXT, "Sidebar group heading"],
  ["--sidebar-active-fg", "--sidebar-active-bg", TEXT, "Sidebar active item"],
  ["--brand", "--sidebar-bg", UI, "Sidebar active marker and icon"],
  ["--focus", "--sidebar-bg", UI, "Focus ring on sidebar"],
  ["--focus", "--sidebar-active-bg", UI, "Focus ring on sidebar active item"],
  // Sidebar Copilot card.
  ["--copilot-card-fg", "--copilot-card-bg", TEXT, "Sidebar Copilot card title"],
  ["--text-secondary", "--copilot-card-bg", TEXT, "Sidebar Copilot card description"],
  ["--brand", "--copilot-card-bg", TEXT, "Sidebar Copilot card link"],
  ["--focus", "--copilot-card-bg", UI, "Focus ring on Copilot card"],
  ["--focus", "--brand-subtle", UI, "Focus ring on brand tint"],
  // Chart series against the card they are drawn on (UI shapes, always paired with a label and a marker).
  ["--chart-1", "--surface", UI, "Chart series 1 (teal)"],
  ["--chart-2", "--surface", UI, "Chart series 2"],
  ["--chart-3", "--surface", UI, "Chart series 3"],
  ["--chart-4", "--surface", UI, "Chart series 4"],
  ["--chart-5", "--surface", UI, "Chart series 5"],
  ["--chart-6", "--surface", UI, "Chart series 6"],
];

// The two dark blocks must be identical, otherwise "system" and explicit dark would render differently.
const drift = Object.keys({ ...dark, ...systemDark }).filter((k) => resolve(dark, k) !== resolve(systemDark, k));

let failures = drift.map((k) => `dark blocks differ on ${k}`);
console.log("Theme  Foreground          Background          Ratio  Min   Result  Pairing");
for (const [themeName, vars] of [
  ["light", light],
  ["dark", dark],
]) {
  for (const [fg, bg, min, label] of PAIRINGS) {
    const value = ratio(resolve(vars, fg), resolve(vars, bg));
    const ok = value >= min;
    if (!ok) failures.push(`${themeName}: ${fg} on ${bg} is ${value.toFixed(2)}:1, needs ${min}:1 (${label})`);
    console.log(
      `${themeName.padEnd(6)} ${fg.padEnd(19)} ${bg.padEnd(19)} ${value.toFixed(2).padStart(5)}  ${String(min).padEnd(4)}  ${ok ? "pass" : "FAIL"}    ${label}`,
    );
  }
}

if (failures.length > 0) {
  console.error(`\n${failures.length} problem(s):\n${failures.join("\n")}`);
  process.exit(1);
}
console.log(`\nAll ${PAIRINGS.length * 2} pairings meet WCAG AA and the dark blocks match.`);
