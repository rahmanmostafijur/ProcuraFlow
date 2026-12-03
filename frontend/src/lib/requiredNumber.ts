import { z } from "zod";

// z.coerce.number() reads "" as 0, so a blank field passes wherever 0 is a legal value. Blank becomes undefined
// first, which fails the number check (give that check an `error` message to say what to enter). Fields that are
// meant to default when left empty do not use this.
//
// The result is typed as the wrapped schema on purpose: z.preprocess would widen the form's input type to
// `unknown`, which the react-hook-form resolver typings reject (schemas here use z.coerce.number<number>()).
export function requiredNumber<T extends z.ZodType>(schema: T): T {
  return z.preprocess(
    (value) => (typeof value === "string" && value.trim() === "" ? undefined : value),
    schema,
  ) as unknown as T;
}
