import { ChevronDown, LogOut, UserRound } from "lucide-react";
import { useId, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { useCompanySettings } from "@/api/companySettings";
import { useDismiss } from "@/components/ui/use-dismiss";
import { useAuth } from "@/lib/auth-context";
import { formatMonthName } from "@/lib/format";
import { cn } from "@/lib/utils";

function initialsOf(name: string | undefined): string {
  const words = (name ?? "").trim().split(/\s+/).filter(Boolean);
  return words
    .slice(0, 2)
    .map((word) => word[0]?.toUpperCase() ?? "")
    .join("");
}

const roleLabel = (name: string | undefined) => (name ?? "").replace(/_/g, " ");

/** The signed-in person and their company: a button showing both, opening a short panel with settings facts and sign out. */
export function UserMenu() {
  const { user, logout } = useAuth();
  const { data: settings } = useCompanySettings();
  const [isOpen, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelId = useId();
  useDismiss(isOpen, () => setOpen(false), containerRef, buttonRef);

  const company = settings?.company_name;
  const currency = settings?.base_currency_code;

  return (
    <div ref={containerRef} className="relative">
      <button
        ref={buttonRef}
        type="button"
        aria-expanded={isOpen}
        aria-controls={isOpen ? panelId : undefined}
        onClick={() => setOpen((open) => !open)}
        className="flex items-center gap-2 rounded-control px-1.5 py-1 text-left transition-colors duration-fast ease-standard hover:bg-bg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus max-sm:min-h-11"
      >
        <span className="sr-only">Account menu, {user?.full_name ?? "signed in"}.</span>
        <span
          aria-hidden="true"
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-subtle text-xs font-semibold text-brand-subtle-fg"
        >
          {initialsOf(user?.full_name) || <UserRound className="h-4 w-4" />}
        </span>
        <span className="hidden min-w-0 lg:block">
          <span className="block max-w-[11rem] truncate text-sm font-medium text-text-primary">
            {company ?? user?.full_name}
          </span>
          <span className="block max-w-[11rem] truncate text-xs text-text-secondary">
            {currency ? `${currency} · ` : ""}
            <span className="capitalize">{roleLabel(user?.role.name)}</span>
          </span>
        </span>
        <ChevronDown
          aria-hidden="true"
          className={cn("hidden h-4 w-4 text-text-secondary sm:block", isOpen && "rotate-180")}
        />
      </button>

      {isOpen && (
        <div
          id={panelId}
          role="region"
          aria-label="Account"
          className="absolute right-0 z-40 mt-2 w-72 rounded-card border border-border bg-surface-raised p-1 shadow-elev-2"
        >
          <div className="px-3 py-2">
            <p className="truncate text-sm font-semibold text-text-primary">{user?.full_name}</p>
            <p className="truncate text-xs text-text-secondary">{user?.email}</p>
            <p className="mt-0.5 text-xs capitalize text-text-secondary">{roleLabel(user?.role.name)}</p>
          </div>
          {settings && (
            <dl className="space-y-1 border-t border-border px-3 py-2 text-xs">
              <div className="flex justify-between gap-3">
                <dt className="text-text-secondary">Company</dt>
                <dd className="truncate text-right font-medium text-text-primary">{settings.company_name}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-text-secondary">Base currency</dt>
                <dd className="font-medium text-text-primary">{settings.base_currency_code}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-text-secondary">Fiscal year starts</dt>
                <dd className="font-medium text-text-primary">{formatMonthName(settings.fiscal_year_start_month)}</dd>
              </div>
            </dl>
          )}
          <div className="border-t border-border pt-1">
            <Link
              to="/profile"
              onClick={() => setOpen(false)}
              className="flex min-h-9 items-center gap-2 rounded-control px-3 text-sm text-text-primary hover:bg-bg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
            >
              <UserRound aria-hidden="true" className="h-4 w-4" />
              Your profile
            </Link>
            <button
              type="button"
              onClick={logout}
              className="flex min-h-9 w-full items-center gap-2 rounded-control px-3 text-left text-sm text-text-primary hover:bg-bg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
            >
              <LogOut aria-hidden="true" className="h-4 w-4" />
              Sign out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
