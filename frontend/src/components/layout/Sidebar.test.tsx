import { screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { mockGet, renderWithProviders } from "@/test/render";

import { Sidebar } from "./Sidebar";

const settings = { company_name: "Northbeam", brand_color: "#0F766E", logo_url: null };

function serve(total: number) {
  return mockGet({ "/company-settings": settings, "/approvals/queue": { items: [], total } });
}

describe("Sidebar", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows how many approvals are waiting, equal to the queue total", async () => {
    serve(3);
    renderWithProviders(<Sidebar />);

    expect(await screen.findByLabelText("3 waiting for you")).toHaveTextContent("3");
  });

  it("asks the queue for a single item, since only the total is needed", async () => {
    const get = serve(2);
    renderWithProviders(<Sidebar />);

    await screen.findByLabelText("2 waiting for you");
    expect(get).toHaveBeenCalledWith("/approvals/queue", { params: { page: 1, page_size: 1 } });
  });

  it("hides the badge when nothing is waiting", async () => {
    const get = serve(0);
    renderWithProviders(<Sidebar />);

    await waitFor(() => expect(get).toHaveBeenCalledWith("/approvals/queue", expect.anything()));
    expect(screen.getByRole("link", { name: /Approvals/ })).toBeInTheDocument();
    expect(screen.queryByLabelText(/waiting for you/)).not.toBeInTheDocument();
  });

  it("shows the new pages only to people who may use them", () => {
    serve(0);
    renderWithProviders(<Sidebar />);

    expect(screen.getByRole("link", { name: "Approvals" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Catalog" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Requests" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Budgets" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Approval settings" })).not.toBeInTheDocument();
  });

  it("lists email templates next to settings for people who manage settings only", () => {
    serve(0);
    const { unmount } = renderWithProviders(<Sidebar />);
    expect(screen.queryByRole("link", { name: "Email templates" })).not.toBeInTheDocument();
    unmount();

    serve(0);
    renderWithProviders(<Sidebar />, { permissions: ["settings:manage"] });
    expect(screen.getByRole("link", { name: "Email templates" })).toHaveAttribute("href", "/settings/email-templates");
  });

  it("shows Requests for an approver, Budgets for a reader and settings for an approval manager", () => {
    serve(0);
    renderWithProviders(<Sidebar />, { permissions: ["request:approve", "budget:read", "approval:manage"] });

    expect(screen.getByRole("link", { name: "Requests" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Budgets" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Approval settings" })).toBeInTheDocument();
  });

  it("lists exports, personal data and payment runs only for people holding their permissions", () => {
    serve(0);
    const { unmount } = renderWithProviders(<Sidebar />);
    for (const name of ["Exports", "Personal data", "Payment runs"]) {
      expect(screen.queryByRole("link", { name })).not.toBeInTheDocument();
    }
    unmount();

    serve(0);
    renderWithProviders(<Sidebar />, { permissions: ["export:read", "gdpr:manage", "invoice:read"] });
    expect(screen.getByRole("link", { name: "Exports" })).toHaveAttribute("href", "/exports");
    expect(screen.getByRole("link", { name: "Personal data" })).toHaveAttribute("href", "/gdpr");
    expect(screen.getByRole("link", { name: "Payment runs" })).toHaveAttribute("href", "/payment-runs");
  });

  describe("Copilot link", () => {
    const status = { enabled: true, can_ask: true, can_manage_documents: false, can_run_agent: false };

    function serveWithStatus(value: Record<string, boolean> | null) {
      return mockGet({
        "/company-settings": settings,
        "/approvals/queue": { items: [], total: 0 },
        ...(value ? { "/copilot/status": { can_approve_agent: false, ...value } } : {}),
      });
    }

    it("appears once the Copilot is on and the person may use it", async () => {
      serveWithStatus(status);
      renderWithProviders(<Sidebar />);

      expect(await screen.findByRole("link", { name: "Copilot" })).toHaveAttribute("href", "/copilot");
    });

    it("stays hidden while the Copilot is off", async () => {
      const get = serveWithStatus({ ...status, enabled: false, can_ask: false });
      renderWithProviders(<Sidebar />);

      await waitFor(() => expect(get).toHaveBeenCalledWith("/copilot/status"));
      expect(screen.queryByRole("link", { name: "Copilot" })).not.toBeInTheDocument();
    });

    it("stays hidden for a person with no Copilot permission", async () => {
      const get = serveWithStatus({ ...status, can_ask: false });
      renderWithProviders(<Sidebar />);

      await waitFor(() => expect(get).toHaveBeenCalledWith("/copilot/status"));
      expect(screen.queryByRole("link", { name: "Copilot" })).not.toBeInTheDocument();
    });

    it("stays hidden when the status cannot be read", async () => {
      const get = serveWithStatus(null);
      renderWithProviders(<Sidebar />);

      await waitFor(() => expect(get).toHaveBeenCalledWith("/copilot/status"));
      expect(screen.queryByRole("link", { name: "Copilot" })).not.toBeInTheDocument();
    });
  });
});
