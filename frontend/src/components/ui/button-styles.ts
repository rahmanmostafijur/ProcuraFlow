import type { ButtonSize, ButtonVariant } from "./Button";

export const variantStyles: Record<ButtonVariant, string> = {
  primary: "bg-brand text-on-brand hover:bg-brand-hover active:brightness-95",
  secondary: "border border-border-strong bg-surface text-text-primary hover:bg-bg active:bg-border",
  danger: "bg-danger-solid text-danger-on hover:opacity-90 active:opacity-80",
  ghost: "bg-transparent text-text-secondary hover:bg-bg hover:text-text-primary active:bg-border",
};

export const sizeStyles: Record<ButtonSize, string> = {
  sm: "min-h-8 px-3 py-1 text-sm",
  md: "min-h-10 px-4 py-2 text-sm",
  lg: "min-h-11 px-5 py-2.5 text-body",
};
