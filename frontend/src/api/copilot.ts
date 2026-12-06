import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiClient } from "./client";

// Amounts are decimal strings from the server. They are shown with formatCurrency and never turned into numbers
// to be added up here.

export interface CopilotStatus {
  enabled: boolean;
  can_ask: boolean;
  can_manage_documents: boolean;
  can_run_agent: boolean;
  can_approve_agent: boolean;
}

/** Whether the Copilot is on and what the signed-in person may do with it. Off or failing means "nothing". */
export function useCopilotStatus() {
  return useQuery({
    queryKey: ["copilot", "status"],
    queryFn: async () => {
      const { data } = await apiClient.get<CopilotStatus>("/copilot/status");
      return data;
    },
    staleTime: 5 * 60 * 1000,
    retry: false,
  });
}

// --- documents ------------------------------------------------------------------------------------------------------

export type CopilotDocumentStatus = "pending" | "indexing" | "ready" | "failed";

export const DOCUMENT_STATUS_LABELS: Record<CopilotDocumentStatus, string> = {
  pending: "Waiting",
  indexing: "Reading",
  ready: "Ready",
  failed: "Failed",
};

export const VISIBILITY_OPTIONS: { value: string; label: string }[] = [
  { value: "", label: "Everyone who can use the Copilot" },
  { value: "po:approve", label: "People who approve purchase orders" },
  { value: "finance:manage", label: "Finance" },
  { value: "supplier:write", label: "People who manage suppliers" },
];

export interface CopilotDocument {
  id: number;
  title: string;
  filename: string;
  supplier_id: number | null;
  supplier_name: string | null;
  required_permission: string | null;
  status: CopilotDocumentStatus;
  error_message: string | null;
  size_bytes: number;
  page_count: number | null;
  chunk_count: number;
  uploaded_by: { id: number; full_name: string };
  created_at: string;
  indexed_at: string | null;
  can_retry: boolean;
  already_uploaded: boolean;
}

export interface CopilotUploadInput {
  file: File;
  title?: string;
  supplier_id?: number;
  required_permission?: string;
}

export function uploadForm(input: CopilotUploadInput): FormData {
  const form = new FormData();
  form.append("file", input.file);
  if (input.title) form.append("title", input.title);
  if (input.supplier_id) form.append("supplier_id", String(input.supplier_id));
  if (input.required_permission) form.append("required_permission", input.required_permission);
  return form;
}

const DOCUMENTS_KEY = ["copilot", "documents"] as const;
const POLL_MS = 2000;

/** Polls while any document is still waiting or being read, so the status moves without a reload. */
export function useCopilotDocuments() {
  return useQuery({
    queryKey: DOCUMENTS_KEY,
    queryFn: async () => {
      const { data } = await apiClient.get<CopilotDocument[]>("/copilot/documents");
      return data;
    },
    refetchInterval: (query) =>
      query.state.data?.some((doc) => doc.status === "pending" || doc.status === "indexing") ? POLL_MS : false,
  });
}

export function useUploadCopilotDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: CopilotUploadInput) => {
      const { data } = await apiClient.post<CopilotDocument>("/copilot/documents", uploadForm(input));
      return data;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DOCUMENTS_KEY }),
  });
}

export function useRetryCopilotDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (documentId: number) => {
      const { data } = await apiClient.post<CopilotDocument>(`/copilot/documents/${documentId}/retry`);
      return data;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DOCUMENTS_KEY }),
  });
}

export function useDeleteCopilotDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (documentId: number) => {
      await apiClient.delete(`/copilot/documents/${documentId}`);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DOCUMENTS_KEY }),
  });
}

// --- questions ------------------------------------------------------------------------------------------------------

export interface CopilotCitation {
  document_id: number;
  title: string;
  filename: string;
  page: number | null;
  snippet: string;
  score: number;
}

export interface CopilotAnswer {
  answer: string;
  /** False when the Copilot does not know: nothing relevant was found, or the answer could not be tied to a source. */
  grounded: boolean;
  citations: CopilotCitation[];
}

export function useAskCopilot() {
  return useMutation({
    mutationFn: async (question: string) => {
      const { data } = await apiClient.post<CopilotAnswer>("/copilot/ask", { question });
      return data;
    },
  });
}

// --- purchasing agent -----------------------------------------------------------------------------------------------

export type AgentRunStatus = "running" | "awaiting_approval" | "approved" | "rejected" | "failed";

export const RUN_STATUS_LABELS: Record<AgentRunStatus, string> = {
  running: "Preparing",
  awaiting_approval: "Waiting for a decision",
  approved: "Approved",
  rejected: "Rejected",
  failed: "Failed",
};

export interface ProposedLine {
  line_id: number;
  product_id: number;
  description: string;
  quantity: number;
  unit_price: string;
  line_total: string;
  price_source: "catalog" | "estimate";
  catalog_item_id: number | null;
  lead_time_days: number | null;
  reason: string;
}

export interface ProposedOrder {
  supplier_id: number;
  supplier_name: string;
  lines: ProposedLine[];
  total: string;
}

export interface BudgetCheck {
  status: "ok" | "over" | "no_budget" | "no_cost_centre" | "unknown";
  base_currency_code: string;
  fiscal_year: number | null;
  cost_centre_name: string | null;
  remaining: string | null;
  proposed_total: string | null;
  note: string | null;
}

export interface AgentRecommendation {
  request_number: string;
  currency_code: string;
  orders: ProposedOrder[];
  total: string;
  estimated_total: string;
  saving: string;
  budget: BudgetCheck;
  issues: string[];
}

export interface AgentExplanation {
  text: string;
  source: "model" | "template";
  citations: CopilotCitation[];
}

export interface AgentRun {
  id: number;
  purchase_request_id: number;
  request_number: string;
  request_title: string;
  status: AgentRunStatus;
  recommendation: AgentRecommendation | null;
  explanation: AgentExplanation | null;
  created_by: { id: number; full_name: string };
  decided_by: { id: number; full_name: string } | null;
  decided_at: string | null;
  decision_comment: string | null;
  purchase_order_ids: number[];
  error_message: string | null;
  created_at: string;
  can_approve: boolean;
  already_open: boolean;
}

const RUNS_KEY = ["copilot", "agent-runs"] as const;
const RUN_POLL_MS = 2000;

/** The newest run of a purchase request, or none. */
export function useAgentRunsForRequest(requestId: number, enabled: boolean) {
  return useQuery({
    queryKey: [...RUNS_KEY, "request", requestId],
    enabled,
    // A run still preparing is refreshed until it settles on a state a person can act on.
    refetchInterval: (query) => (query.state.data?.[0]?.status === "running" ? RUN_POLL_MS : false),
    queryFn: async () => {
      const { data } = await apiClient.get<AgentRun[]>("/copilot/agent/runs", {
        params: { purchase_request_id: requestId },
      });
      return data;
    },
  });
}

function useRunMutation<TInput>(send: (input: TInput) => Promise<AgentRun>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: send,
    // Returned, so the mutation stays pending until the screens have refetched and a button cannot be pressed twice.
    // An approval changes the request (it becomes converted), creates purchase orders and moves budget commitments.
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: RUNS_KEY }),
        queryClient.invalidateQueries({ queryKey: ["requests"] }),
        queryClient.invalidateQueries({ queryKey: ["purchase-orders"] }),
        queryClient.invalidateQueries({ queryKey: ["approvals"] }),
        queryClient.invalidateQueries({ queryKey: ["budgets"] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
      ]),
  });
}

export function useStartAgentRun() {
  return useRunMutation(async (purchaseRequestId: number) => {
    const { data } = await apiClient.post<AgentRun>("/copilot/agent/runs", { purchase_request_id: purchaseRequestId });
    return data;
  });
}

export function useApproveAgentRun() {
  return useRunMutation(async ({ runId, comment }: { runId: number; comment?: string }) => {
    const { data } = await apiClient.post<AgentRun>(`/copilot/agent/runs/${runId}/approve`, {
      comment: comment || null,
    });
    return data;
  });
}

export function useRejectAgentRun() {
  return useRunMutation(async ({ runId, comment }: { runId: number; comment?: string }) => {
    const { data } = await apiClient.post<AgentRun>(`/copilot/agent/runs/${runId}/reject`, {
      comment: comment || null,
    });
    return data;
  });
}
