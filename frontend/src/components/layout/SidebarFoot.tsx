import { ArrowRight, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";

import { cn } from "@/lib/utils";

import { useCopilotAvailable } from "./use-copilot-available";

interface SidebarFootProps {
  /** Called after the Copilot link is followed, so the mobile drawer can close itself. */
  onNavigate?: () => void;
}

/**
 * The foot of the navigation: a card pointing at the Procurement Copilot, shown only while the Copilot is on and the
 * person may use it, then the application version.
 */
export function SidebarFoot({ onNavigate }: SidebarFootProps) {
  const copilotAvailable = useCopilotAvailable();

  return (
    <div className="space-y-3 px-2 pb-3 pt-2">
      {copilotAvailable && (
        <div data-testid="copilot-card" className="rounded-card bg-copilot-card p-3 text-copilot-card-fg">
          <div className="flex items-center gap-2">
            <Sparkles aria-hidden="true" className="h-4 w-4 shrink-0" />
            <p className="text-sm font-semibold">Procurement Copilot</p>
          </div>
          <p className="mt-1 text-cell text-text-secondary">Ask questions about your uploaded contracts.</p>
          <Link
            to="/copilot"
            onClick={onNavigate}
            className={cn(
              "mt-2 inline-flex items-center gap-1 rounded-control text-sm font-medium text-brand underline-offset-2 hover:underline",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus",
            )}
          >
            Open Copilot
            <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
          </Link>
        </div>
      )}
      <p className="px-3 text-caption text-text-muted tabular-nums">v{__APP_VERSION__}</p>
    </div>
  );
}
