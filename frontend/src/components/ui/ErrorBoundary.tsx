import { Component, type ErrorInfo, type ReactNode } from "react";

import { isChunkLoadError } from "@/lib/chunkError";

import { Button } from "./Button";
import { ErrorState } from "./ErrorState";

interface ErrorBoundaryProps {
  children: ReactNode;
  /** Defaults to a full page reload; tests inject a stub. */
  onReload?: () => void;
}

interface ErrorBoundaryState {
  error: unknown;
  hasError: boolean;
}

function reloadPage(): void {
  window.location.reload();
}

// Without a boundary a failed chunk load unmounts the whole tree and leaves a blank page.
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null, hasError: false };

  static getDerivedStateFromError(error: unknown): ErrorBoundaryState {
    return { error, hasError: true };
  }

  componentDidCatch(error: unknown, info: ErrorInfo): void {
    console.error("The page failed to render", error, info.componentStack);
  }

  render(): ReactNode {
    if (!this.state.hasError) return this.props.children;

    const message = isChunkLoadError(this.state.error)
      ? "A new version of the app may have been released, so this page could not be loaded. Reload to continue."
      : "Something went wrong while showing this page. Reloading usually fixes it.";

    return (
      <div className="flex min-h-screen items-center justify-center bg-bg px-4">
        <ErrorState message={message} action={<Button onClick={this.props.onReload ?? reloadPage}>Reload</Button>} />
      </div>
    );
  }
}
