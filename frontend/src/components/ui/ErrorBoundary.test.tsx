import { fireEvent, render, screen } from "@testing-library/react";
import { Suspense, lazy } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { isChunkLoadError } from "@/lib/chunkError";

import { ErrorBoundary } from "./ErrorBoundary";

function Boom({ message }: { message: string }): never {
  throw new Error(message);
}

beforeEach(() => {
  // React logs every caught render error; the noise hides real failures in the test output.
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});

afterEach(() => vi.restoreAllMocks());

describe("isChunkLoadError", () => {
  it.each([
    "Failed to fetch dynamically imported module: https://app.example/assets/Page-abc.js",
    "error loading dynamically imported module",
    "Importing a module script failed.",
    "Loading chunk 12 failed.",
  ])("recognises %s", (message) => {
    expect(isChunkLoadError(new Error(message))).toBe(true);
  });

  it("does not mistake an ordinary error or a non-error for a chunk failure", () => {
    expect(isChunkLoadError(new Error("Cannot read properties of undefined"))).toBe(false);
    expect(isChunkLoadError("Failed to fetch dynamically imported module")).toBe(false);
  });
});

describe("ErrorBoundary", () => {
  it("renders its children when nothing fails", () => {
    render(
      <ErrorBoundary onReload={vi.fn()}>
        <p>All good</p>
      </ErrorBoundary>,
    );

    expect(screen.getByText("All good")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("offers a reload instead of a blank screen when a lazy chunk fails to load", async () => {
    const onReload = vi.fn();
    const Page = lazy(() => Promise.reject(new Error("Failed to fetch dynamically imported module: /assets/x.js")));

    render(
      <ErrorBoundary onReload={onReload}>
        <Suspense fallback={<p>Loading</p>}>
          <Page />
        </Suspense>
      </ErrorBoundary>,
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(/new version/i);
    fireEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(onReload).toHaveBeenCalledTimes(1);
  });

  it("also catches any other render error and offers the same reload", () => {
    const onReload = vi.fn();

    render(
      <ErrorBoundary onReload={onReload}>
        <Boom message="Cannot read properties of undefined" />
      </ErrorBoundary>,
    );

    expect(screen.getByRole("alert")).toHaveTextContent(/something went wrong/i);
    expect(screen.getByRole("alert")).not.toHaveTextContent(/cannot read properties/i);
    fireEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(onReload).toHaveBeenCalledTimes(1);
  });
});
