import { render, screen } from "@testing-library/react";
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { StatusBadge } from "./StatusBadge";
import { STATUS_TONE_NAMES, STATUS_TONES, statusLabel } from "./status-tones";

/** Every status the app shows, grouped by the record it belongs to. Mirrors backend/app/models and src/api. */
const STATUSES_BY_RECORD: Record<string, string[]> = {
  "purchase request": ["draft", "submitted", "approved", "rejected", "converted", "cancelled"],
  "purchase order": ["draft", "submitted", "approved", "ordered", "partially_received", "received", "cancelled"],
  invoice: ["draft", "matched", "exception", "approved", "on_hold", "paid", "void"],
  "payment run": ["draft", "released", "cancelled"],
  delivery: ["pending", "on_time", "delayed", "partial"],
  "goods return": ["open", "sent", "resolved", "cancelled"],
  "receipt condition": ["good", "damaged", "wrong_item", "other"],
  "purchase order amendment": ["applied", "pending_approval", "rejected"],
  "approval step": ["pending", "approved", "rejected", "skipped"],
  "budget transfer": ["pending", "approved", "rejected"],
  "budget health": ["ok", "warning", "over"],
  "supplier document": ["valid", "expiring_soon", "expired"],
  "supplier bank details": ["pending", "current", "superseded", "rejected"],
  supplier: ["active", "inactive"],
  "email outbox": ["queued", "sent", "failed", "logged"],
  "copilot run": ["running", "awaiting_approval", "approved", "rejected", "failed"],
  "copilot document": ["pending", "indexing", "ready", "failed"],
};

const ALL_STATUSES = [...new Set(Object.values(STATUSES_BY_RECORD).flat())];

describe("status chips", () => {
  it.each(Object.entries(STATUSES_BY_RECORD))("every %s status has a tone and a label", (_record, statuses) => {
    for (const status of statuses) {
      expect(STATUS_TONES[status], `${status} has no tone`).toBeDefined();
      expect(STATUS_TONE_NAMES).toContain(STATUS_TONES[status]);
      expect(statusLabel(status).length).toBeGreaterThan(0);
      expect(statusLabel(status)).not.toContain("_");
    }
  });

  it("renders a word and a decorative icon for every known status", () => {
    for (const status of ALL_STATUSES) {
      const { container, unmount } = render(<StatusBadge status={status} />);
      expect(screen.getByText(statusLabel(status))).toBeInTheDocument();
      expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
      unmount();
    }
  });

  it("uses all six tones so the chip set is complete", () => {
    const used = new Set(ALL_STATUSES.map((status) => STATUS_TONES[status]));
    expect([...used].sort()).toEqual([...STATUS_TONE_NAMES].sort());
  });

  it("keeps green for done states and not for waiting or failed ones", () => {
    for (const status of ["approved", "paid", "received", "ready", "resolved"]) {
      expect(STATUS_TONES[status]).toBe("success");
    }
    for (const status of ["awaiting_approval", "submitted", "pending_approval"]) {
      expect(STATUS_TONES[status]).toBe("warning");
    }
    for (const status of ["failed", "rejected", "cancelled"]) {
      expect(STATUS_TONES[status]).toBe("danger");
    }
  });
});

const BACKEND_MODELS = resolve(__dirname, "../../../../backend/app/models");

describe.runIf(existsSync(resolve(BACKEND_MODELS, "enums.py")))("backend status enums", () => {
  const enums = readFileSync(resolve(BACKEND_MODELS, "enums.py"), "utf8");
  const copilot = readFileSync(resolve(BACKEND_MODELS, "copilot.py"), "utf8");

  const enumValues = (name: string): string[] => {
    const start = enums.indexOf(`class ${name}(`);
    expect(start, `enum ${name} not found`).toBeGreaterThanOrEqual(0);
    const next = enums.indexOf("\nclass ", start + 1);
    const body = enums.slice(start, next < 0 ? undefined : next);
    return [...body.matchAll(/=\s*"([^"]+)"/g)].map((match) => match[1]);
  };
  const tupleValues = (name: string): string[] => {
    const start = copilot.indexOf(`${name} = (`);
    expect(start, `tuple ${name} not found`).toBeGreaterThanOrEqual(0);
    const body = copilot.slice(start, copilot.indexOf(")", start));
    return [...body.matchAll(/"([^"]+)"/g)].map((match) => match[1]);
  };

  it.each([
    "POStatus",
    "PurchaseRequestStatus",
    "InvoiceStatus",
    "PaymentRunStatus",
    "DeliveryStatus",
    "ReturnStatus",
    "ReceiptCondition",
    "AmendmentStatus",
    "ApprovalStepStatus",
    "BudgetTransferStatus",
    "SupplierDocumentStatus",
    "BankDetailsStatus",
  ])("%s values all map to a tone", (name) => {
    const values = enumValues(name);
    expect(values.length).toBeGreaterThan(0);
    for (const value of values) expect(STATUS_TONES[value], `${name}.${value} has no tone`).toBeDefined();
  });

  it("Copilot run and document statuses all map to a tone", () => {
    for (const value of [...tupleValues("RUN_STATUSES"), ...tupleValues("DOCUMENT_STATUSES")]) {
      expect(STATUS_TONES[value], `copilot ${value} has no tone`).toBeDefined();
    }
  });
});
