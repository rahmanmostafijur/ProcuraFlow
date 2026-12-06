import { describe, expect, it } from "vitest";

import type { InvoiceSummary } from "@/api/supplierInvoices";
import type { QueueItem } from "@/api/types";

import { buildAttentionRows } from "./attentionRows";

const person = { id: 1, full_name: "Tom Becker", email: "tom@example.com" };

const queueItem = (overrides: Partial<QueueItem>): QueueItem => ({
  document_type: "purchase_request",
  document_id: 9,
  po_id: null,
  label: "PR-9",
  title: "Chairs",
  amount_base: "10.00",
  requester: person,
  submitted_at: null,
  step_order: 1,
  steps_total: 1,
  rule_name: null,
  on_behalf_of: null,
  ...overrides,
});

const invoice = (id: number): InvoiceSummary =>
  ({
    id,
    supplier: { id: 4, name: "Atlas" },
    purchase_order: { id: 12, po_number: "PO-12" },
    invoice_number: `INV-${id}`,
    currency_code: "EUR",
    grand_total: "20.00",
    status: "exception",
  }) as InvoiceSummary;

describe("buildAttentionRows", () => {
  it("lists approvals first and links each to its document", () => {
    const rows = buildAttentionRows(
      [
        queueItem({}),
        queueItem({ document_type: "purchase_order", document_id: 5, label: "PO-5" }),
        queueItem({ document_type: "purchase_order_amendment", document_id: 6, po_id: 5, label: "PO-5 v2" }),
      ],
      [invoice(31)],
    );

    expect(rows.map((row) => row.to)).toEqual([
      "/requests/9",
      "/purchase-orders/5",
      "/purchase-orders/5",
      "/invoices/31",
    ]);
    expect(rows[0]).toMatchObject({ status: "pending_approval", statusLabel: "Your approval", action: "Review" });
    expect(rows[3]).toMatchObject({ status: "exception", from: "Atlas", action: "Open" });
  });

  it("opens an invoice exception approval on the invoice and lists that invoice once", () => {
    const rows = buildAttentionRows(
      [queueItem({ document_type: "invoice_exception", document_id: 31, label: "Atlas INV-31" })],
      [invoice(31), invoice(32)],
    );

    expect(rows.map((row) => row.to)).toEqual(["/invoices/31", "/invoices/32"]);
  });

  it("formats amounts in their own currency for invoices and in base currency for approvals", () => {
    const rows = buildAttentionRows([queueItem({})], [invoice(2)]);

    expect(rows[0].amount).toMatch(/10\.00/);
    expect(rows[1].amount).toMatch(/20\.00/);
    expect(rows[1].amount).toMatch(/€|EUR/);
  });
});
