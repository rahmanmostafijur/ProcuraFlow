import type { SupplierPerformance } from "@/api/types";

export const OTHER_SUPPLIERS_LABEL = "Other suppliers";
const MAX_NAMED_SUPPLIERS = 5;

export interface SpendSlice {
  name: string;
  value: number;
}

/**
 * Committed spend per supplier as donut slices: the largest few by name, everything smaller grouped as one "Other
 * suppliers" slice, and suppliers with no committed spend left out. Amounts are for the chart only.
 */
export function spendBySupplierSlices(rows: readonly SupplierPerformance[]): SpendSlice[] {
  const spending = rows
    .map((row) => ({ name: row.supplier_name, value: Number(row.total_spend) }))
    .filter((slice) => Number.isFinite(slice.value) && slice.value > 0)
    .sort((a, b) => b.value - a.value);
  const named = spending.slice(0, MAX_NAMED_SUPPLIERS);
  const rest = spending.slice(MAX_NAMED_SUPPLIERS);
  if (rest.length === 0) return named;
  return [...named, { name: OTHER_SUPPLIERS_LABEL, value: rest.reduce((sum, slice) => sum + slice.value, 0) }];
}
