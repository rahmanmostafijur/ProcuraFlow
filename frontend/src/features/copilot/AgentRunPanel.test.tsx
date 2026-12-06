import { fireEvent, screen, waitFor } from "@testing-library/react";
import axios, { type AxiosResponse } from "axios";
import { Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "@/api/client";
import type { AgentRun, CopilotStatus } from "@/api/copilot";
import { person } from "@/test/fixtures";
import { mockGet, renderWithProviders } from "@/test/render";

import { AgentRunPanel } from "./AgentRunPanel";

const STATUS_ON: CopilotStatus = {
  enabled: true,
  can_ask: true,
  can_manage_documents: false,
  can_run_agent: true,
  can_approve_agent: true,
};

function run(overrides: Partial<AgentRun> = {}): AgentRun {
  return {
    id: 7,
    purchase_request_id: 5,
    request_number: "REQ-0005",
    request_title: "Widgets",
    status: "awaiting_approval",
    recommendation: {
      request_number: "REQ-0005",
      currency_code: "USD",
      orders: [
        {
          supplier_id: 2,
          supplier_name: "Cheap Parts",
          total: "110.00",
          lines: [
            {
              line_id: 1,
              product_id: 1,
              description: "Widget",
              quantity: 10,
              unit_price: "9.0000",
              line_total: "90.00",
              price_source: "catalog",
              catalog_item_id: 3,
              lead_time_days: 9,
              reason: "Lowest current catalog price",
            },
          ],
        },
      ],
      total: "110.00",
      estimated_total: "145.00",
      saving: "35.00",
      budget: {
        status: "over",
        base_currency_code: "USD",
        fiscal_year: 2026,
        cost_centre_name: "Operations",
        remaining: "50.00",
        proposed_total: "110.00",
        note: null,
      },
      issues: [],
    },
    explanation: {
      text: "Cheap Parts is cheapest.",
      source: "template",
      citations: [
        {
          document_id: 4,
          title: "Cheap Parts contract",
          filename: "c.pdf",
          page: 2,
          snippet: "Net 30 days",
          score: 0.8,
        },
      ],
    },
    created_by: person(2, "Olive Officer"),
    decided_by: null,
    decided_at: null,
    decision_comment: null,
    purchase_order_ids: [],
    error_message: null,
    created_at: "2026-12-01T10:00:00Z",
    can_approve: true,
    already_open: false,
    ...overrides,
  };
}

function show(
  options: { status?: CopilotStatus; runs?: AgentRun[]; requestStatus?: string; permissions?: string[] } = {},
) {
  const get = mockGet({
    "/copilot/status": options.status ?? STATUS_ON,
    "/copilot/agent/runs": options.runs ?? [],
  });
  renderWithProviders(
    <Routes>
      <Route
        path="/requests/:id"
        element={<AgentRunPanel requestId={5} requestStatus={options.requestStatus ?? "approved"} />}
      />
      <Route path="/purchase-orders/:id" element={<p>Order page</p>} />
    </Routes>,
    { route: "/requests/5", permissions: options.permissions ?? ["po:create"] },
  );
  return get;
}

describe("AgentRunPanel", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows nothing while the Copilot is off or the person may not run it", async () => {
    const get = show({ status: { ...STATUS_ON, enabled: false, can_run_agent: false } });

    await waitFor(() => expect(get).toHaveBeenCalledWith("/copilot/status"));
    expect(screen.queryByRole("heading", { name: "Purchasing recommendation" })).not.toBeInTheDocument();
    expect(get).not.toHaveBeenCalledWith("/copilot/agent/runs", expect.anything());
  });

  it("does not ask for runs while the request is not yet approved", async () => {
    const get = show({ requestStatus: "submitted" });

    await waitFor(() => expect(get).toHaveBeenCalledWith("/copilot/status"));
    expect(screen.queryByRole("heading", { name: "Purchasing recommendation" })).not.toBeInTheDocument();
    expect(get).not.toHaveBeenCalledWith("/copilot/agent/runs", expect.anything());
  });

  it("offers a recommendation on an approved request and starts a run for that request", async () => {
    show();
    const post = vi.spyOn(apiClient, "post").mockResolvedValue({ data: run() });

    fireEvent.click(await screen.findByRole("button", { name: "Get a recommendation" }));

    await waitFor(() => expect(post).toHaveBeenCalledWith("/copilot/agent/runs", { purchase_request_id: 5 }));
  });

  it("shows the orders, the figures from the server, the budget verdict and the cited source", async () => {
    show({ runs: [run()] });

    expect(await screen.findByRole("region", { name: "Order for Cheap Parts" })).toBeInTheDocument();
    expect(screen.getByText("Lowest current catalog price")).toBeInTheDocument();
    expect(screen.getByText("Saving against the estimate").nextSibling).toHaveTextContent("$35.00");
    expect(screen.getByText("Over budget")).toBeInTheDocument();
    expect(screen.getByText(/page 2/)).toBeInTheDocument();
    expect(screen.getByText("Net 30 days")).toBeInTheDocument();
    expect(screen.getByText(/fixed template/)).toBeInTheDocument();
  });

  it("approves only after a confirmation, then sends the comment", async () => {
    show({ runs: [run()] });
    const post = vi.spyOn(apiClient, "post").mockResolvedValue({ data: run({ status: "approved" }) });

    fireEvent.change(await screen.findByLabelText("Comment (optional)"), { target: { value: " go ahead " } });
    fireEvent.click(screen.getByRole("button", { name: "Approve and create draft orders" }));
    expect(post).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "Create draft orders" }));

    await waitFor(() => expect(post).toHaveBeenCalledWith("/copilot/agent/runs/7/approve", { comment: "go ahead" }));
  });

  it("hides Approve from the person who started the run and explains why", async () => {
    show({ runs: [run({ can_approve: false, created_by: person(1, "Me Myself") })] });

    expect(await screen.findByText(/you cannot approve a recommendation you started/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve and create draft orders" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
  });

  it("names the missing permission, not the starter, when the person cannot create purchase orders", async () => {
    show({ runs: [run({ can_approve: false })], permissions: [] });

    expect(await screen.findByText(/needs the permission to create purchase orders/)).toBeInTheDocument();
    expect(screen.queryByText(/you cannot approve a recommendation you started/)).not.toBeInTheDocument();
  });

  it("offers Reject only to the person who started the run or someone who can create purchase orders", async () => {
    show({ runs: [run({ can_approve: false })], permissions: [] });
    expect(await screen.findByText(/needs the permission to create purchase orders/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reject" })).not.toBeInTheDocument();
  });

  it("still lets the person who started the run reject it without the permission to create orders", async () => {
    show({ runs: [run({ can_approve: false, created_by: person(1, "Me Myself") })], permissions: [] });

    expect(await screen.findByRole("button", { name: "Reject" })).toBeInTheDocument();
  });

  it("refreshes the request and the order lists after an approval so the page stops offering a new run", async () => {
    const get = show({ runs: [run()] });
    vi.spyOn(apiClient, "post").mockResolvedValue({ data: run({ status: "approved" }) });

    fireEvent.click(await screen.findByRole("button", { name: "Approve and create draft orders" }));
    fireEvent.click(await screen.findByRole("button", { name: "Create draft orders" }));

    await waitFor(() => expect(get.mock.calls.filter(([url]) => url === "/copilot/agent/runs").length).toBe(2));
  });

  it("offers no second run while one is still being prepared", async () => {
    show({ runs: [run({ status: "running", recommendation: null, explanation: null, can_approve: false })] });

    expect(await screen.findByText("Preparing")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /recommendation/ })).not.toBeInTheDocument();
  });

  it("lists what blocks an order and leaves only Reject", async () => {
    const blocked = run({ can_approve: false });
    if (blocked.recommendation) blocked.recommendation.issues = ["Line 2 has no supplier"];
    show({ runs: [blocked] });

    expect(await screen.findByRole("alert")).toHaveTextContent("Line 2 has no supplier");
    expect(screen.getByText(/This recommendation cannot be ordered/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve and create draft orders" })).not.toBeInTheDocument();
  });

  it("rejects with the comment", async () => {
    show({ runs: [run()] });
    const post = vi.spyOn(apiClient, "post").mockResolvedValue({ data: run({ status: "rejected" }) });

    fireEvent.change(await screen.findByLabelText("Comment (optional)"), { target: { value: "wrong supplier" } });
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));

    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/copilot/agent/runs/7/reject", { comment: "wrong supplier" }),
    );
  });

  it("tells the person when approval fails and leaves the run open", async () => {
    show({ runs: [run()] });
    vi.spyOn(apiClient, "post").mockRejectedValue(
      new axios.AxiosError("conflict", "409", undefined, undefined, {
        status: 409,
        data: { detail: "The prices changed since this recommendation was made" },
      } as AxiosResponse),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Approve and create draft orders" }));
    fireEvent.click(await screen.findByRole("button", { name: "Create draft orders" }));

    expect(await screen.findByText(/The prices changed since/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve and create draft orders" })).toBeInTheDocument();
  });

  it("links to the draft orders once approved and offers no second run on a converted request", async () => {
    show({
      runs: [run({ status: "approved", purchase_order_ids: [11, 12], decided_by: person(3, "Mona Manager") })],
      requestStatus: "converted",
    });

    expect(await screen.findByRole("link", { name: "Order 11" })).toHaveAttribute("href", "/purchase-orders/11");
    expect(screen.getByRole("link", { name: "Order 11" })).toHaveClass("underline"); // not told apart by colour alone
    expect(screen.getByRole("link", { name: "Order 12" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /recommendation/ })).not.toBeInTheDocument();
  });

  it("shows a failed run's reason and lets the person ask again", async () => {
    show({
      runs: [run({ status: "failed", recommendation: null, explanation: null, error_message: "Prices changed" })],
    });

    expect(await screen.findByRole("alert")).toHaveTextContent("Prices changed");
    expect(screen.getByRole("button", { name: "Get a new recommendation" })).toBeInTheDocument();
  });
});
