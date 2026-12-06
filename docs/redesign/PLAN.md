# Frontend redesign: plan

Branch `feat/frontend-redesign`. Visual and interaction work only: no backend behaviour, permission, state-machine or API
contract changes. References: `docs/design_reference/` (03 is the target for the shell and dashboard; 01 and 02 supply
the landing composition and the document screens). They are references, not specs; where they are wrong this plan wins.

## What is taken from the mockups, and what is not

Taken: the grouped sidebar with a Copilot card at its foot, the top bar (search with a shortcut hint, bell, company and
user menu), stat tiles with a figure and a trend, the donut and area charts, a "Needs your attention" table, a recent
activity list, the animated request-to-pay pipeline on the landing page, the PO detail layout with a stepper, the
three-way match view as three comparable cards, the Copilot panel with a human decision box, the approval-rules builder
and the supplier-portal home.

Not taken: any company logo or "trusted by" strip, testimonials, security or compliance claims ("enterprise-grade",
"SOC 2", "Compliance" nav item), third-party brand names in sample data, emoji in headings (the wave beside the
greeting), the figures shown in the mockups, "AI-powered" marketing wording, the purple brand of mockups 01 and 02, and the
ghosted tile icons and clipped tile labels of mockup 03 (a defect: "Committed vs bug-get", "Awaiting receipt" clipped).
Every figure on screen comes from the existing API; sample data is the demo seed's fictional company.

## One brand colour: teal

Neutrals stay the navy "ink" ramp. The brand moves from emerald to teal. Green is kept only as a **status** colour
(approved, paid, received), never as the brand, so "brand" and "success" no longer look alike on a button.

| Teal step | Hex | | Teal step | Hex |
|---|---|---|---|---|
| 50 | `#ECFEFF` | | 600 | `#0891B2` |
| 100 | `#CFFAFE` | | 700 | `#0E7490` |
| 200 | `#A5F3FC` | | 800 | `#155E75` |
| 300 | `#67E8F9` | | 900 | `#164E63` |
| 400 | `#22D3EE` | | 950 | `#083344` |
| 500 | `#06B6D4` | | | |

### Semantic tokens (names unchanged, values change)

| Token | Light | Dark |
|---|---|---|
| `--brand` | teal-700 | teal-400 |
| `--brand-hover` | teal-800 | teal-300 |
| `--on-brand` | white | ink-950 |
| `--brand-subtle` / `--brand-subtle-fg` | teal-50 / teal-800 | teal-900 / teal-200 |
| `--focus-ring` | teal-700 | teal-300 |
| chart series 1 | teal-600 | teal-400 |
| sidebar | `--surface` with a right border (light), ink-900 (dark) | |

Status tints stay as in `DESIGN.md` (success is green-100/800 on light, green-900/200 on dark; warning amber; danger
red; info blue). Every text and background pairing must meet WCAG 2.2 AA (4.5:1 text, 3:1 shapes);
`npm run check:contrast` is extended with the new pairings (sidebar active item, stat-tile trend, chip set, sidebar
Copilot card) and must pass in both themes.

## Type scale (Inter for the interface, tabular numerals for figures)

| Role | Size / line | Weight |
|---|---|---|
| Display (landing hero) | 56 / 60 (36 / 40 under 640 px) | 700 |
| Page title | 28 / 34 | 700 |
| Section title | 18 / 26 | 600 |
| Stat figure | 28 / 32, tabular | 700 |
| Body | 14 / 22 | 400 |
| Table text | 13 / 20 | 400, figures tabular and right-aligned |
| Caption, chip | 12 / 16 | 500 |

## Spacing, radius, elevation, motion

- Spacing: 4 px base (4, 8, 12, 16, 24, 32, 48). Page gutter 24 px (16 px under 768 px). Card padding 20 px.
- Radius: controls 8 px, cards 12 px, chips and avatars full.
- Elevation: cards use a 1 px border and no shadow; menus, dialogs and the command palette use one soft shadow.
- Motion: 120 to 200 ms ease-out for hover, focus, menus and dialogs; the landing pipeline loops slowly (a 12 s cycle).
  Under `prefers-reduced-motion: reduce` every transition and animation is off and the pipeline is a static diagram with
  the same content. Motion only explains state; nothing bounces.

## Components (all states: default, hover, focus-visible, active, disabled, loading, error where it applies)

Button (primary, secondary, ghost, danger), icon button, input, select, textarea, checkbox, switch, tabs, status chip
(one for every document status of requests, orders, invoices, payments, deliveries, documents and Copilot runs; always a
word, never colour alone), data table (dense, sortable, sticky header, keyboard-scrollable, empty and loading
variants), stat tile, card, skeleton, empty state, toast, dialog and confirm dialog, dropdown menu, command palette
(Ctrl or Cmd + K), stepper, diff view (amendments), three-way match card, citation chip, banner (read-only demo,
session expired), error page (403, 404, 500).

## Screen order

1. Tokens, typography, base components, chips, tables, empty states, skeletons, toasts, dialogs, command palette.
2. App shell: grouped sidebar with badge counts, top bar (search, notifications, theme toggle, user and company menu),
   mobile drawer at 375 px.
3. Dashboard (role-aware), purchase requests, approvals, purchase orders (list, page, stepper, amendment diff),
   invoices with the match view, suppliers, payments, budgets, reports, inventory.
4. Copilot: documents (upload and status), Q&A with citations, recommendation panel with a human Approve and Reject;
   "waiting for your approval" is explicit and the model never decides.
5. Settings (approval-rules builder, roles matrix, email templates), audit log, supplier-portal shell and home.
6. Landing page with the pipeline, sign-in and the demo role picker. Honest copy only.
7. System states: loading, empty, error (403, 404, 500), session expired, read-only demo banner.
8. Browser QA at 375, 768 and 1920 px, light and dark, with axe; fix what it shows. Refresh the README screenshots.

## Rules that do not move

Colours only from tokens; money and dates only through `src/lib/format.ts`; tabular numerals for figures; no raw palette
classes. Tests change only where markup legitimately changed, and the commit says so.
