import { describe, expect, it } from "vitest";

import { AUDIT_ACTION_PHRASES, describeAuditAction } from "./auditActions";

describe("describeAuditAction", () => {
  it("turns known action codes into a phrase that reads after a person's name", () => {
    expect(describeAuditAction("login")).toBe("signed in");
    expect(describeAuditAction("po_approved")).toBe("approved a purchase order");
    expect(describeAuditAction("invoice_voided")).toBe("voided an invoice");
    expect(describeAuditAction("supplier_created")).toBe("added a supplier");
  });

  it("falls back to the code in plain words for an action it does not know", () => {
    expect(describeAuditAction("widget_recalibrated")).toBe("widget recalibrated");
  });

  it("never leaves an underscore or the bare code in a known phrase", () => {
    for (const [code, phrase] of Object.entries(AUDIT_ACTION_PHRASES)) {
      expect(phrase, code).not.toContain("_");
      expect(phrase, code).not.toBe(code.replace(/_/g, " "));
      expect(phrase.trim(), code).toBe(phrase);
      expect(phrase.length, code).toBeGreaterThan(3);
    }
  });
});
