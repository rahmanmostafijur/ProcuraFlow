import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeAll, beforeEach, describe, expect, it, type MockInstance, vi } from "vitest";

import { apiClient } from "@/api/client";
import type { DashboardSummary, RecentActivityItem } from "@/api/types";
import { useAuth } from "@/lib/auth-context";
import { testUser } from "@/test/render";

import { DashboardPage } from "./DashboardPage";

vi.mock("@/lib/auth-context", () => ({ useAuth: vi.fn() }));

beforeAll(() => {
  // jsdom has no ResizeObserver, which recharts' ResponsiveContainer needs.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

const RECENT_ACTIVITY_URL = "/dashboard/recent-activity";

const summary: DashboardSummary = {
  total_purchase_orders: 3,
  pending_orders: 1,
  completed_orders: 1,
  supplier_count: 2,
  inventory_value: "100.00",
  low_stock_products: 0,
  upcoming_deliveries: 4,
  payables_outstanding: "5000.00",
  payables_overdue: "1200.00",
  invoices_needing_attention: 2,
};

const activity: RecentActivityItem[] = [
  {
    id: 1,
    action: "supplier_created",
    entity_type: "supplier",
    entity_id: 7,
    created_at: "2026-10-01T12:00:00Z",
    user_name: "Ada Admin",
  },
];

const person = { id: 2, full_name: "Tom Becker", email: "tom@example.com" };
const queue = {
  total: 7,
  items: [
    {
      document_type: "purchase_request",
      document_id: 9,
      po_id: null,
      label: "PR-2026-00009",
      title: "Office chairs",
      amount_base: "818.60",
      requester: person,
      submitted_at: "2026-10-01T09:00:00Z",
      step_order: 1,
      steps_total: 1,
      rule_name: null,
      on_behalf_of: null,
    },
  ],
};
const exceptionInvoices = {
  items: [
    {
      id: 31,
      supplier: { id: 4, name: "Atlas Industrial" },
      purchase_order: { id: 12, po_number: "PO-2026-00012" },
      invoice_number: "INV-8831",
      currency_code: "USD",
      grand_total: "6240.00",
      status: "exception",
    },
  ],
  total: 1,
  page: 1,
  page_size: 5,
  total_pages: 1,
  totals: { by_status: {}, needing_attention: 2, payables_outstanding: "5000.00", payables_overdue: "1200.00" },
};
const suppliers = [
  { supplier_id: 1, supplier_name: "Atlas Industrial", order_count: 3, total_spend: "9000.00" },
  { supplier_id: 2, supplier_name: "Quiet Supplier", order_count: 0, total_spend: "0.00" },
];
const trends = [
  { month: "2026-09", total_spend: "4000.00", order_count: 2 },
  { month: "2026-10", total_spend: "6000.00", order_count: 3 },
];

const baseResponses: Record<string, unknown> = {
  "/dashboard/summary": summary,
  "/dashboard/monthly-trends": trends,
  "/approvals/queue": queue,
  "/reports/supplier-performance": suppliers,
  "/supplier-invoices": exceptionInvoices,
  [RECENT_ACTIVITY_URL]: activity,
};
let responses: Record<string, unknown> = baseResponses;

function signInWith(...codes: string[]) {
  vi.mocked(useAuth).mockReturnValue({
    user: { ...testUser, full_name: "Maya Rahman" },
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    hasPermission: (code: string) => codes.includes(code),
  });
}

function renderDashboard() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

let getSpy: MockInstance<typeof apiClient.get>;

function requestedUrls(): unknown[] {
  return getSpy.mock.calls.map(([url]) => url);
}

describe("DashboardPage activity feed", () => {
  beforeEach(() => {
    responses = baseResponses;
    getSpy = vi
      .spyOn(apiClient, "get")
      .mockImplementation((url: string) =>
        responses[url] instanceof Error ? Promise.reject(responses[url]) : Promise.resolve({ data: responses[url] }),
      );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows recent activity to users who can read the audit log", async () => {
    signInWith("audit:read");

    renderDashboard();

    expect(await screen.findByText("Recent activity")).toBeInTheDocument();
    expect(await screen.findByText("Ada Admin")).toBeInTheDocument();
    expect(await screen.findByText(/added a supplier/)).toBeInTheDocument();
    expect(screen.queryByText(/supplier created/)).not.toBeInTheDocument();
    expect(requestedUrls()).toContain(RECENT_ACTIVITY_URL);
  });

  it("neither requests nor renders recent activity without audit:read", async () => {
    signInWith("po:create");

    renderDashboard();

    expect(await screen.findByRole("table", { name: "Monthly spend" })).toBeInTheDocument();
    expect(screen.queryByText("Recent activity")).not.toBeInTheDocument();
    expect(requestedUrls()).not.toContain(RECENT_ACTIVITY_URL);
  });
});

describe("DashboardPage tiles, charts and attention table", () => {
  beforeEach(() => {
    responses = baseResponses;
    getSpy = vi
      .spyOn(apiClient, "get")
      .mockImplementation((url: string) =>
        responses[url] instanceof Error ? Promise.reject(responses[url]) : Promise.resolve({ data: responses[url] }),
      );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("greets the signed-in person by first name, without an emoji", async () => {
    signInWith();
    renderDashboard();

    const heading = await screen.findByRole("heading", { level: 1 });
    expect(heading.textContent).toMatch(/^Good (morning|afternoon|evening), Maya$/);
  });

  it("shows tiles with figures from the API, each a link to the list it counts", async () => {
    signInWith();
    renderDashboard();

    const approvals = await screen.findByRole("link", { name: /Waiting for your approval/ });
    expect(approvals).toHaveAttribute("href", "/approvals");
    await waitFor(() => expect(approvals).toHaveTextContent("7"));
    expect(screen.getByRole("link", { name: /Upcoming deliveries/ })).toHaveTextContent("4");
    expect(screen.getByRole("link", { name: /Pending orders/ })).toHaveTextContent("3 raised, 1 completed");
    expect(screen.getByRole("link", { name: /Low stock products/ })).toBeInTheDocument();
  });

  it("shows overdue payables only to people who may read invoices", async () => {
    signInWith();
    const { unmount } = renderDashboard();
    await screen.findByRole("link", { name: /Pending orders/ });
    expect(screen.queryByText("Overdue payables")).not.toBeInTheDocument();
    expect(requestedUrls()).not.toContain("/supplier-invoices");
    unmount();

    signInWith("invoice:read");
    renderDashboard();
    const tile = await screen.findByRole("link", { name: /Overdue payables/ });
    expect(tile).toHaveAttribute("href", "/invoices");
    await waitFor(() => expect(tile).toHaveTextContent("2 invoices need attention"));
  });

  it("lists approvals that wait for the person, each linking to its document", async () => {
    signInWith();
    renderDashboard();

    const link = await screen.findByRole("link", { name: "Review PR-2026-00009" });
    expect(link).toHaveAttribute("href", "/requests/9");
    expect(screen.getByText("Your approval")).toBeInTheDocument();
    expect(screen.getByText("Tom Becker")).toBeInTheDocument();
    expect(screen.queryByText("INV-8831")).not.toBeInTheDocument();
  });

  it("adds invoices that failed matching for invoice readers", async () => {
    signInWith("invoice:read");
    renderDashboard();

    const link = await screen.findByRole("link", { name: "Open INV-8831" });
    expect(link).toHaveAttribute("href", "/invoices/31");
    expect(screen.getByText("Exception")).toBeInTheDocument();
    expect(screen.getByText("Atlas Industrial", { selector: "td" })).toBeInTheDocument();
  });

  it("says so when nothing needs attention", async () => {
    responses = { ...baseResponses, "/approvals/queue": { items: [], total: 0 } };
    signInWith();
    renderDashboard();

    expect(await screen.findByText("You are all caught up")).toBeInTheDocument();
  });

  it("draws spend by supplier with a text alternative and leaves out suppliers with no spend", async () => {
    signInWith();
    renderDashboard();

    const donut = await screen.findByRole("table", { name: "Spend by supplier" });
    expect(donut).toHaveTextContent("Atlas Industrial");
    expect(donut).not.toHaveTextContent("Quiet Supplier");
    expect(await screen.findByRole("table", { name: "Monthly spend" })).toBeInTheDocument();
  });

  it("changes the period of the monthly figures", async () => {
    signInWith();
    renderDashboard();
    await screen.findByRole("table", { name: "Monthly spend" });

    fireEvent.change(screen.getByLabelText("Period for spend figures"), { target: { value: "12" } });

    await waitFor(() => expect(getSpy).toHaveBeenCalledWith("/dashboard/monthly-trends", { params: { months: 12 } }));
  });

  it("shows empty states for charts when no order is committed", async () => {
    responses = { ...baseResponses, "/dashboard/monthly-trends": [], "/reports/supplier-performance": [] };
    signInWith();
    renderDashboard();

    await waitFor(() => expect(screen.getAllByText("No committed orders yet")).toHaveLength(2));
  });

  it("shows an error with a retry when the summary cannot be loaded", async () => {
    responses = { ...baseResponses, "/dashboard/summary": new Error("down") };
    signInWith();
    renderDashboard();

    expect(await screen.findByText("The dashboard could not be loaded")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("shows an error inside the attention card without hiding the rest", async () => {
    responses = { ...baseResponses, "/approvals/queue": new Error("down") };
    signInWith();
    renderDashboard();

    expect(await screen.findByText("Your list could not be loaded.")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Monthly spend" })).toBeInTheDocument();
  });

  it("shows budget health and expiring documents only to the roles that hold their permissions", async () => {
    responses = { ...baseResponses, "/budgets": [], "/supplier-documents/expiring": [] };
    signInWith();
    const { unmount } = renderDashboard();
    await screen.findByRole("table", { name: "Monthly spend" });
    expect(screen.queryByText("Budget health")).not.toBeInTheDocument();
    expect(screen.queryByText("Documents expiring soon")).not.toBeInTheDocument();
    unmount();

    signInWith("budget:read", "supplier:write");
    renderDashboard();
    expect(await screen.findByText("Budget health")).toBeInTheDocument();
    expect(screen.getByText("Documents expiring soon")).toBeInTheDocument();
  });
});
