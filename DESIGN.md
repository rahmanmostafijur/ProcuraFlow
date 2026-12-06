# ProcuraFlow design

**Idea:** ProcuraFlow is trustworthy procure-to-pay numbers, self-hosted, with no monthly fee. Deep navy ink for trust, one teal that is the brand, one amber that means "look here" and a green that is kept for status ("approved", "paid"), never for the brand; numbers are the hero: large, tabular, right-aligned, never decorated.

All of this is original to ProcuraFlow. Nothing here copies another product's colours, layouts, copy or illustrations.

## Principles

1. **One primary action per view.** Everything else is secondary or a quiet text button.
2. **Numbers first.** Amounts use tabular numerals and sit right-aligned in tables; KPIs are the largest type on a page.
3. **State is never colour alone.** Every status badge carries a word, and focus, error and selection have a shape
   change (ring, icon, underline) as well as a colour.
4. **Calm by default, motion only to explain.** Transitions are short and ease out; `prefers-reduced-motion` turns
   them off.
5. **Dark mode is a first-class theme,** not an inversion: surfaces step up in lightness, accents step down in
   saturation.

## Tokens

All values are CSS variables defined in `frontend/src/styles/tokens.css` (imported by `index.css`) and wired into `tailwind.config.ts`. New
components use the semantic tokens (`bg-surface`, `text-text-primary`, `bg-brand`), never raw scale values. Red, orange and blue
ramps (50-950) are the Tailwind defaults; amber, green and the others are in the same file. `npm run check:contrast` verifies every pairing below in both themes (114 checks, 57 per theme) and must stay green.

### Colour scales

| Step | Ink (navy neutrals) | Teal (brand) | Green (status only) | Amber (accent) |
| ---- | ------------------- | ------------ | ------------------- | -------------- |
| 50   | `#F4F6FA`           | `#ECFEFF`    | `#F0FDF4`           | `#FFFBEB`      |
| 100  | `#E8ECF3`           | `#CFFAFE`    | `#DCFCE7`           | `#FEF3C7`      |
| 200  | `#D2D9E6`           | `#A5F3FC`    | `#BBF7D0`           | `#FDE68A`      |
| 300  | `#B0BBD0`           | `#67E8F9`    | `#86EFAC`           | `#FCD34D`      |
| 400  | `#8795B1`           | `#22D3EE`    | `#4ADE80`           | `#FBBF24`      |
| 500  | `#647394`           | `#06B6D4`    | `#22C55E`           | `#F59E0B`      |
| 600  | `#4B5878`           | `#0891B2`    | `#16A34A`           | `#D97706`      |
| 700  | `#3A4561`           | `#0E7490`    | `#15803D`           | `#B45309`      |
| 800  | `#283048`           | `#155E75`    | `#166534`           | `#92400E`      |
| 900  | `#1A2036`           | `#164E63`    | `#14532D`           | `#78350F`      |
| 950  | `#0F1424`           | `#083344`    | `#052E16`           | n/a            |

Status colours (used for badges, alerts and chart series that mean something):

| Meaning                           | Light text on tint                           | Solid                |
| --------------------------------- | -------------------------------------------- | -------------------- |
| Danger / over budget / rejected   | red-800 `#991B1B` on red-100 `#FEE2E2`       | red-600 `#DC2626`    |
| Attention / exception             | orange-800 `#9A3412` on orange-100 `#FFEDD5` | orange-600 `#EA580C` |
| Information                       | blue-800 `#1E40AF` on blue-100 `#DBEAFE`     | blue-700 `#1D4ED8`   |
| Waiting / warning                 | amber-800 on amber-100                       | amber-500            |
| Done / approved / paid / received | green-800 on green-100                       | green-700            |

### Contrast (WCAG 2.2 AA: 4.5:1 for text, 3:1 for large text and UI shapes)

`frontend/scripts/check-contrast.mjs` reads `tokens.css` and `chart-tokens.css` and checks 57 pairings in each theme
(114 in all): body, secondary and muted text on page, card and menu surfaces; brand text, the brand fill and the
primary button label (default and hover); accent and danger buttons; every status chip tone plus the neutral chip;
status text on cards (stat-tile trends, error messages); the sidebar item, heading, active item and marker; the
sidebar Copilot card title, description and link; the focus ring on page, card, menu, sidebar, brand tint and Copilot
card; control borders; and chart series 1 to 6 against the card. It exits non-zero on any failure and also fails if
the explicit and system dark blocks drift apart. Its output is the authoritative table. Lowest text pairs at the time
of writing: light 4.83:1 (danger button label), dark 5.04:1 (brand link on its tint). Lowest UI shape: 3.19:1 (chart
series 3, light). Where a pairing fails, the token value changes, never the threshold.

Rules that follow: the primary button is **teal-700 (hover 800), not 500/600** (white on teal-600 is 3.7:1); ink-400
is for disabled controls and decorative borders only, never text in light theme; `--border` is decorative and exempt,
`--border-strong` is the 3:1 control edge. Green never carries the brand, so a primary button and an approved chip are
never confusable.

### Semantic tokens

Defined per theme in `tokens.css`; Tailwind names in the last column.

| Token                                            | Light                                   | Dark                                    | Tailwind                                                 |
| ------------------------------------------------ | --------------------------------------- | --------------------------------------- | -------------------------------------------------------- |
| `--bg` page                                      | ink-50                                  | ink-950                                 | `bg-bg`                                                  |
| `--surface` cards                                | white                                   | ink-900                                 | `bg-surface`                                             |
| `--surface-raised` modals, menus                 | white                                   | ink-800                                 | `bg-surface-raised`                                      |
| `--border` decorative dividers                   | ink-200                                 | ink-700                                 | `border-border`                                          |
| `--border-strong` control edges (3:1)            | ink-500                                 | ink-400                                 | `border-border-strong`                                   |
| `--text-primary`                                 | ink-900                                 | ink-50                                  | `text-text-primary`                                      |
| `--text-secondary`                               | ink-600                                 | ink-200                                 | `text-text-secondary`                                    |
| `--text-muted` placeholders, hints               | ink-600                                 | ink-300                                 | `text-text-muted`                                        |
| `--brand` buttons, links, active nav             | teal-700                                | teal-400                                | `bg-brand`, `text-brand`                                 |
| `--brand-hover`                                  | teal-800                                | teal-300                                | `bg-brand-hover`                                         |
| `--on-brand` text on brand                       | white                                   | ink-950                                 | `text-on-brand`                                          |
| `--brand-subtle` / `-fg` tint and its text       | teal-50 / 800                           | teal-900 / 200                          | `bg-brand-subtle`                                        |
| `--accent` / `--on-accent`                       | amber-400 / ink-950                     | amber-400 / ink-950                     | `bg-accent text-accent-fg`                               |
| `--focus` ring                                   | teal-700                                | teal-300                                | `ring-focus`                                             |
| `--sidebar-bg`, `--sidebar-active-bg` / `-fg`    | surface, brand-subtle / brand-subtle-fg | ink-900, brand-subtle / brand-subtle-fg | `bg-sidebar`, `bg-sidebar-active text-sidebar-active-fg` |
| `--copilot-card-bg` / `-fg` sidebar Copilot card | brand-subtle / brand-subtle-fg          | brand-subtle / brand-subtle-fg          | `bg-copilot-card text-copilot-card-fg`                   |
| `--success-*` bg / fg                            | green-100 / 800                         | green-900 / 100                         | `bg-success-bg text-success-fg`                          |
| `--warning-*`                                    | amber-100 / 800                         | amber-900 / 100                         | `bg-warning-bg text-warning-fg`                          |
| `--danger-*`                                     | red-100 / 800                           | red-900 / 100                           | `bg-danger-bg text-danger-fg`                            |
| `--danger-solid` / `--on-danger-solid`           | red-600 / white                         | red-400 / ink-950                       | `bg-danger-solid text-danger-on`                         |
| `--attention-*`                                  | orange-100 / 800                        | orange-900 / 100                        | `bg-attention-bg text-attention-fg`                      |
| `--info-*`                                       | blue-100 / 800                          | blue-900 / 100                          | `bg-info-bg text-info-fg`                                |

The company's own brand colour from Settings (`--company-brand`) is used for the logo tile and sign-in panel only;
buttons keep the verified teal so contrast never depends on a customer's colour choice. Amber is a fill, never a
thin line on white (1.7:1), so it has no UI-boundary pairing.

### Spacing, radius, elevation, motion

- **Spacing:** 4 px base, Tailwind's scale (0, 0.5, 1, 2, 3, 4, 5, 6, 8, 10, 12, 16) plus `18` (72 px) and `22` (88 px).
  Page gutter 24 px (16 px under 768 px), card padding 20 px (`Card padding="md"`).
- **Radii** (`rounded-control`, `-card`, `-overlay`, `-hero`): 8 (inputs, buttons, menu rows), 12 (cards, dialogs, the
  command palette), 16 (drawers and legacy overlays), 20 (hero and brand panels). Chips and avatars are `rounded-full`.
- **Elevation:** cards and inputs use a 1 px border and no shadow. Menus, popovers, dialogs, drawers, toasts and the
  command palette use one soft shadow, `shadow-elev-2`
  (`0 4px 8px rgb(15 20 36 / .06), 0 8px 24px rgb(15 20 36 / .10)`; black at higher opacity in dark, with a 1 px
  `border-border` so edges stay visible). `shadow-elev-1` and `-3` remain defined for legacy screens and are not used by
  the base components.
- **Motion** (`duration-fast/base/slow`, `ease-standard`): 120 ms (hover, focus), 160 ms (menus, toasts, backdrops),
  200 ms (dialogs, drawers); easing `cubic-bezier(.2, .8, .2, 1)`. Only animate `opacity` and `transform` where possible.
- **Reduced motion:** a global `@media (prefers-reduced-motion: reduce)` rule in `index.css` sets `animation: none` and
  `transition: none` on everything and disables smooth scrolling. Never rely on motion to convey state.

## Themes and dark-mode rules

- Light is `:root`. Dark applies under `.dark` or `[data-theme="dark"]`; `prefers-color-scheme: dark` applies only when
  `<html>` has no `data-theme`. `lib/theme.tsx` (`ThemeProvider`, `useTheme()` returning `mode`, `resolved`, `setMode`)
  stores `light | dark | system` under the `pf-theme` localStorage key (failures are swallowed) and sets `data-theme` plus
  the `dark` class. `public/theme-init.js` applies it before first paint (an external file because the CSP is
  `script-src 'self'`). The default is `light` until every screen is tokenised (Step C), then `system`.
- Dark is not an inversion: surfaces step up in lightness (950, 900, 800), brand and status text step down in
  saturation, status badges use the 100 step on a 900 fill. Use semantic tokens so the switch is automatic; raw
  `slate-*`, `white` and `brand-NNN` classes do not adapt and are legacy.
- Use `dark:` variants only for one-off adjustments; they match `.dark` or `data-theme="dark"`.

## Accessibility rules (WCAG 2.2 AA)

- Text 4.5:1, large text (18 px bold or 24 px) and UI shapes (focus ring, control border, icon) 3:1, in both themes.
- Never put ink-400 or lighter on a light surface for text. Placeholders use `text-text-muted`.
- Visible focus ring on every interactive element: 2 px `--focus`, 2 px offset. Never `outline: none` without a ring.
- State is never colour alone: badges carry a word, errors an icon and message, selection a shape change.
- Full keyboard operation, labelled controls with unique names, `aria-live` for toasts and async results, 44 px touch
  targets on mobile, `prefers-reduced-motion` honoured.

## Typography

**Inter** (`@fontsource-variable/inter`, exact pin, variable weight axis) is `font-sans`. The only other family is
**JetBrains Mono** (`@fontsource-variable/jetbrains-mono`) for document numbers (`font-mono`, `.doc-number`). Both are
imported in `main.tsx` and bundled; no CDN.

| Role                              | Tailwind                              | Size / line | Weight                  | Tracking |
| --------------------------------- | ------------------------------------- | ----------- | ----------------------- | -------- |
| Display (landing hero)            | `text-display-xl`                     | 56 / 60     | 800                     | -0.03em  |
| Display large (landing)           | `text-display-lg`                     | 40 / 44     | 800                     | -0.025em |
| Display medium (landing, sign-in) | `text-display-md`                     | 32 / 38     | 700                     | -0.02em  |
| Display small (landing)           | `text-display-sm`                     | 24 / 30     | 700                     | -0.015em |
| Page title                        | `text-page-title`                     | 28 / 34     | 700                     | -0.02em  |
| Stat figure (tabular)             | `text-stat`                           | 28 / 32     | 700                     | -0.015em |
| Section title                     | `text-title`                          | 18 / 26     | 600                     | -0.005em |
| Body                              | `text-body`                           | 14 / 22     | 400                     | 0        |
| Table text                        | `text-cell`                           | 13 / 20     | 400 to 500              | 0        |
| Caption, chip, labels             | `text-caption`, `text-xs font-medium` | 12 / 16     | 500, uppercase optional | +0.04em  |

- **Tabular numerals** are applied by default (`index.css`) to `td`, `th`, `.tabular`, `.amount` (also right-aligned) and
  `[data-kpi]`; use `tabular-nums` on chart axes.
- **Document numbers** (`PO-2026-00042`, `PR-2026-00007`) use a monospace face at 0.95 em so they read as identifiers.

## Money, number and date formatting

All of it lives in `frontend/src/lib/format.ts` (re-exported from `lib/formatting.ts` and `lib/utils.ts`), uses `Intl`
only, and reads the company settings (`configureFormatting`: currency, time zone, date pattern, locale).

| Helper                                                               | Rule                                                                                                                                                                                     |
| -------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `formatMoney(amount, currency?, locale?)`                            | Decimal strings are formatted exactly (no float round trip). Decimals come from the currency (JPY 0, EUR 2, BHD 3). Negatives keep the locale's minus sign. Right-align, class `amount`. |
| `formatCompactMoney`                                                 | 1.3M style for KPI tiles only; the exact figure goes in a tooltip or the detail view.                                                                                                    |
| `formatNumber(value, options?)`, `formatPercent(points, digits = 1)` | Percent takes points (92.5 gives 92.5%), never divide first.                                                                                                                             |
| `formatDate`, `formatDateTime`                                       | The company's `date_format` pattern in the company time zone; a calendar date is never shifted by zone; time is 24 h.                                                                    |
| `formatRelative`                                                     | "3 hours ago" for feeds and notifications, with the absolute date in a title attribute.                                                                                                  |
| null, undefined, "", unparsable                                      | Show an em dash.                                                                                                                                                                         |

Locale: the company stores a country, not a locale, so it is the browser language combined with the company country
(`deriveLocale`), falling back to the browser language, then en-US.

## Do and don't

- Do use semantic tokens, `rounded-card`, `duration-base ease-standard`, and `shadow-elev-2` only on menus and dialogs.
- Do right-align amounts with tabular numerals and give every status a word.
- Do keep one primary action per view.
- Do use the mono face (`.doc-number`) only for document numbers.
- Don't hand-build currency, percent or date strings, and don't call `toFixed` for display.
- Don't use raw hex values, ink-400 text, or amber as a thin line on white. Don't use green for the brand.
- Don't animate layout properties or ignore `prefers-reduced-motion`.
- Don't load fonts from a CDN; they are self-hosted and the CSP is `font-src 'self' data:`.

## Components (shown in the dev-only `/design-system` route in every state)

Colour, type and shape foundations; buttons and icon buttons (primary, secondary, ghost, danger; default, hover, pressed,
focus, disabled, loading), inputs, selects, combobox, date range picker,
data table (sort, filter, column visibility, pagination, row selection, sticky header, compact and comfortable
density), status chips (a word and an icon for every status of requests, orders, invoices, payment runs, deliveries,
returns, amendments, approvals, supplier documents, bank details, email and Copilot runs and documents), KPI cards with sparkline, charts themed from tokens with custom tooltips, modal, drawer, tabs,
toasts, skeletons, empty states with original SVG illustrations in one line-and-fill style, confirm dialog, command
palette (Ctrl+K) with recent items and actions, keyboard shortcut help (?), lifecycle stepper, activity timeline, diff
viewer and file dropzone.

## Layout patterns

- **App shell:** collapsible sidebar grouped by workflow (Plan, Buy, Receive, Pay, Insight, Admin) with badges,
  breadcrumbs, global search, theme toggle, notification centre and user menu in the top bar.
- **Document pages** (request, order, invoice, payment run): lifecycle stepper on top, sticky action bar showing only
  the actions the signed-in user may take, a summary panel on the right, an activity timeline with comments below.
- **Forms:** inline validation next to the field, unsaved-changes warning, optimistic updates that roll back with an
  error toast.
- **Responsive:** designed down to 360 px; tables become stacked cards under 640 px; the sidebar becomes a drawer.
