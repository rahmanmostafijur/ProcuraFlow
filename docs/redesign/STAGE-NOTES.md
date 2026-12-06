# Frontend redesign: stage notes

Append-only log. Each stage adds a section at the end: what was done, commits, check results with exact numbers,
deviations from `docs/design_reference/` and why, and anything not verified. Do not edit earlier sections.

## Stage 1: foundation (tokens, type, base components, chips, table, overlays, contrast, showcase)

Branch `feat/frontend-redesign`, frontend only. No backend, permission, state-machine or API-contract change.

### What was done

- **Tokens.** The brand moved from emerald to the teal ramp in `docs/redesign/PLAN.md`, light and dark, keeping the
  semantic token names (`--brand`, `--brand-hover`, `--on-brand`, `--brand-subtle(-fg)`, `--focus`). Green is a new
  status-only ramp behind `--success-*`. Chart series 1 is teal-600 (light) and teal-400 (dark). New alias tokens for
  the shell stage: `--sidebar-bg`, `--sidebar-active-bg/-fg`, `--copilot-card-bg/-fg` (Tailwind: `bg-sidebar`,
  `bg-sidebar-active text-sidebar-active-fg`, `bg-copilot-card text-copilot-card-fg`). The three theme blocks stay in
  step (the contrast script checks the two dark blocks). No raw `emerald`/brand-NNN classes existed outside the token
  files, so nothing else needed recolouring.
- **Typography.** `@fontsource-variable/inter` 5.3.0 (exact pin) replaces Plus Jakarta Sans (nothing else used it;
  JetBrains Mono kept for document numbers). In-app scale: `text-page-title` 28/34, `text-title` 18/26, `text-stat`
  28/32, `text-body` 14/22 (was 15/24), `text-cell` 13/20, caption 12/16 at weight 500. PageHeader, KpiCard, Stat and
  the dashboard pipeline strip use the new sizes. Display sizes stay for the landing page.
- **Base components.** Button (pressed state, 32/40/44 px minimum heights), inputs (no shadow, hover border, error border
  kept), textarea, checkbox, switch, tabs (hover, pressed), card (1 px border, no shadow, 20 px padding), empty and error
  states (tinted icon, optional error title), KPI and stat labels in sentence case, pagination figures tabular. Most
  components already had focus-visible, disabled, loading and error states; those were kept.
- **Motion and elevation.** Duration tokens are now 120 / 160 / 200 ms. Dialogs, drawers and the command palette use the
  single soft shadow (`shadow-elev-2`). Under `prefers-reduced-motion: reduce` every animation and transition is off
  (`animation: none`, `transition: none`), not just shortened.
- **Status chips.** `STATUS_TONES` covers purchase requests, orders, invoices, payment runs, deliveries, returns, receipt
  conditions, amendments, approval steps, budget transfers, budget health, supplier documents, bank details, suppliers,
  email outbox and the Copilot run and document statuses. Chips always have a word and an icon. `approved` is now the
  green (success) tone, as the plan says (approved, paid, received). The Copilot panels use their native keys instead of
  borrowing another record's key.
- **Data table.** Already dense, sortable, sticky-header, keyboard-scrollable (tabIndex 0, labelled region), with tabular
  right-aligned figures and skeleton, empty, error variants. Added: 13/20 table text, row hover, a sticky header edge,
  sort-button hover and pressed.
- **Command palette.** Ctrl or Cmd + K unchanged. Restyled: 12 px panel, rounded rows, a side bar plus tint on the active
  row (not colour alone), an Esc hint.
- **Showcase and docs.** The design-system page has a new Colour, type and shape section, forced pressed and hover
  states, and chips grouped by record. `DESIGN.md` describes the teal system (palette, tokens, type scale, elevation,
  motion, contrast). `CHANGELOG.md` has an Unreleased "Changed" entry.
- **Contrast script.** Now also reads `chart-tokens.css`. 57 pairings per theme, 114 in all (was 28 per theme, 56 in
  all): brand fill against card, page and menu; link hover on the brand tint; selected row text; neutral chip; status
  text on cards (stat trends, errors); sidebar item, heading, active item and marker; Copilot card title, description
  and link; focus rings on sidebar, Copilot card and brand tint; chart series 1 to 6. Thresholds unchanged; everything
  passed on the first run, so no token value had to change.

### Commits

| Hash | Subject |
|---|---|
| e1fc1c8 | feat: move the brand to teal and the interface type to Inter |
| 688adde | feat: give the base controls hover, pressed and disabled states in the new look |
| 60ab153 | feat: a status chip with a word for every document status, including Copilot runs and documents |
| 4820454 | feat: tighten the data table type to 13/20 and add row hover and a sticky header edge |
| 13250d2 | feat: restyle dialogs, drawers, toasts and the command palette with one soft shadow and 120-200 ms motion |
| 98b3b49 | test: check the teal pairings in both themes, including sidebar, Copilot card, chips and chart series |
| 7745568 | feat: show the teal foundations, pressed states and every status chip on the design-system page |
| 4730ffa | docs: describe the teal design system truthfully (palette, tokens, type scale, contrast, motion) |
| 191ae3f | docs: record redesign stage 1 (notes and changelog) |

### Check results (run from `D:\ProcuraFlow\frontend`, after the last code change)

| Check | Result |
|---|---|
| `npm run typecheck` | clean |
| `npm run lint` | clean |
| `npm run format:check` | all files use Prettier style |
| `npm test` | 77 files, 513 tests passed (121.7 s). The first full run, before the chip work, had one 5 s timeout in `PortalRouting.test.tsx` under load; it passed alone (3 of 3) and in every later full run |
| `npm run build` | built in 16.5 s |
| `npm run check:contrast` | all 114 pairings pass, dark blocks match. Lowest text pairs: light 4.83:1 (danger button label), dark 5.04:1 (brand link on tint). Lowest UI shape: 3.19:1 (chart series 3, light) |
| `npm audit --omit=dev` (after adding the font) | 0 vulnerabilities |

Tests: 480 before, 513 now (33 new, all in `status-tones.test.tsx`). No test was deleted, skipped or weakened and no
existing test needed a markup change. The one conditional block is `describe.runIf` on the backend enum test, which runs
only when `backend/app/models/enums.py` is present (it is in this repository).

### Deviations from the mockups, and why

- Brand is teal and the stat tiles carry no ghosted corner icons and no clipped labels (labels are sentence case and wrap),
  as `PLAN.md` says; mockup 03's figures, the greeting emoji and the avatar are not reproduced.
- Dialogs and the command palette use the 12 px card radius and one shadow, per the plan (the older tokens had 16 px and a
  heavier shadow). Drawers keep 16 px.
- The mockup's sidebar and top bar are stage 2; stage 1 only adds the tokens for them. The Copilot card and active nav
  item are therefore specified (and contrast-checked) but not yet drawn.
- Mockup buttons show a subtle teal Copilot button; the base Button has primary, secondary, ghost, danger only. A "subtle"
  variant can be added in stage 2 if the card needs it.

### Not verified

- No browser check was done in this stage: no screenshots, no axe run, no 375 / 768 / 1920 px pass, no visual check of the
  Inter rendering. Components were checked by unit tests, types, lint, the build and the contrast script only. Stage 8 owns
  the browser QA.
- Screens other than the design-system page were not opened. They re-theme through tokens; the body size drop from 15 to
  14 px and the card padding change (16 to 20 px where `padding="md"` is used) may need a visual pass.
- Several screens still pass `label={row.status}` (a raw lowercase or underscore word) to StatusBadge instead of the
  default label; this was left alone to avoid touching unrelated pages.
- The forced-state cells on the showcase page copy the hover and pressed classes by hand, so they can drift from
  `button-styles.ts`.
