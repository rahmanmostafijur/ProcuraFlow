import type { DashboardSummary } from "@/api/types";
import { KpiCard } from "@/components/ui/KpiCard";
import { formatCompactMoney, formatMoney, formatNumber } from "@/lib/format";

function attentionHint(count: number): string {
  if (count === 0) return "No invoices need attention";
  return count === 1 ? "1 invoice needs attention" : `${formatNumber(count)} invoices need attention`;
}

interface StatTilesProps {
  /** Undefined while the summary loads. */
  summary: DashboardSummary | undefined;
  /** Committed spend per month for the chosen period, oldest first. */
  monthlySpend: number[] | undefined;
  months: number;
  /** Approvals waiting for the signed-in person; undefined while loading. */
  waitingForYou: number | undefined;
  /** Payables figures come with the summary but belong to people who may read invoices. */
  canSeePayables: boolean;
}

/**
 * The figure tiles. Every number is read from the dashboard summary, the monthly trend or the approval queue; a
 * trend line is drawn only where the API returns a series, and no change-versus-before figure is shown because none
 * is returned.
 */
export function StatTiles({ summary, monthlySpend, months, waitingForYou, canSeePayables }: StatTilesProps) {
  const committed = monthlySpend?.reduce((sum, value) => sum + value, 0);
  return (
    <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
      <KpiCard
        label={`Committed spend, last ${months} months`}
        value={committed === undefined ? "" : formatCompactMoney(committed)}
        exactValue={committed === undefined ? undefined : formatMoney(committed)}
        trend={monthlySpend}
        isLoading={committed === undefined}
        to="/purchase-orders"
      />
      <KpiCard
        label="Waiting for your approval"
        value={waitingForYou === undefined ? "" : formatNumber(waitingForYou)}
        hint={waitingForYou === 0 ? "Nothing to decide" : "Open approvals"}
        isLoading={waitingForYou === undefined}
        to="/approvals"
      />
      {canSeePayables && (
        <KpiCard
          label="Overdue payables"
          value={summary ? formatCompactMoney(summary.payables_overdue) : ""}
          exactValue={summary ? formatMoney(summary.payables_overdue) : undefined}
          hint={summary ? attentionHint(summary.invoices_needing_attention) : undefined}
          isLoading={!summary}
          to="/invoices"
        />
      )}
      <KpiCard
        label="Pending orders"
        value={summary ? formatNumber(summary.pending_orders) : ""}
        hint={
          summary
            ? `${formatNumber(summary.total_purchase_orders)} raised, ${formatNumber(summary.completed_orders)} completed`
            : undefined
        }
        isLoading={!summary}
        to="/purchase-orders"
      />
      <KpiCard
        label="Upcoming deliveries"
        value={summary ? formatNumber(summary.upcoming_deliveries) : ""}
        hint="Expected today or later"
        isLoading={!summary}
        to="/deliveries"
      />
      <KpiCard
        label="Inventory value"
        value={summary ? formatCompactMoney(summary.inventory_value) : ""}
        exactValue={summary ? formatMoney(summary.inventory_value) : undefined}
        isLoading={!summary}
        to="/inventory"
      />
      <KpiCard
        label="Active suppliers"
        value={summary ? formatNumber(summary.supplier_count) : ""}
        isLoading={!summary}
        to="/suppliers"
      />
      <KpiCard
        label="Low stock products"
        value={summary ? formatNumber(summary.low_stock_products) : ""}
        isLoading={!summary}
        to="/inventory"
      />
    </div>
  );
}
