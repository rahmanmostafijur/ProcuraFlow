import { describe, expect, it } from "vitest";
import { z } from "zod";

import { catalogFormSchema } from "@/features/catalog/catalogForm";
import { productFormSchema } from "@/features/products/productPayload";
import { purchaseOrderItemsSchema } from "@/features/purchase-orders/lineItems";
import { settingsSchema } from "@/features/settings/settingsSchema";

import { requiredNumber } from "./requiredNumber";

function messageFor(schema: z.ZodType, input: unknown): string | null {
  const result = schema.safeParse(input);
  return result.success ? null : (result.error.issues[0]?.message ?? "invalid");
}

describe("requiredNumber", () => {
  const schema = requiredNumber(z.coerce.number<number>({ error: "Enter a number" }).min(0, "Zero or more"));

  it.each(["", "   "])("rejects a blank field (%j) instead of reading it as 0", (blank) => {
    expect(messageFor(schema, blank)).toBe("Enter a number");
  });

  it("still accepts a real zero, typed or numeric", () => {
    expect(schema.parse("0")).toBe(0);
    expect(schema.parse(0)).toBe(0);
  });

  it("keeps the wrapped rules", () => {
    expect(messageFor(schema, "-1")).toBe("Zero or more");
    expect(schema.parse(" 12 ")).toBe(12);
  });
});

describe("number fields where zero is allowed", () => {
  const cases: [string, z.ZodType, string][] = [
    ["product cost", productFormSchema.shape.cost, "Enter the cost"],
    ["product minimum stock", productFormSchema.shape.minimum_stock, "Enter the minimum stock"],
    ["catalog lead time", catalogFormSchema.shape.lead_time_days, "Enter a number of days"],
    ["invoice tolerance", settingsSchema.shape.invoice_tolerance_percent, "Enter a percentage"],
    ["default payment terms", settingsSchema.shape.default_payment_terms_days, "Enter a number of days"],
  ];

  it.each(cases)("%s: blank is invalid, 0 is valid", (_name, schema, message) => {
    expect(messageFor(schema, "")).toBe(message);
    expect(schema.safeParse("0").success).toBe(true);
  });

  it("purchase order line unit price: blank is invalid, 0 is valid", () => {
    const line = (unit_price: string) => [{ product_id: "1", quantity: "2", unit_price, tax_rate_id: "" }];

    const blank = purchaseOrderItemsSchema.safeParse(line(""));

    expect(blank.success).toBe(false);
    expect(blank.error?.issues[0]).toMatchObject({ path: [0, "unit_price"], message: "Enter a unit price" });
    expect(purchaseOrderItemsSchema.safeParse(line("0")).success).toBe(true);
  });
});
