import { useState } from "react";
import { Link } from "react-router-dom";

import { extractErrorMessage } from "@/api/client";
import {
  RUN_STATUS_LABELS,
  useAgentRunsForRequest,
  useApproveAgentRun,
  useCopilotStatus,
  useRejectAgentRun,
  useStartAgentRun,
  type AgentRun,
} from "@/api/copilot";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Label } from "@/components/ui/Label";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { Textarea } from "@/components/ui/Textarea";
import { useToast } from "@/components/ui/toast-context";
import { useAuth } from "@/lib/auth-context";
import { formatDateTime, formatMoney } from "@/lib/utils";

import { RecommendationView } from "./RecommendationView";

interface AgentRunPanelProps {
  requestId: number;
  /** The request's own status: a recommendation is only offered for an approved request. */
  requestStatus: string;
}

const OPEN_RUN_STATUSES: readonly AgentRun["status"][] = ["running", "awaiting_approval"];

const TONE_OF_RUN: Record<AgentRun["status"], string> = {
  running: "pending",
  awaiting_approval: "submitted",
  approved: "approved",
  rejected: "rejected",
  failed: "exception",
};

function cannotApproveReason(orderable: boolean, startedByMe: boolean, mayCreateOrders: boolean): string {
  if (!orderable)
    return "This recommendation cannot be ordered. You can reject it and start again once the request is fixed.";
  if (!mayCreateOrders) return "Approving needs the permission to create purchase orders, which you do not have.";
  if (startedByMe) {
    return "Someone else who can create purchase orders has to approve this: you cannot approve a recommendation you started.";
  }
  return "You cannot approve this recommendation.";
}

function DecisionBox({ run, canApprove }: { run: AgentRun; canApprove: boolean }) {
  const { showToast } = useToast();
  const { user, hasPermission } = useAuth();
  const startedByMe = user?.id === run.created_by.id;
  const mayCreateOrders = hasPermission("po:create");
  const approve = useApproveAgentRun();
  const reject = useRejectAgentRun();
  const [comment, setComment] = useState("");
  const [confirming, setConfirming] = useState(false);
  const busy = approve.isPending || reject.isPending;
  const orderable = run.recommendation !== null && run.recommendation.issues.length === 0;

  const decide = async (kind: "approve" | "reject") => {
    try {
      if (kind === "approve") await approve.mutateAsync({ runId: run.id, comment: comment.trim() });
      else await reject.mutateAsync({ runId: run.id, comment: comment.trim() });
      showToast(kind === "approve" ? "Draft purchase orders created" : "Recommendation rejected");
    } catch (error) {
      showToast(extractErrorMessage(error), "error");
    } finally {
      setConfirming(false);
    }
  };

  return (
    <div className="space-y-3 border-t border-border pt-4">
      <div>
        <Label htmlFor={`agent-comment-${run.id}`}>Comment (optional)</Label>
        <Textarea
          id={`agent-comment-${run.id}`}
          rows={2}
          maxLength={1000}
          value={comment}
          onChange={(event) => setComment(event.target.value)}
        />
      </div>
      {!canApprove && (
        <p className="text-sm text-text-secondary">{cannotApproveReason(orderable, startedByMe, mayCreateOrders)}</p>
      )}
      <div className="flex flex-wrap gap-2">
        {canApprove && (
          <Button disabled={busy} onClick={() => setConfirming(true)}>
            Approve and create draft orders
          </Button>
        )}
        {(startedByMe || mayCreateOrders) && (
          <Button variant="danger" disabled={busy} onClick={() => void decide("reject")}>
            Reject
          </Button>
        )}
      </div>
      <ConfirmDialog
        isOpen={confirming}
        title="Create draft purchase orders"
        message={
          run.recommendation
            ? `This creates ${run.recommendation.orders.length} draft purchase order(s) worth ${formatMoney(run.recommendation.total, run.recommendation.currency_code)} and converts the request.`
            : "This creates the draft purchase orders."
        }
        confirmLabel="Create draft orders"
        isLoading={approve.isPending}
        onConfirm={() => void decide("approve")}
        onCancel={() => setConfirming(false)}
      />
    </div>
  );
}

function RunBody({ run, canApprove }: { run: AgentRun; canApprove: boolean }) {
  return (
    <div className="space-y-4">
      <p className="text-sm text-text-secondary">
        Started by {run.created_by.full_name} · {formatDateTime(run.created_at)}
      </p>
      {run.status === "failed" && run.error_message && (
        <p role="alert" className="break-words rounded-control bg-danger-bg p-3 text-sm text-danger-fg">
          {run.error_message}
        </p>
      )}
      {run.recommendation && <RecommendationView recommendation={run.recommendation} explanation={run.explanation} />}
      {run.status === "awaiting_approval" && <DecisionBox run={run} canApprove={canApprove} />}
      {run.status === "approved" && (
        <p className="text-sm text-text-secondary">
          Approved by {run.decided_by?.full_name ?? "—"} · {formatDateTime(run.decided_at)}
          {run.purchase_order_ids.length > 0 && " · "}
          {run.purchase_order_ids.map((id, index) => (
            <span key={id}>
              {index > 0 && ", "}
              <Link to={`/purchase-orders/${id}`} className="text-brand underline">
                Order {id}
              </Link>
            </span>
          ))}
        </p>
      )}
      {run.status === "rejected" && (
        <p className="break-words text-sm text-text-secondary">
          Rejected by {run.decided_by?.full_name ?? "—"} · {formatDateTime(run.decided_at)}
          {run.decision_comment && ` — ${run.decision_comment}`}
        </p>
      )}
    </div>
  );
}

/** The purchasing agent on an approved request: it recommends, a person decides, and only then are orders drafted. */
export function AgentRunPanel({ requestId, requestStatus }: AgentRunPanelProps) {
  const { showToast } = useToast();
  const { data: status } = useCopilotStatus();
  const relevant = requestStatus === "approved" || requestStatus === "converted";
  const allowed = Boolean(status?.can_run_agent) && relevant;
  const { data: runs, isLoading, isError } = useAgentRunsForRequest(requestId, allowed);
  const start = useStartAgentRun();

  if (!allowed) return null;

  const latest = runs?.[0];
  const canStart = requestStatus === "approved" && (!latest || !OPEN_RUN_STATUSES.includes(latest.status));

  const startRun = async () => {
    try {
      await start.mutateAsync(requestId);
    } catch (error) {
      showToast(extractErrorMessage(error), "error");
    }
  };

  return (
    <Card padding="md" className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-text-primary">Purchasing recommendation</h2>
          <p className="text-sm text-text-secondary">
            The Copilot compares current prices and checks the budget. Nothing is ordered until a person approves it.
          </p>
        </div>
        {latest && <StatusBadge status={TONE_OF_RUN[latest.status]} label={RUN_STATUS_LABELS[latest.status]} />}
      </div>
      {isLoading && <p className="text-sm text-text-secondary">Loading…</p>}
      {isError && <p className="text-sm text-danger-fg">The recommendation could not be loaded.</p>}
      {latest && <RunBody run={latest} canApprove={latest.can_approve} />}
      {canStart && (
        <div>
          <Button variant={latest ? "secondary" : "primary"} loading={start.isPending} onClick={() => void startRun()}>
            {latest ? "Get a new recommendation" : "Get a recommendation"}
          </Button>
        </div>
      )}
    </Card>
  );
}
