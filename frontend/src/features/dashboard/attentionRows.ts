import type { InvoiceSummary } from "@/api/supplierInvoices";
import type { QueueItem } from "@/api/types";
import { DOCUMENT_TYPE_LABELS, documentLink } from "@/components/approvals/documentLinks";
import { formatMoney } from "@/lib/format";

export interface AttentionRow {
  key: string;
  /** The document number, shown as the link text. */
  document: string;
  /** What kind of document it is, or its title. */
  detail: string;
  /** Where the row opens; null when the document has no page of its own. */
  to: string | null;
  from: string;
  amount: string;
  status: string;
  /** Overrides the default word for the status. */
  statusLabel?: string;
  action: string;
}

// An invoice exception has no link in the approvals page's helper, but its document id is the invoice's.
const approvalTarget = (item: QueueItem): string | null =>
  item.document_type === "invoice_exception"
    ? `/invoices/${item.document_id}`
    : documentLink(item.document_type, item.document_id, item.po_id);

const approvalRow = (item: QueueItem): AttentionRow => ({
  key: `approval-${item.document_type}-${item.document_id}`,
  document: item.label,
  detail: item.title || DOCUMENT_TYPE_LABELS[item.document_type],
  to: approvalTarget(item),
  from: item.requester.full_name,
  amount: formatMoney(item.amount_base),
  status: "pending_approval",
  statusLabel: "Your approval",
  action: "Review",
});

const invoiceRow = (invoice: InvoiceSummary): AttentionRow => ({
  key: `invoice-${invoice.id}`,
  document: invoice.invoice_number,
  detail: `Invoice for ${invoice.purchase_order.po_number}`,
  to: `/invoices/${invoice.id}`,
  from: invoice.supplier.name,
  amount: formatMoney(invoice.grand_total, invoice.currency_code),
  status: invoice.status,
  action: "Open",
});

/**
 * What needs the signed-in person: their approvals first, then invoices whose match failed. An invoice that is
 * already in the person's approvals appears once, as the approval.
 */
export function buildAttentionRows(
  approvals: readonly QueueItem[],
  exceptions: readonly InvoiceSummary[],
): AttentionRow[] {
  const approvalInvoiceIds = new Set(
    approvals.filter((item) => item.document_type === "invoice_exception").map((item) => item.document_id),
  );
  const otherExceptions = exceptions.filter((invoice) => !approvalInvoiceIds.has(invoice.id));
  return [...approvals.map(approvalRow), ...otherExceptions.map(invoiceRow)];
}
