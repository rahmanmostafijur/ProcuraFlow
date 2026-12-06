import { describe, expect, it } from "vitest";

import type { SupplierPerformance } from "@/api/types";

import { OTHER_SUPPLIERS_LABEL, spendBySupplierSlices } from "./spendShares";

const row = (id: number, spend: string): SupplierPerformance => ({
  supplier_id: id,
  supplier_name: `Supplier ${id}`,
  order_count: 1,
  total_spend: spend,
});

describe("spendBySupplierSlices", () => {
  it("orders by spend and leaves out suppliers with none", () => {
    const slices = spendBySupplierSlices([row(1, "10.00"), row(2, "0.00"), row(3, "30.00")]);
    expect(slices).toEqual([
      { name: "Supplier 3", value: 30 },
      { name: "Supplier 1", value: 10 },
    ]);
  });

  it("groups everything beyond the top five into one slice that keeps the total", () => {
    const rows = [100, 90, 80, 70, 60, 50, 40].map((spend, index) => row(index + 1, `${spend}.00`));
    const slices = spendBySupplierSlices(rows);
    expect(slices).toHaveLength(6);
    expect(slices[5]).toEqual({ name: OTHER_SUPPLIERS_LABEL, value: 90 });
    expect(slices.reduce((sum, slice) => sum + slice.value, 0)).toBe(490);
  });

  it("returns nothing when no supplier has committed spend", () => {
    expect(spendBySupplierSlices([row(1, "0.00")])).toEqual([]);
    expect(spendBySupplierSlices([])).toEqual([]);
  });
});
