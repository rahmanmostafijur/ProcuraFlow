import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "@/api/client";
import type { CopilotAnswer, CopilotDocument, CopilotStatus } from "@/api/copilot";
import { person } from "@/test/fixtures";
import { mockGet, renderWithProviders } from "@/test/render";

import { CopilotPage } from "./CopilotPage";

const STATUS: CopilotStatus = {
  enabled: true,
  can_ask: true,
  can_manage_documents: true,
  can_run_agent: true,
  can_approve_agent: true,
};

function document(overrides: Partial<CopilotDocument> = {}): CopilotDocument {
  return {
    id: 1,
    title: "Acme contract",
    filename: "acme.pdf",
    supplier_id: 2,
    supplier_name: "Acme Ltd",
    required_permission: null,
    status: "ready",
    error_message: null,
    size_bytes: 2048,
    page_count: 3,
    chunk_count: 9,
    uploaded_by: person(1, "Mona Manager"),
    created_at: "2026-12-01T10:00:00Z",
    indexed_at: "2026-12-01T10:01:00Z",
    can_retry: false,
    already_uploaded: false,
    ...overrides,
  };
}

function show(status: CopilotStatus, documents: CopilotDocument[] = []) {
  mockGet({
    "/copilot/status": status,
    "/copilot/documents": documents,
    "/suppliers": { items: [{ id: 2, name: "Acme Ltd" }], total: 1, page: 1, page_size: 100, total_pages: 1 },
  });
  renderWithProviders(<CopilotPage />);
}

describe("CopilotPage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("says the Copilot is not switched on instead of showing tabs", async () => {
    show({ ...STATUS, enabled: false, can_ask: false, can_manage_documents: false });

    expect(await screen.findByText("The Copilot is not switched on")).toBeInTheDocument();
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
  });

  it("says so when the person has no access to the Copilot", async () => {
    show({ ...STATUS, can_ask: false, can_manage_documents: false, can_run_agent: false });

    expect(await screen.findByText("You do not have access to the Copilot")).toBeInTheDocument();
  });

  it("shows an answer with the document and page it came from", async () => {
    show(STATUS);
    const answer: CopilotAnswer = {
      answer: "Payment is due net 30 days from the invoice date.",
      grounded: true,
      citations: [
        {
          document_id: 1,
          title: "Acme contract",
          filename: "acme.pdf",
          page: 2,
          snippet: "Invoices are payable net 30 days.",
          score: 0.9,
        },
      ],
    };
    const post = vi.spyOn(apiClient, "post").mockResolvedValue({ data: answer });

    fireEvent.change(await screen.findByLabelText("Your question"), { target: { value: "  What are the terms? " } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    expect(await screen.findByText(/net 30 days from the invoice date/)).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith("/copilot/ask", { question: "What are the terms?" });
    expect(screen.getByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(screen.getByText("Acme contract")).toBeInTheDocument();
    expect(screen.getByText(/page 2/)).toBeInTheDocument();
    expect(screen.getByText("Invoices are payable net 30 days.")).toBeInTheDocument();
  });

  it("shows 'not found' without sources when the Copilot does not know", async () => {
    show(STATUS);
    vi.spyOn(apiClient, "post").mockResolvedValue({
      data: { answer: "I could not find that in your documents.", grounded: false, citations: [] },
    });

    fireEvent.change(await screen.findByLabelText("Your question"), { target: { value: "Who won the cup?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    expect(await screen.findByRole("heading", { name: "Not found in your documents" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Sources" })).not.toBeInTheDocument();
  });

  it("does not send a question that is empty", async () => {
    show(STATUS);
    const post = vi.spyOn(apiClient, "post");

    fireEvent.click(await screen.findByRole("button", { name: "Ask" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Type a question first.");
    expect(post).not.toHaveBeenCalled();
  });

  it("lists documents with their state and offers a retry only for a failed one", async () => {
    show(STATUS, [
      document(),
      document({
        id: 2,
        title: "Scanned policy",
        status: "failed",
        error_message: "No text could be read from this PDF.",
        can_retry: true,
        chunk_count: 0,
      }),
    ]);

    fireEvent.click(await screen.findByRole("tab", { name: "Documents" }));

    expect(await screen.findByText("Acme contract")).toBeInTheDocument();
    expect(screen.getByText("Ready")).toBeInTheDocument();
    expect(screen.getByText("No text could be read from this PDF.")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Try again/ })).toHaveLength(1);
  });

  it("retries a failed document", async () => {
    show(STATUS, [document({ id: 2, status: "failed", can_retry: true, error_message: "x" })]);
    const post = vi.spyOn(apiClient, "post").mockResolvedValue({ data: document({ id: 2, status: "pending" }) });

    fireEvent.click(await screen.findByRole("tab", { name: "Documents" }));
    fireEvent.click(await screen.findByRole("button", { name: /^Try again/ }));

    await waitFor(() => expect(post).toHaveBeenCalledWith("/copilot/documents/2/retry"));
  });

  it("deletes a document only after confirmation", async () => {
    show(STATUS, [document()]);
    const remove = vi.spyOn(apiClient, "delete").mockResolvedValue({ data: null });

    fireEvent.click(await screen.findByRole("tab", { name: "Documents" }));
    fireEvent.click(await screen.findByRole("button", { name: "Delete Acme contract" }));
    expect(remove).not.toHaveBeenCalled();
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(remove).toHaveBeenCalledWith("/copilot/documents/1"));
  });

  it("hides upload, retry and delete from a person who may only ask", async () => {
    show({ ...STATUS, can_manage_documents: false }, [document({ status: "failed", can_retry: true })]);

    fireEvent.click(await screen.findByRole("tab", { name: "Documents" }));

    expect(await screen.findByText("Acme contract")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Upload document" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Try again/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Delete/ })).not.toBeInTheDocument();
  });

  it("asks for a file before uploading", async () => {
    show(STATUS);
    const post = vi.spyOn(apiClient, "post");

    fireEvent.click(await screen.findByRole("tab", { name: "Documents" }));
    fireEvent.click(await screen.findByRole("button", { name: "Upload document" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Choose a PDF or text file");
    expect(post).not.toHaveBeenCalled();
  });
});
