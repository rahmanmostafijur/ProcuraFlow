import { AlertCircle } from "lucide-react";
import type { ReactNode } from "react";

interface ErrorStateProps {
  message?: string;
  /** A short heading above the message, for page-level failures. */
  title?: string;
  /** Usually a retry button. */
  action?: ReactNode;
}

export function ErrorState({ message = "Something went wrong.", title, action }: ErrorStateProps) {
  return (
    <div role="alert" className="flex flex-col items-center justify-center gap-2 py-16 text-center">
      <span className="flex h-12 w-12 items-center justify-center rounded-full bg-danger-bg text-danger-fg">
        <AlertCircle aria-hidden="true" className="h-6 w-6" />
      </span>
      {title && <p className="text-title text-text-primary">{title}</p>}
      <p className={title ? "max-w-sm text-sm text-text-secondary" : "text-sm font-medium text-danger-fg"}>{message}</p>
      {action}
    </div>
  );
}
