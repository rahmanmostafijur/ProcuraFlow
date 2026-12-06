/**
 * Every status the app shows, grouped by the record it belongs to. Mirrors backend/app/models and src/api; the
 * status-tones test checks it against STATUS_TONES and the backend enums, and the design-system page renders it.
 */
export const STATUSES_BY_RECORD: Record<string, string[]> = {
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
