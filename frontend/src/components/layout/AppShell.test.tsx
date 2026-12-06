import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ThemeProvider } from "@/lib/theme";
import { mockGet, renderWithProviders } from "@/test/render";

import { AppShell } from "./AppShell";

const settings = {
  company_name: "Northbeam",
  brand_color: "#0F766E",
  logo_url: null,
  base_currency_code: "EUR",
  fiscal_year_start_month: 4,
};
const copilotOn = { enabled: true, can_ask: true, can_manage_documents: false, can_run_agent: false };

function serve(copilot: Record<string, boolean> = copilotOn) {
  return mockGet({
    "/company-settings": settings,
    "/approvals/queue": { items: [], total: 4 },
    "/copilot/status": { can_approve_agent: false, ...copilot },
    "/notifications/unread-count": { unread: 0 },
  });
}

function renderShell() {
  return renderWithProviders(
    <ThemeProvider>
      <Routes>
        <Route element={<AppShell />}>
          <Route path="/dashboard" element={<h1>Dashboard page</h1>} />
          <Route path="/requests" element={<h1>Requests page</h1>} />
        </Route>
      </Routes>
    </ThemeProvider>,
    { route: "/dashboard", permissions: ["request:create"] },
  );
}

describe("AppShell landmarks and mobile drawer", () => {
  afterEach(() => vi.restoreAllMocks());

  it("keeps the skip link, the banner, the main landmark and the labelled navigation", async () => {
    serve();
    renderShell();

    expect(screen.getByRole("link", { name: "Skip to content" })).toHaveAttribute("href", "#main");
    expect(screen.getByRole("banner")).toBeInTheDocument();
    expect(screen.getByRole("main")).toHaveAttribute("id", "main");
    expect(await screen.findByRole("navigation", { name: "Main" })).toBeInTheDocument();
  });

  it("has a visible menu button that opens a labelled navigation dialog and moves focus inside", () => {
    serve();
    renderShell();

    const trigger = screen.getByRole("button", { name: "Open navigation" });
    trigger.focus();
    fireEvent.click(trigger);

    const dialog = screen.getByRole("dialog", { name: "Navigation" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog.contains(document.activeElement)).toBe(true);
  });

  it("closes on Escape and gives focus back to the menu button", () => {
    serve();
    renderShell();
    const trigger = screen.getByRole("button", { name: "Open navigation" });
    trigger.focus();
    fireEvent.click(trigger);

    fireEvent.keyDown(document, { key: "Escape" });

    expect(screen.queryByRole("dialog", { name: "Navigation" })).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("closes from the scrim and from the close button", () => {
    serve();
    renderShell();
    fireEvent.click(screen.getByRole("button", { name: "Open navigation" }));
    const scrim = document.querySelector(".scrim");
    expect(scrim).not.toBeNull();
    fireEvent.click(scrim as Element);
    expect(screen.queryByRole("dialog", { name: "Navigation" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open navigation" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog", { name: "Navigation" })).not.toBeInTheDocument();
  });

  it("wraps Tab inside the open drawer instead of leaving it", () => {
    serve();
    renderShell();
    fireEvent.click(screen.getByRole("button", { name: "Open navigation" }));
    const dialog = screen.getByRole("dialog", { name: "Navigation" });
    const focusable = Array.from(dialog.querySelectorAll<HTMLElement>("a[href], button:not([disabled])"));
    const last = focusable[focusable.length - 1];

    last.focus();
    fireEvent.keyDown(document, { key: "Tab" });

    expect(focusable[0]).toHaveFocus();
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(last).toHaveFocus();
  });

  it("follows a link and closes itself", async () => {
    serve();
    renderShell();
    fireEvent.click(screen.getByRole("button", { name: "Open navigation" }));

    fireEvent.click(within(screen.getByRole("dialog")).getByRole("link", { name: "Requests" }));

    expect(await screen.findByRole("heading", { name: "Requests page" })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Navigation" })).not.toBeInTheDocument());
  });

  it("shows the Copilot card inside the drawer too, when the Copilot is available", async () => {
    serve();
    renderShell();
    fireEvent.click(screen.getByRole("button", { name: "Open navigation" }));

    const dialog = screen.getByRole("dialog", { name: "Navigation" });
    expect(await within(dialog).findByRole("link", { name: /Open Copilot/ })).toHaveAttribute("href", "/copilot");
  });
});

describe("Top bar", () => {
  afterEach(() => vi.restoreAllMocks());

  it("opens the command palette from the search button and shows the shortcut hint", async () => {
    serve();
    renderShell();

    const search = screen.getByRole("button", { name: /^Search anything/ });
    expect(search).toHaveTextContent(/Ctrl K|⌘ K/);
    fireEvent.click(search);

    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });

  it("shows the company, base currency and fiscal year start in the account menu", async () => {
    serve();
    renderShell();

    const button = screen.getByRole("button", { name: /Account menu, Me Myself/ });
    expect(button).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(button);

    const panel = await screen.findByRole("region", { name: "Account" });
    await waitFor(() => expect(within(panel).getByText("Northbeam")).toBeInTheDocument());
    expect(within(panel).getByText("EUR")).toBeInTheDocument();
    expect(within(panel).getByText("April")).toBeInTheDocument();
    expect(within(panel).getByRole("link", { name: "Your profile" })).toHaveAttribute("href", "/profile");
    expect(within(panel).getByRole("button", { name: "Sign out" })).toBeInTheDocument();
  });

  it("closes the account menu on Escape and returns focus to its button", () => {
    serve();
    renderShell();
    const button = screen.getByRole("button", { name: /Account menu/ });
    button.focus();
    fireEvent.click(button);

    fireEvent.keyDown(document, { key: "Escape" });

    expect(screen.queryByRole("region", { name: "Account" })).not.toBeInTheDocument();
    expect(button).toHaveFocus();
  });

  it("keeps the theme toggle and the notification bell", () => {
    serve();
    renderShell();

    expect(screen.getByRole("button", { name: /^Theme:/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Notifications/ })).toBeInTheDocument();
  });
});
