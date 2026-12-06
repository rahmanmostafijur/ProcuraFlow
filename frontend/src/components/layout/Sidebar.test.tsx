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
  describe("Copilot card and foot", () => {
    const on = { enabled: true, can_ask: true, can_manage_documents: false, can_run_agent: false };

    function serveStatus(value: Record<string, boolean> | null) {
      return mockGet({
        "/company-settings": settings,
        "/approvals/queue": { items: [], total: 0 },
        ...(value ? { "/copilot/status": { can_approve_agent: false, ...value } } : {}),
      });
    }

    it("shows an honest card with a link when the Copilot is on and the person may use it", async () => {
      serveStatus(on);
      renderWithProviders(<Sidebar />);

      const card = await screen.findByTestId("copilot-card");
      expect(card).toHaveTextContent("Procurement Copilot");
      expect(card).toHaveTextContent("Ask questions about your uploaded contracts.");
      expect(card).not.toHaveTextContent(/AI-powered/i);
      expect(screen.getByRole("link", { name: /Open Copilot/ })).toHaveAttribute("href", "/copilot");
    });

    it("shows the card to a person who may only manage documents", async () => {
      serveStatus({ ...on, can_ask: false, can_manage_documents: true });
      renderWithProviders(<Sidebar />);

      expect(await screen.findByTestId("copilot-card")).toBeInTheDocument();
    });

    it.each([
      ["the Copilot is off", { ...on, enabled: false }],
      ["the person has no Copilot permission", { ...on, can_ask: false }],
      ["the status cannot be read", null],
    ])("hides the card when %s", async (_name, value) => {
      const get = serveStatus(value);
      renderWithProviders(<Sidebar />);

      await waitFor(() => expect(get).toHaveBeenCalledWith("/copilot/status"));
      expect(screen.queryByTestId("copilot-card")).not.toBeInTheDocument();
    });

    it("labels the version at the foot", () => {
      serveStatus(null);
      renderWithProviders(<Sidebar />);

      expect(screen.getByText(/^v\d+\.\d+\.\d+/)).toBeInTheDocument();
    });

    it("hides the card and the version while the sidebar is collapsed", async () => {
      window.localStorage.setItem("pf-sidebar-collapsed", "1");
      try {
        serveStatus(on);
        renderWithProviders(<Sidebar />);

        await screen.findByRole("button", { name: "Expand sidebar" });
        expect(screen.queryByTestId("copilot-card")).not.toBeInTheDocument();
        expect(screen.queryByText(/^v\d+\.\d+\.\d+/)).not.toBeInTheDocument();
      } finally {
        window.localStorage.removeItem("pf-sidebar-collapsed");
      }
    });
  });

  describe("groups and current page", () => {
    it("lists the group headings and marks the current page with aria-current", () => {
      serve(0);
      renderWithProviders(<Sidebar />, { route: "/approvals" });

      expect(screen.getByText("Buy")).toBeInTheDocument();
      expect(screen.getByText("Receive and pay")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Approvals" })).toHaveAttribute("aria-current", "page");
      expect(screen.getByRole("link", { name: "Catalog" })).not.toHaveAttribute("aria-current");
    });

    it("puts the approvals count on the Approvals link only", async () => {
      serve(5);
      renderWithProviders(<Sidebar />);

      const badge = await screen.findByLabelText("5 waiting for you");
      expect(screen.getByRole("link", { name: /Approvals/ })).toContainElement(badge);
      expect(screen.getAllByLabelText(/waiting for you/)).toHaveLength(1);
    });
  });
});
