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

## Stage 2: app shell, dashboard, purchase requests, approvals

Same branch, frontend only. No backend, permission, state-machine or API-contract change, no new endpoint, no new
dependency. Every figure on screen comes from an endpoint the app already called.

### What was done

- **Sidebar.** Groups and headings as before; the current page has a left bar as well as the `bg-sidebar-active` tint
  (not colour alone) and `aria-current`. The Approvals badge is the existing queue total. The foot has a Copilot card
  ("Ask questions about your uploaded contracts.", link "Open Copilot") shown only when the Copilot is enabled and the
  person has `can_ask` or `can_manage_documents`. That rule moved into one hook, `use-copilot-available.ts`, now shared
  by the nav item, the palette actions and the card. The version label comes from `package.json` through a Vite
  `define` (`__APP_VERSION__`). Collapsed sidebar hides the card and version.
- **Top bar.** Search button opens the command palette and shows `Ctrl K` or the Apple shortcut for the platform; bell
  and theme toggle unchanged; the profile link and sign out moved into an account menu showing name, e-mail, role,
  company, base currency and the fiscal-year start month (from `/company-settings`; `formatMonthName` added to
  `lib/format.ts`). The menu closes on Escape and returns focus. The notification panel uses the menu shadow and spans
  the screen width on a phone.
- **Mobile drawer.** The existing `Drawer` already trapped focus, closed on Escape and had a scrim; it gained a
  `width="sm"` option so the scrim stays visible at 375 px, and the drawer now carries the same Copilot card and version.
  The menu button, skip link and landmarks are unchanged.
- **Dashboard.** Greeting from the browser clock and the first name (no emoji); a period select (3, 6, 12 months) that
  drives the existing `months` parameter of the monthly trend; eight tiles (seven without `invoice:read`) that each link
  to the list they count: committed spend with its trend line, waiting for your approval, overdue payables (with the
  count of invoices needing attention), pending orders, upcoming deliveries, inventory value, active suppliers, low
  stock; a donut (spend by supplier) and an area chart (monthly spend), both with a visually hidden data table; a
  "Needs your attention" table; recent activity with relative times (absolute time in the tooltip). Budget health,
  expiring documents and recent activity keep their permission rules. Skeletons while loading, empty states, and an error
  with Try again on every card. The order pipeline strip is gone; its numbers are tiles.
- **Requests.** List: dense sortable table with sticky header, default status words, a readable status filter, the
  shared Checkbox for "Mine", different empty states for an unfiltered and a filtered list (with Clear filters), error
  with retry. Detail: loading skeleton, titled not-found state with a link back, denser lines table. Form: numbered
  lines with the remove button in the line header. The approval history chip shows the default word.
- **Approvals.** Dense sortable table with sticky header and a retry on error. Approve and Reject, their labels,
  endpoints and dialog are untouched. The delegation table's empty column header became "Action".
- `useInvoices` gained an optional `enabled` argument so people without `invoice:read` never request invoices. The
  `DashboardSummary` type gained `payables_outstanding`, `payables_overdue` and `invoices_needing_attention`, which the
  endpoint already returned.

### Commits

| Hash | Subject |
|---|---|
| 1d59f5e | feat: grouped sidebar with a marked current page, approval count, Copilot card and version label |
| 74adad2 | feat: top bar with search and shortcut hint, and an account menu showing company, base currency and fiscal year |
| 78f1b76 | test: shell landmarks, mobile drawer focus, Escape, scrim and Tab wrap, top bar search and account menu |
| 6856fe4 | feat: stat tiles can link to the list they count, and the donut can show a total in its hole |
| 6b16880 | feat: pure helpers for the dashboard greeting, supplier spend slices and the attention list |
| 9d9ee32 | feat: role-aware dashboard with a greeting, linked stat tiles, spend charts and a Needs your attention table |
| a3b2289 | feat: restyle the requests list as a dense, sortable table with readable status chips and honest empty states |
| 8ffbcd7 | feat: request detail with a loading skeleton, a clear not-found state and a denser lines table; numbered lines in the form |
| fd883ec | feat: restyle the approvals queue as a dense table with sticky header, sortable columns and a retry on error |
| d7ca40d | test: type the status filter assertion in the requests list test so lint passes |
| 00f4fda | fix: keep Approve and Reject in view on a phone-width approvals table |

6856fe4 also contains the deletion of `PipelineStrip.tsx` (it was staged before the commit), so that one commit does not
build on its own because `DashboardPage` still imports the file; the next commits fix it, and history was not rewritten.

### Check results (run from `D:\ProcuraFlow\frontend`, after the last code change)

| Check | Result |
|---|---|
| `npm run typecheck` | clean |
| `npm run lint` | clean (one finding in a new test, fixed in d7ca40d, before the final run) |
| `npm run format:check` | all files use Prettier style |
| `npm test` | 82 files, 578 tests passed (133.0 s) |
| `npm run build` | built in 17.11 s |
| `npm run check:contrast` | all 114 pairings pass, dark blocks match (unchanged) |
| `npm audit --omit=dev` | 0 vulnerabilities |

Tests: 513 before, 578 now (65 new: shell and drawer, sidebar foot, dashboard roles and states, helpers, requests list,
detail, form and approvals). No test was deleted, skipped or weakened. Existing tests changed only where markup
legitimately changed: `DashboardPage.test.tsx` (titles "Committed Spend by Month" and "Recent Activity" became "Monthly
spend" and "Recent activity"; the summary fixture gained the three new fields; the chart needs a `ResizeObserver` stub
now that a chart renders). The contrast script needed no new pairing: every new text and background combination (avatar
initials on the brand tint, the version label on the sidebar, the search hint, the donut centre, the "Your approval" chip)
is a pairing already in the 114.

### Deviations from the mockups, and why

- **Spend by category is not shown.** No endpoint returns spend by category. The donut shows committed spend by supplier
  (top five plus "Other suppliers") from `/reports/supplier-performance`, labelled "all time", which is what that report
  covers. The centre total is the sum of those slices, so it can differ from the monthly figure.
- **No trend percentage on tiles** (mockup "up 12 %"). The API returns no previous-period figure, so only the existing
  monthly series is drawn as a sparkline on the committed-spend tile. The mockup's "Committed vs budget" tile is not
  shown: no single committed-versus-budget figure exists (budget health stays its own card for `budget:read`).
- **Needs your attention** lists the person's approvals (any document type) and, for `invoice:read`, invoices whose match
  failed (status exception), an invoice that is both appears once. Overdue invoices are a tile (amount computed by the
  server) rather than rows, because listing them needs "today" in the company time zone and no endpoint filters them.
  Rows read "Review" or "Open", never colour only.
- **Recent activity** is the audit feed (`audit:read`), so it reads "Name signed in" and "Name budget adjusted", not the
  mockup's document sentences, and only for people who may read the audit log.
- The mockup's period select ("This period") is a 3, 6, 12 month select because that is the parameter the API has; it
  changes the monthly chart and the committed-spend tile, not the other tiles.
- No avatar photo, notification count of 3, "Compliance" item or purple palette, as in `PLAN.md`. The company's brand colour
  still only tints the logo tile.
- On a phone the approvals table hides the type, requester, step and submitted columns and pins the decision column to
  the right edge (a screenshot at 375 px showed the buttons off-screen otherwise). The other tables were not given a
  stacked-card layout; they scroll sideways inside a named, keyboard-focusable region.
- Table sorting on requests and approvals orders the rows of the current page only; the API has no sort parameter.
- Version label reads `v1.0.0` from `package.json`, not a build or commit identifier.

### Not looked at in a browser

I started the demo backend (PostgreSQL on 127.0.0.1:55432, database `procuraflow_dev`, `DEMO_MODE=true`,
`demo_reset --confirm procuraflow_dev`) and the Vite dev server, and looked at screenshots, with an axe run (no
violations after fixes) and a horizontal-overflow check (0) of: the dashboard (admin light and dark, finance dark,
employee light at 375 px), requests, request detail, the new-request dialog (dark), approvals (finance, light 1440 and
dark 375 and light 375 after the phone fix), the mobile drawer (375 px, light), the account menu (dark) and the Copilot card (the status request was
intercepted to say "enabled", because the demo has no Copilot configured). The four routes dashboard, requests,
approvals and request detail were also checked for overflow and axe at 375, 768 and 1920 px as the admin in light mode.

Not checked: any other screen under the new shell; dark mode at 768 and 1920 px; the loading skeletons and error states
in a browser (unit tests only); the drawer and account menu with a screen reader; the collapsed sidebar; Safari or
Firefox; the Copilot card with a real Copilot configuration. The README screenshots were not refreshed (stage 8).

## Remaining work after stage 2 (hand-off)

Stages 1 and 2 are merged to `main`. What is left, in the order of `PLAN.md` ("Screen order"):

- **Stage 3, documents and money screens:** purchase orders (list, page, stepper, amendment diff), invoices with the
  three-way match view as three comparable cards, suppliers, payments, budgets, reports, inventory.
- **Stage 4, Copilot:** documents (upload and status), Q&A with citations, recommendation panel with a human Approve and
  Reject. "Waiting for your approval" stays explicit; the model never decides.
- **Stage 5, settings and portal:** approval-rules builder, roles matrix, email templates, audit log, supplier-portal
  shell and home.
- **Stage 6, public pages:** landing page with the animated pipeline (static under reduced motion), sign-in, the demo role
  picker. Honest copy only (no logos strip, testimonials or compliance claims).
- **Stage 7, system states:** 403, 404 and 500 pages, session expired, read-only demo banner.
- **Stage 8, browser QA:** 375, 768 and 1920 px, light and dark, axe on every screen; fix what it shows; refresh the README
  screenshots (`npm run qa:capture`, `npm run screenshots`).

Carried over from stages 1 and 2:

- Several screens still pass `label={row.status}` (a raw lowercase or underscore word) to StatusBadge instead of the default
  label; fix as each screen is restyled.
- The forced-state cells on the design-system page copy hover and pressed classes by hand and can drift from
  `button-styles.ts`.
- Table sorting orders only the rows of the current page (no API sort parameter); the other tables still scroll sideways on
  a phone instead of stacking.
- Not yet looked at in a browser: screens other than dashboard, requests, request detail and approvals; dark mode at 768 and
  1920 px; loading and error states; the collapsed sidebar; a screen reader on the drawer and account menu; Safari and
  Firefox; the Copilot card with a real Copilot configuration.
- Nothing in the Copilot has ever run against real AWS Bedrock or Pinecone; do not claim accuracy, latency or cost
  (`docs/copilot/EVAL.md`, `docs/limits-and-decisions.md`).
