import { FileText } from "lucide-react";

import type { CopilotCitation } from "@/api/copilot";

interface CitationListProps {
  citations: CopilotCitation[];
}

/** Where an answer came from: the document, the page and the passage itself, so a reader can check it. */
export function CitationList({ citations }: CitationListProps) {
  if (citations.length === 0) return null;
  return (
    <section aria-label="Sources" className="space-y-2">
      <h3 className="text-sm font-semibold text-text-primary">Sources</h3>
      <ol className="space-y-2">
        {citations.map((citation, index) => (
          <li
            key={`${citation.document_id}-${citation.page ?? "none"}-${index}`}
            className="rounded-control border border-border bg-bg p-3"
          >
            <p className="flex items-center gap-2 text-sm font-medium text-text-primary">
              <FileText aria-hidden="true" className="h-4 w-4 shrink-0 text-text-muted" />
              <span className="min-w-0 break-words">{citation.title}</span>
              {citation.page !== null && <span className="shrink-0 text-text-secondary">· page {citation.page}</span>}
            </p>
            <blockquote className="mt-1 whitespace-pre-wrap break-words text-sm text-text-secondary">
              {citation.snippet}
            </blockquote>
          </li>
        ))}
      </ol>
    </section>
  );
}
