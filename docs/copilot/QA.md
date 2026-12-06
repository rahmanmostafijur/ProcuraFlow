# Copilot screens: browser QA record

Run on 2026-12-06 in a visible Chromium window driven by Playwright, with an axe-core scan of every capture.
Script: `frontend/scripts/copilot-qa.mjs`. Images: `docs/copilot/screens/` (29 PNG files and `report.json`).

## What was run against what

- Backend: the Docker image built from this branch, run as a container on port 8010 with `COPILOT_PROVIDER=fake`
  (fake chat model, hashed bag-of-words embedding, in-memory vector store) and demo mode off, on PostgreSQL 16.
- Frontend: the Vite dev server on port 5180, proxying to that backend.
- Data: invented. Four documents (a three-page contract, a price list, a restricted finance policy, a scanned PDF with
  no text layer), three catalogue prices, and a purchase request approved by a department manager.
- Users: an administrator, an officer who starts the recommendation, and a manager who approves it.
- **No AWS or Pinecone service was called.** What the answers say comes from the fake model, so the wording of
  explanations (for example the repeated sentences under "Why") says nothing about real model output.

## Screens and combinations

Each screen was captured at 375 px and 1920 px wide, in light and dark: 4 combinations, 29 captures in all.

| Screen | Files | State shown |
|---|---|---|
| Ask tab, empty | `ask-empty-*` | Question box before asking |
| Ask tab, answer | `ask-answer-with-citations-*` | An answer citing document and page |
| Ask tab, no answer | `ask-no-answer-*` | "Not found in your documents" |
| Documents tab | `documents-list-*` | Upload form; ready, failed (no text layer, Try again) and restricted documents |
| Request, starter | `recommendation-starter-*` | The recommendation for the person who started it: Reject only, with the reason they cannot approve |
| Request, approver | `recommendation-approver-*` | Approve and Reject panel for a different person |
| Confirmation | `approve-confirmation-*` | The "Create draft purchase orders" dialog |
| Approved | `recommendation-approved-1920-dark` | After approval: orders linked, request converted, toast (last combination only) |

## What was looked at by eye, and what was not

Looked at by eye, in the final set of images: `ask-no-answer-375-light`, `ask-answer-with-citations-1920-light`,
`documents-list-375-dark`, `recommendation-starter-1920-light`, `approve-confirmation-375-dark`,
`approve-confirmation-1920-light`, `recommendation-approved-1920-dark`. That is 7 of 29.

Looked at by eye in an earlier pass of the same script, whose files were then replaced: `recommendation-approver-375-light`,
`recommendation-approver-1920-dark`, `ask-answer-with-citations-375-dark`, `documents-list-1920-light`. That pass
predates the fixes below, so these four are not evidence about the final images.

Not looked at by eye: the other 22 final images. They were covered only by the automated checks (axe at serious or
critical impact, horizontal overflow, browser console errors), which pass on every capture; a scan cannot see an ugly
layout. Open the images before relying on them.

Not checked at all: keyboard-only use of the new screens beyond what axe reports, a screen reader, widths between 375 px
and 1920 px, reduced motion, a real (slow) model, and the Windows dev server with the agent.

## Defects found and fixed

1. **The first agent request never answered.** Found by this run, not by the unit tests. LangGraph's last two checkpoint
   migrations use `CREATE INDEX CONCURRENTLY`, which waits for every open transaction in the database, including the
   request's own session. The tables are now prepared when the application starts, and opening the checkpointer inside a
   request has a 30 second limit that answers 503. Tests: `test_copilot_checkpointer_startup.py`.
2. **A small vertical scrollbar beside the tab row** (Copilot page, both widths). The selected tab's `-mb-px` stuck out
   of an `overflow-x-auto` box. Fixed in `components/ui/Tabs.tsx`; the tab list's scroll height now equals its client
   height (45 px at 375 px wide). This is a CSS detail jsdom cannot see, so there is no unit test for it.
3. **The request page's lines table scrolled sideways at 375 px but could not take keyboard focus** (axe
   `scrollable-region-focusable`). It is now a named region with `tabindex="0"`. Test in `RequestDetailPage.test.tsx`.
4. **The "Order N" links in the approved line were told apart from the text by colour alone** (axe
   `link-in-text-block`). They are now underlined. Test in `AgentRunPanel.test.tsx`.

## Final automated result

29 captures: 0 serious or critical axe findings, no horizontal overflow, 0 console errors. The login page asks for
demo accounts and gets 404 when demo mode is off; that is intended, and the script ignores errors from the login step.

## Notes for whoever runs it again

The script starts a recommendation on a request and approves it on the last pass, so each full run needs a request that
a department manager has approved and that has not been converted. The Ask step is rate limited per user, as designed
(`COPILOT_ASK_LIMIT_PER_HOUR`, 30 by default); a full pass asks 8 questions.
