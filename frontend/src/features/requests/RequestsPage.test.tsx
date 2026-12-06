import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { purchaseRequest } from "@/test/fixtures";
import { mockGet, renderWithProviders } from "@/test/render";

import { RequestsPage } from "./RequestsPage";

const page = (items: ReturnType<typeof purchaseRequest>[]) => ({
  items,
  total: items.length,
  page: 1,
  page_size: 20,
  total_pages: 1,
});

function serve(items = [purchaseRequest()]) {
  return mockGet({
    "/purchase-requests": page(items),
    "/cost-centres": [],
    "/currencies": [],
    "/catalog": [],
  });
}

describe("RequestsPage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("lists requests with a link, the human status word and the estimated total", async () => {
    serve([
      purchaseRequest({ status: "submitted" }),
      purchaseRequest({ id: 6, request_number: "REQ-0006", title: "Desks", status: "converted" }),
    ]);
    renderWithProviders(<RequestsPage />, { permissions: ["request:create"] });

    const row = (await screen.findByText("Laptops for new hires")).closest("tr") as HTMLElement;
    expect(within(row).getByRole("link", { name: "REQ-0005" })).toHaveAttribute("href", "/requests/5");
    expect(within(row).getByText("Submitted")).toBeInTheDocument();
    expect(within(row).getByText("$4,800.00")).toBeInTheDocument();
    const table = screen.getByRole("table");
    expect(within(table).getByText("Converted")).toBeInTheDocument();
    expect(within(table).queryByText("submitted")).not.toBeInTheDocument();
  });

  it("gives the table a sticky header, a name, and sortable columns", async () => {
    serve();
    renderWithProviders(<RequestsPage />);

    await screen.findByText("Laptops for new hires");
    expect(screen.getByRole("region", { name: "Purchase requests (scrollable)" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: /Estimated total/ })).toHaveAttribute("aria-sort");
    expect(screen.getByRole("button", { name: /Status/ })).toBeInTheDocument();
  });

  it("filters by status with readable options and asks the API for that status", async () => {
    const get = serve();
    renderWithProviders(<RequestsPage />);
    await screen.findByText("Laptops for new hires");

    const select = screen.getByLabelText("Status");
    expect(within(select).getByRole("option", { name: "Submitted" })).toBeInTheDocument();
    fireEvent.change(select, { target: { value: "submitted" } });

    await waitFor(() => {
      const statuses = get.mock.calls
        .filter(([url]) => url === "/purchase-requests")
        .map(([, config]) => (config?.params as { status?: string } | undefined)?.status);
      expect(statuses).toContain("submitted");
    });
  });

  it("offers New request only to people who may create one", async () => {
    serve();
    const { unmount } = renderWithProviders(<RequestsPage />);
    await screen.findByText("Laptops for new hires");
    expect(screen.queryByRole("button", { name: /New request/ })).not.toBeInTheDocument();
    unmount();

    serve();
    renderWithProviders(<RequestsPage />, { permissions: ["request:create"] });
    expect(await screen.findByRole("button", { name: /New request/ })).toBeInTheDocument();
  });

  it("shows the Mine filter only to people who see every request", async () => {
    serve();
    const { unmount } = renderWithProviders(<RequestsPage />);
    await screen.findByText("Laptops for new hires");
    expect(screen.queryByLabelText("Mine")).not.toBeInTheDocument();
    unmount();

    serve();
    renderWithProviders(<RequestsPage />, { permissions: ["request:read_all"] });
    expect(await screen.findByLabelText("Mine")).toBeInTheDocument();
  });

  it("explains an empty list and points to the primary action", async () => {
    serve([]);
    renderWithProviders(<RequestsPage />, { permissions: ["request:create"] });

    expect(await screen.findByText("No requests yet")).toBeInTheDocument();
    expect(screen.getByText("Raise a new request to get started.")).toBeInTheDocument();
  });

  it("explains an empty filtered list and lets the person clear the filter", async () => {
    serve([]);
    renderWithProviders(<RequestsPage />);
    await screen.findByText("No requests yet");

    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "rejected" } });

    expect(await screen.findByText("No requests match these filters")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(await screen.findByText("No requests yet")).toBeInTheDocument();
    expect(screen.getByLabelText("Status")).toHaveValue("");
  });

  it("shows an error with a retry when the list cannot be loaded", async () => {
    mockGet({ "/cost-centres": [], "/currencies": [], "/catalog": [] });
    renderWithProviders(<RequestsPage />);

    expect(await screen.findByText("Requests could not be loaded.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
