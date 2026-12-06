import { useState } from "react";

import { useApprovalQueue } from "@/api/approvals";
import { useDashboardSummary, useMonthlyTrends } from "@/api/dashboard";
import { ErrorState } from "@/components/ui/ErrorState";
import { Label } from "@/components/ui/Label";
import { PageHeader } from "@/components/ui/PageHeader";
import { Select } from "@/components/ui/Select";
import { useAuth } from "@/lib/auth-context";

import { BudgetHealthCard, ExpiringDocumentsCard, RecentActivityCard } from "./DashboardCards";
import { RetryButton } from "./DashboardParts";
import { greetingFor } from "./greeting";
import { NeedsAttentionCard } from "./NeedsAttentionCard";
import { MonthlySpendCard, SpendBySupplierCard } from "./SpendCharts";
import { StatTiles } from "./StatTiles";

const PERIOD_MONTHS = [3, 6, 12] as const;
const DEFAULT_MONTHS = 6;

export function DashboardPage() {
  const { user, hasPermission } = useAuth();
  const [months, setMonths] = useState<number>(DEFAULT_MONTHS);
  const summary = useDashboardSummary();
  const trends = useMonthlyTrends(months);
  const queue = useApprovalQueue(1, 5);

  const canSeePayables = hasPermission("invoice:read");

  return (
    <div className="space-y-6">
      <PageHeader
        title={greetingFor(new Date(), user?.full_name)}
        description="Here is what needs your attention."
        secondaryActions={
          <div className="w-44">
            <div className="sr-only">
              <Label htmlFor="dashboard_period">Period for spend figures</Label>
            </div>
            <Select id="dashboard_period" value={months} onChange={(event) => setMonths(Number(event.target.value))}>
              {PERIOD_MONTHS.map((value) => (
                <option key={value} value={value}>
                  Last {value} months
                </option>
              ))}
            </Select>
          </div>
        }
      />

      {summary.isError ? (
        <ErrorState
          title="The dashboard could not be loaded"
          message="Check your connection and try again."
          action={<RetryButton onRetry={summary.refetch} />}
        />
      ) : (
        <StatTiles
          summary={summary.data}
          monthlySpend={trends.data?.map((point) => Number(point.total_spend))}
          months={months}
          waitingForYou={queue.data?.total}
          canSeePayables={canSeePayables}
        />
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <SpendBySupplierCard />
        <MonthlySpendCard months={months} />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <NeedsAttentionCard includeInvoices={canSeePayables} />
        {hasPermission("audit:read") && <RecentActivityCard />}
      </div>

      {(hasPermission("budget:read") || hasPermission("supplier:write")) && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          {hasPermission("budget:read") && <BudgetHealthCard />}
          {hasPermission("supplier:write") && <ExpiringDocumentsCard />}
        </div>
      )}
    </div>
  );
}
