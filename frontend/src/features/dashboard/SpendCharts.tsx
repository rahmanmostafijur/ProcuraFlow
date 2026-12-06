import { useMonthlyTrends } from "@/api/dashboard";
import { useSupplierPerformance } from "@/api/reports";
import { Card } from "@/components/ui/Card";
import { ThemedDonutChart } from "@/components/ui/charts/ThemedDonutChart";
import { ThemedLineChart } from "@/components/ui/charts/ThemedLineChart";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatCompactMoney, formatMoney, formatMonth } from "@/lib/format";

import { CardTitle, ChartSkeleton, RetryButton } from "./DashboardParts";
import { spendBySupplierSlices } from "./spendShares";

export function SpendBySupplierCard() {
  const { data, isLoading, isError, refetch } = useSupplierPerformance();
  const slices = spendBySupplierSlices(data ?? []);
  const total = slices.reduce((sum, slice) => sum + slice.value, 0);

  return (
    <Card padding="md">
      {isLoading ? (
        <ChartSkeleton label="spend by supplier" />
      ) : isError ? (
        <>
          <CardTitle>Spend by supplier</CardTitle>
          <ErrorState message="Spend by supplier could not be loaded." action={<RetryButton onRetry={refetch} />} />
        </>
      ) : slices.length === 0 ? (
        <>
          <CardTitle>Spend by supplier</CardTitle>
          <EmptyState title="No committed orders yet" description="Spend appears once an order is approved." />
        </>
      ) : (
        <ThemedDonutChart
          title="Spend by supplier"
          description="Committed purchase orders, all time"
          data={slices}
          formatValue={(value) => formatMoney(value)}
          centerValue={formatCompactMoney(total)}
          centerCaption="Total"
        />
      )}
    </Card>
  );
}

interface MonthlySpendCardProps {
  months: number;
}

export function MonthlySpendCard({ months }: MonthlySpendCardProps) {
  const { data: trends, isLoading, isError, refetch } = useMonthlyTrends(months);
  const points = (trends ?? []).map((point) => ({ month: point.month, total_spend: Number(point.total_spend) }));

  return (
    <Card padding="md" className="lg:col-span-2">
      {isLoading ? (
        <ChartSkeleton label="monthly spend" />
      ) : isError ? (
        <>
          <CardTitle>Monthly spend</CardTitle>
          <ErrorState message="Monthly spend could not be loaded." action={<RetryButton onRetry={refetch} />} />
        </>
      ) : points.length === 0 ? (
        <>
          <CardTitle>Monthly spend</CardTitle>
          <EmptyState title="No committed orders yet" description="Spend appears once an order is approved." />
        </>
      ) : (
        <ThemedLineChart
          title="Monthly spend"
          description={`Committed purchase orders, last ${months} months`}
          data={points}
          xKey="month"
          series={[{ key: "total_spend", label: "Committed spend" }]}
          formatValue={(value) => formatMoney(value)}
          formatX={(value) => formatMonth(String(value))}
          area
          height={300}
        />
      )}
    </Card>
  );
}
