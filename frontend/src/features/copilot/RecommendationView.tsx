import { AlertTriangle, CheckCircle2, Info } from "lucide-react";

import type { AgentExplanation, AgentRecommendation, BudgetCheck, ProposedLine } from "@/api/copilot";
import { formatMoney, formatNumber } from "@/lib/utils";

import { CitationList } from "./CitationList";

const PRICE_FORMAT = { minimumFractionDigits: 2, maximumFractionDigits: 4 } as const;

const BUDGET_TITLES: Record<BudgetCheck["status"], string> = {
  ok: "Within budget",
  over: "Over budget",
  no_budget: "No budget set",
  no_cost_centre: "No cost centre",
  unknown: "Budget not checked",
};

function BudgetNote({ budget }: { budget: BudgetCheck }) {
  const isOver = budget.status === "over";
  const Icon = budget.status === "ok" ? CheckCircle2 : isOver ? AlertTriangle : Info;
  const tone = budget.status === "ok" ? "text-success-fg" : isOver ? "text-danger-fg" : "text-text-secondary";
  return (
    <div className="flex gap-2 text-sm">
      <Icon aria-hidden="true" className={`mt-0.5 h-4 w-4 shrink-0 ${tone}`} />
      <div>
        <p className={`font-medium ${tone}`}>{BUDGET_TITLES[budget.status]}</p>
        {budget.cost_centre_name && <p className="text-text-secondary">Cost centre {budget.cost_centre_name}</p>}
        {budget.remaining !== null && (
          <p className="tabular-nums text-text-secondary">
            Remaining {formatMoney(budget.remaining, budget.base_currency_code)}
            {budget.proposed_total !== null &&
              ` · this order ${formatMoney(budget.proposed_total, budget.base_currency_code)}`}
          </p>
        )}
        {budget.note && <p className="text-text-secondary">{budget.note}</p>}
      </div>
    </div>
  );
}

function LineRow({ line, currency }: { line: ProposedLine; currency: string }) {
  return (
    <li className="space-y-1 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="min-w-0 break-words text-sm font-medium text-text-primary">{line.description}</p>
        <p className="text-sm tabular-nums text-text-primary">{formatMoney(line.line_total, currency)}</p>
      </div>
      <p className="text-sm tabular-nums text-text-secondary">
        {formatNumber(line.quantity)} × {formatNumber(line.unit_price, PRICE_FORMAT)} {currency}
        {` · ${line.price_source === "catalog" ? "contract price" : "request estimate"}`}
        {line.lead_time_days !== null &&
          ` · ${line.lead_time_days} ${line.lead_time_days === 1 ? "day" : "days"} to deliver`}
      </p>
      <p className="text-sm text-text-secondary">{line.reason}</p>
    </li>
  );
}

function Explanation({ explanation }: { explanation: AgentExplanation }) {
  return (
    <section aria-label="Explanation" className="space-y-3">
      <h3 className="text-sm font-semibold text-text-primary">Why</h3>
      <p className="whitespace-pre-wrap break-words text-sm text-text-primary">{explanation.text}</p>
      <p className="text-xs text-text-muted">
        {explanation.source === "model"
          ? "Written by the language model from the figures above and the cited documents."
          : "Written from a fixed template: the language model was not used for this text."}
      </p>
      <CitationList citations={explanation.citations} />
    </section>
  );
}

interface RecommendationViewProps {
  recommendation: AgentRecommendation;
  explanation: AgentExplanation | null;
}

/** Every figure here was computed on the server from the database; the language model only wrote the "Why" text. */
export function RecommendationView({ recommendation, explanation }: RecommendationViewProps) {
  const currency = recommendation.currency_code;
  return (
    <div className="space-y-5">
      {recommendation.issues.length > 0 && (
        <div role="alert" className="rounded-control bg-warning-bg p-3 text-sm text-warning-fg">
          <p className="font-medium">This request cannot be ordered as it stands:</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            {recommendation.issues.map((issue) => (
              <li key={issue} className="break-words">
                {issue}
              </li>
            ))}
          </ul>
        </div>
      )}

      {recommendation.orders.map((order) => (
        <section key={order.supplier_id} aria-label={`Order for ${order.supplier_name}`}>
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border pb-2">
            <h3 className="min-w-0 break-words text-sm font-semibold text-text-primary">{order.supplier_name}</h3>
            <p className="text-sm font-semibold tabular-nums text-text-primary">{formatMoney(order.total, currency)}</p>
          </div>
          <ul className="divide-y divide-border">
            {order.lines.map((line) => (
              <LineRow key={line.line_id} line={line} currency={currency} />
            ))}
          </ul>
        </section>
      ))}

      <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm tabular-nums">
        <dt className="text-text-secondary">Recommended total</dt>
        <dd className="text-right font-semibold text-text-primary">{formatMoney(recommendation.total, currency)}</dd>
        <dt className="text-text-secondary">Estimate on the request</dt>
        <dd className="text-right text-text-primary">{formatMoney(recommendation.estimated_total, currency)}</dd>
        <dt className="text-text-secondary">Saving against the estimate</dt>
        <dd className="text-right text-text-primary">{formatMoney(recommendation.saving, currency)}</dd>
      </dl>

      <BudgetNote budget={recommendation.budget} />

      {explanation && <Explanation explanation={explanation} />}
    </div>
  );
}
