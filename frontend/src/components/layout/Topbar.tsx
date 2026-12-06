import { Menu, Search } from "lucide-react";

import { IconButton } from "@/components/ui/IconButton";

import { NotificationBell } from "./NotificationBell";
import { ThemeToggle } from "./ThemeToggle";
import { UserMenu } from "./UserMenu";

interface TopbarProps {
  onOpenSearch: () => void;
  onOpenMenu: () => void;
}

// The palette answers Ctrl+K and Cmd+K; show the one the person's keyboard has.
function shortcutHint(): string {
  const isApple = typeof navigator !== "undefined" && /Mac|iPhone|iPad/i.test(navigator.userAgent);
  return isApple ? "⌘ K" : "Ctrl K";
}

export function Topbar({ onOpenSearch, onOpenMenu }: TopbarProps) {
  return (
    <header className="flex h-16 shrink-0 items-center gap-2 border-b border-border bg-surface px-4 sm:gap-3 md:px-6">
      <IconButton
        aria-label="Open navigation"
        className="md:hidden"
        icon={<Menu className="h-5 w-5" />}
        onClick={onOpenMenu}
      />
      <button
        type="button"
        onClick={onOpenSearch}
        aria-keyshortcuts="Control+K Meta+K"
        className="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-control border border-border bg-bg px-3 text-left text-sm text-text-secondary transition-colors duration-fast ease-standard hover:border-border-strong focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus md:max-w-md"
      >
        <Search className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span className="flex-1 truncate">Search anything</span>
        <kbd className="hidden rounded border border-border bg-surface px-1.5 py-0.5 text-xs font-medium text-text-secondary sm:inline">
          {shortcutHint()}
        </kbd>
      </button>
      <div className="ml-auto flex shrink-0 items-center gap-1 sm:gap-2">
        <ThemeToggle />
        <NotificationBell />
        <UserMenu />
      </div>
    </header>
  );
}
