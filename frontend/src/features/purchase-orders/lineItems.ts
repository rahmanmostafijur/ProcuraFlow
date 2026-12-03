import { z } from "zod";

import { requiredNumber } from "@/lib/requiredNumber";

type LineProduct = { product_id: string };

export function duplicateProductMessage(productId: string): string {
  return `Each product can appear only once per purchase order (product ${productId} is repeated). Combine the quantities into one line.`;
}

// Products picked on the other lines, so each line's picker can rule them out.
export function productIdsChosenOnOtherLines(items: readonly LineProduct[], index: number): Set<string> {
  return new Set(items.filter((item, i) => i !== index && item.product_id !== "").map((item) => item.product_id));
}

const itemSchema = z.object({
  product_id: z.string().min(1, "Select a product"),
  quantity: z.coerce.number<number>().int().positive("Must be greater than 0"),
  unit_price: requiredNumber(
    z.coerce
      .number<number>({ error: "Enter a unit price" })
      .min(0, "Must be zero or more")
      .refine((value) => Math.abs(value * 10_000 - Math.round(value * 10_000)) < 1e-6, "At most 4 decimals"),
  ),
  // Empty means no tax on this line; otherwise the id of a tax rate.
  tax_rate_id: z.string().optional(),
});

// Mirrors the API, which rejects a purchase order that lists a product on more than one line.
export const purchaseOrderItemsSchema = z
  .array(itemSchema)
  .min(1, "Add at least one line item")
  .superRefine((items, ctx) => {
    const seen = new Set<string>();
    items.forEach((item, index) => {
      if (item.product_id !== "" && seen.has(item.product_id)) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: [index, "product_id"],
          message: duplicateProductMessage(item.product_id),
        });
      }
      seen.add(item.product_id);
    });
  });

export const purchaseOrderFormSchema = z.object({
  supplier_id: z.string().min(1, "Select a supplier"),
  // Empty means the supplier's default currency, else the company's base currency.
  currency_code: z.string().optional(),
  // Empty means no cost centre.
  cost_centre_id: z.string().optional(),
  expected_delivery_date: z.string().optional(),
  notes: z.string().optional(),
  items: purchaseOrderItemsSchema,
});

export type PurchaseOrderFormValues = z.infer<typeof purchaseOrderFormSchema>;
