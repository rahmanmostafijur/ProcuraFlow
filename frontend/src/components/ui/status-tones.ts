export type StatusTone = "neutral" | "success" | "warning" | "danger" | "info" | "attention";

export const STATUS_TONE_NAMES: readonly StatusTone[] = [
  "neutral",
  "success",
  "warning",
  "danger",
  "info",
  "attention",
];

/**
 * Document and record statuses mapped to a meaning, not a colour: neutral = no decision yet, warning = waiting on
 * someone, info = in progress, attention = needs a look, success = approved, paid, received or done,
 * danger = refused, failed or over limit. The keys cover the purchase request, purchase order, invoice, payment run,
 * delivery, return, amendment, approval step, supplier document, bank details, email outbox and Copilot run and
 * document statuses (StatusBadge.test.tsx checks this list against the backend enums).
 */
export const STATUS_TONES: Record<string, StatusTone> = {
  draft: "neutral",
  submitted: "warning",
  approved: "success",
  ordered: "info",
  partially_received: "attention",
  received: "success",
  cancelled: "danger",
  active: "success",
  inactive: "neutral",
  pending: "neutral",
  on_time: "success",
  delayed: "danger",
  partial: "attention",
  rejected: "danger",
  converted: "info",
  skipped: "neutral",
  ok: "success",
  warning: "warning",
  over: "danger",
  applied: "success",
  pending_approval: "warning",
  valid: "success",
  expiring_soon: "warning",
  expired: "danger",
  released: "success",
  paid: "success",
  unpaid: "warning",
  overdue: "danger",
  matched: "info",
  exception: "attention",
  on_hold: "warning",
  void: "neutral",
  open: "warning",
  sent: "success",
  resolved: "success",
  current: "success",
  superseded: "neutral",
  queued: "neutral",
  logged: "neutral",
  good: "success",
  damaged: "danger",
  wrong_item: "attention",
  other: "neutral",
  running: "info",
  awaiting_approval: "warning",
  indexing: "info",
  ready: "success",
  failed: "danger",
};

/** "partially_received" becomes "Partially received". */
export function statusLabel(status: string): string {
  const spaced = status.replace(/_/g, " ").trim();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}
