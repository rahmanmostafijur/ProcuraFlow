import type { ReactNode } from "react";

import { useBudgetPositions } from "@/api/budgets";
import { useRecentActivity } from "@/api/dashboard";
import { useExpiringDocuments } from "@/api/supplierDocuments";
import { Card } from "@/components/ui/Card";
import { ErrorState } from "@/components/ui/ErrorState";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { describeAuditAction } from "@/lib/auditActions";
import { formatCompactMoney, formatDate, formatDateTime, formatPercent, formatRelative } from "@/lib/format";

import { CardHeader, CardNote, ListSkeleton, RetryButton } from "./DashboardParts";

const LIST_LIMIT = 5;

interface CardShellProps {
  title: string;
  to?: string;
  children: ReactNode;
}

function CardShell({ title, to, children }: CardShellProps) {
  return (
    <Card padding="md" className="flex flex-col">
      <CardHeader title={title} links={to ? [{ to, label: "View all" }] : []} />
      {children}
    </Card>
  );
}

interface QueryLike {
  isLoading: boolean;
  isError: boolean;
  refetch: () => unknown;
}

/** Skeleton while loading, a message with a retry on failure, otherwise the content. */
function Async({ query, what, children }: { query: QueryLike; what: string; children: ReactNode }) {
  if (query.isLoading) return <ListSkeleton label={what} />;
  if (query.isError) {
    return <ErrorState message={`${what} could not be loaded.`} action={<RetryButton onRetry={query.refetch} />} />;
  }
  return <>{children}</>;
}

export function BudgetHealthCard() {
  const query = useBudgetPositions();
  const positions = query.data ?? [];
  return (
    <CardShell title="Budget health" to="/budgets">
      <Async query={query} what="Budget health">
        {positions.length === 0 ? (
          <CardNote>No budgets are set for this year.</CardNote>
        ) : (
          <ul className="space-y-3">
            {positions.slice(0, LIST_LIMIT).map((position) => (
              <li key={position.budget_id} className="space-y-1 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-medium text-text-primary">{position.cost_centre_name}</span>
                  <span className="flex items-center gap-2">
                    <span className="tabular-nums text-text-secondary">
                      {position.utilisation_percent === null ? "–" : formatPercent(position.utilisation_percent)}
                    </span>
                    <StatusBadge status={position.health} />
                  </span>
                </div>
                <p className="tabular-nums text-text-secondary">
                  {formatCompactMoney(position.remaining)} left of {formatCompactMoney(position.budget)}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </CardShell>
  );
}

export function ExpiringDocumentsCard() {
  const query = useExpiringDocuments();
  const documents = query.data ?? [];
  return (
    <CardShell title="Documents expiring soon" to="/suppliers/expiring-documents">
      <Async query={query} what="Expiring documents">
        {documents.length === 0 ? (
          <CardNote>No supplier documents are expiring.</CardNote>
        ) : (
          <ul className="divide-y divide-border">
            {documents.slice(0, LIST_LIMIT).map((doc) => (
              <li key={doc.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                <div className="min-w-0">
                  <p className="truncate font-medium text-text-primary">{doc.supplier_name}</p>
                  <p className="truncate capitalize text-text-secondary">{doc.document_type.replace(/_/g, " ")}</p>
                </div>
                <span className="tabular-nums text-text-secondary">{formatDate(doc.expiry_date)}</span>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </CardShell>
  );
}

// Mounted only for audit:read holders, so other roles never request a feed the API would refuse.
export function RecentActivityCard() {
  const query = useRecentActivity();
  const activity = query.data ?? [];
  return (
    <CardShell title="Recent activity" to="/audit-log">
      <Async query={query} what="Recent activity">
        {activity.length === 0 ? (
          <CardNote>No recent activity.</CardNote>
        ) : (
          <ul className="space-y-3">
            {activity.map((item) => (
              <li key={item.id} className="flex items-baseline justify-between gap-3 text-sm">
                <p className="min-w-0 text-text-primary">
                  <span className="font-medium">{item.user_name ?? "System"}</span> {describeAuditAction(item.action)}
                </p>
                <time
                  dateTime={item.created_at}
                  title={formatDateTime(item.created_at)}
                  className="shrink-0 text-xs text-text-secondary"
                >
                  {formatRelative(item.created_at)}
                </time>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </CardShell>
  );
}
