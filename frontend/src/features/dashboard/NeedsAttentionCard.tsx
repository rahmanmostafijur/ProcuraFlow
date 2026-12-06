import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";

import { useApprovalQueue } from "@/api/approvals";
import { useInvoices } from "@/api/supplierInvoices";
import { Card } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorState } from "@/components/ui/ErrorState";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { formatNumber } from "@/lib/format";

import { type AttentionRow, buildAttentionRows } from "./attentionRows";
import { CardHeader, ListSkeleton, RetryButton } from "./DashboardParts";

const LIST_LIMIT = 5;
const EXCEPTION_PARAMS = { page: 1, page_size: LIST_LIMIT, status: "exception" } as const;

interface NeedsAttentionCardProps {
  /** Invoice exceptions are listed only for people who may read invoices. */
  includeInvoices: boolean;
}

const LINK_CLASSES =
  "rounded-control font-medium text-brand underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus";

function AttentionTable({ rows }: { rows: AttentionRow[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-cell">
        <caption className="sr-only">Documents that need your action</caption>
        <thead>
          <tr className="border-b border-border text-left text-text-secondary">
            <th scope="col" className="py-2 pr-4 font-medium">
              Document
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              From
            </th>
            <th scope="col" className="py-2 pr-4 text-right font-medium">
              Amount
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              Status
            </th>
            <th scope="col" className="py-2 text-right font-medium">
              Action
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {rows.map((row) => (
            <tr key={row.key}>
              <th scope="row" className="py-2.5 pr-4 text-left font-normal">
                <span className="block font-medium text-text-primary">{row.document}</span>
                <span className="block max-w-[16rem] truncate text-text-secondary">{row.detail}</span>
              </th>
              <td className="py-2.5 pr-4 text-text-primary">{row.from}</td>
              <td className="amount py-2.5 pr-4 text-right text-text-primary">{row.amount}</td>
              <td className="py-2.5 pr-4">
                <StatusBadge status={row.status} label={row.statusLabel} />
              </td>
              <td className="py-2.5 text-right">
                {row.to ? (
                  <Link to={row.to} className={LINK_CLASSES} aria-label={`${row.action} ${row.document}`}>
                    {row.action}
                    <ArrowRight aria-hidden="true" className="ml-1 inline h-3.5 w-3.5" />
                  </Link>
                ) : (
                  <span className="text-text-secondary">In approvals</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Approvals waiting for the signed-in person and, for invoice readers, invoices whose match failed. */
export function NeedsAttentionCard({ includeInvoices }: NeedsAttentionCardProps) {
  const approvals = useApprovalQueue(1, LIST_LIMIT);
  const exceptions = useInvoices(EXCEPTION_PARAMS, includeInvoices);

  const isLoading = approvals.isLoading || (includeInvoices && exceptions.isLoading);
  const isError = approvals.isError || (includeInvoices && exceptions.isError);
  const rows = buildAttentionRows(approvals.data?.items ?? [], includeInvoices ? (exceptions.data?.items ?? []) : []);
  const links = [
    { to: "/approvals", label: "View approvals" },
    ...(includeInvoices ? [{ to: "/invoices", label: "View invoices" }] : []),
  ];

  return (
    <Card padding="md" className="lg:col-span-2">
      <CardHeader title="Needs your attention" links={links} />
      {isLoading ? (
        <ListSkeleton label="documents that need your attention" />
      ) : isError ? (
        <ErrorState
          message="Your list could not be loaded."
          action={
            <RetryButton
              onRetry={() => {
                void approvals.refetch();
                if (includeInvoices) void exceptions.refetch();
              }}
            />
          }
        />
      ) : rows.length === 0 ? (
        <EmptyState title="You are all caught up" description="Nothing is waiting for your decision." />
      ) : (
        <>
          <AttentionTable rows={rows} />
          {approvals.data && approvals.data.total > LIST_LIMIT && (
            <p className="mt-3 text-cell text-text-secondary">
              Showing {formatNumber(LIST_LIMIT)} of {formatNumber(approvals.data.total)} approvals.
            </p>
          )}
        </>
      )}
    </Card>
  );
}
