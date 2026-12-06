import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";

export function CardTitle({ children }: { children: string }) {
  return <h2 className="mb-3 text-title text-text-primary">{children}</h2>;
}

interface CardHeaderProps {
  title: string;
  /** Quiet links on the right ("View all"). */
  links?: { to: string; label: string }[];
}

export function CardHeader({ title, links = [] }: CardHeaderProps) {
  return (
    <div className="mb-3 flex items-center justify-between gap-3">
      <h2 className="text-title text-text-primary">{title}</h2>
      <div className="flex items-center gap-3">
        {links.map((link) => (
          <Link
            key={link.to}
            to={link.to}
            className="rounded-control text-sm font-medium text-brand underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          >
            {link.label}
          </Link>
        ))}
      </div>
    </div>
  );
}

export function RetryButton({ onRetry }: { onRetry: () => unknown }) {
  return (
    <Button variant="secondary" size="sm" onClick={() => void onRetry()}>
      Try again
    </Button>
  );
}

/** A placeholder for a chart: announced once as loading, with the shapes hidden from assistive technology. */
export function ChartSkeleton({ label }: { label: string }) {
  return (
    <div role="status" aria-busy="true" className="space-y-3">
      <Skeleton className="h-6 w-48" />
      <Skeleton className="h-44 w-full" />
      <span className="sr-only">Loading {label}</span>
    </div>
  );
}

/** Rows of text placeholders for a list card. */
export function ListSkeleton({ label, rows = 4 }: { label: string; rows?: number }) {
  return (
    <div role="status" aria-busy="true" className="space-y-3">
      {Array.from({ length: rows }, (_, index) => (
        <Skeleton key={index} className="h-9 w-full" />
      ))}
      <span className="sr-only">Loading {label}</span>
    </div>
  );
}

export function CardNote({ children }: { children: ReactNode }) {
  return <p className="py-8 text-center text-sm text-text-secondary">{children}</p>;
}
