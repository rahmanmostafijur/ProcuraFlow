import { Card } from "@/components/ui/Card";

import { Section, SubHeading, ThemePair } from "./showcase";

// Tailwind only generates classes it can read, so every swatch class is written out in full.
const TEAL_RAMP = [
  ["50", "bg-teal-50"],
  ["100", "bg-teal-100"],
  ["200", "bg-teal-200"],
  ["300", "bg-teal-300"],
  ["400", "bg-teal-400"],
  ["500", "bg-teal-500"],
  ["600", "bg-teal-600"],
  ["700", "bg-teal-700"],
  ["800", "bg-teal-800"],
  ["900", "bg-teal-900"],
  ["950", "bg-teal-950"],
] as const;

const SEMANTIC_TOKENS = [
  ["brand", "bg-brand", "Buttons, links, active nav"],
  ["brand-hover", "bg-brand-hover", "Hover and pressed brand"],
  ["brand-subtle", "bg-brand-subtle", "Selected rows, Copilot card"],
  ["success", "bg-success-bg", "Approved, paid, received (status only)"],
  ["warning", "bg-warning-bg", "Waiting on someone"],
  ["danger", "bg-danger-bg", "Refused, failed, over budget"],
  ["attention", "bg-attention-bg", "Needs a look"],
  ["info", "bg-info-bg", "In progress"],
] as const;

const TYPE_SCALE = [
  ["Page title 28 / 34, 700", "text-page-title"],
  ["Section title 18 / 26, 600", "text-title"],
  ["Stat figure 28 / 32, 700 tabular", "text-stat"],
  ["Body 14 / 22, 400", "text-body"],
  ["Table text 13 / 20, 400", "text-cell"],
  ["Caption and chip 12 / 16, 500", "text-xs font-medium"],
] as const;

const RADII = [
  ["Controls 8 px", "rounded-control"],
  ["Cards 12 px", "rounded-card"],
  ["Chips and avatars full", "rounded-full"],
] as const;

function Ramp() {
  return (
    <div>
      <SubHeading>Teal (the brand) and where it is used</SubHeading>
      <div className="grid grid-cols-6 gap-1 sm:grid-cols-11">
        {TEAL_RAMP.map(([step, swatch]) => (
          <div key={step} className="space-y-1 text-center">
            <div className={`h-10 rounded-control border border-border ${swatch}`} />
            <p className="text-xs tabular-nums text-text-secondary">{step}</p>
          </div>
        ))}
      </div>
      <p className="mt-2 text-sm text-text-secondary">
        Light uses 700 for the brand and 800 on hover; dark uses 400 and 300. Green is kept for status only, so a brand
        button and an approved chip never look alike.
      </p>
    </div>
  );
}

function SemanticTokens() {
  return (
    <div>
      <SubHeading>Semantic tokens</SubHeading>
      <ul className="grid gap-2 sm:grid-cols-2">
        {SEMANTIC_TOKENS.map(([name, swatch, use]) => (
          <li key={name} className="flex items-center gap-3 text-sm">
            <span className={`h-8 w-8 shrink-0 rounded-control border border-border ${swatch}`} aria-hidden="true" />
            <span>
              <span className="font-medium text-text-primary">{name}</span>
              <span className="block text-xs text-text-secondary">{use}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function TypeAndShape() {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card padding="md">
        <SubHeading>Type scale (Inter, tabular figures)</SubHeading>
        <ul className="space-y-3">
          {TYPE_SCALE.map(([label, classes]) => (
            <li key={label}>
              <p className={`${classes} text-text-primary`}>
                {classes === "text-stat" ? <span data-kpi>1,284,000</span> : "Purchase order approved"}
              </p>
              <p className="text-xs text-text-secondary">{label}</p>
            </li>
          ))}
        </ul>
      </Card>
      <Card padding="md">
        <SubHeading>Radius, elevation, motion</SubHeading>
        <div className="flex flex-wrap items-center gap-4">
          {RADII.map(([label, radius]) => (
            <div key={label} className="space-y-1">
              <div className={`h-12 w-20 border border-border-strong bg-surface ${radius}`} />
              <p className="text-xs text-text-secondary">{label}</p>
            </div>
          ))}
          <div className="space-y-1">
            <div className="h-12 w-20 rounded-card border border-border bg-surface-raised shadow-elev-2" />
            <p className="text-xs text-text-secondary">Menus and dialogs: one soft shadow</p>
          </div>
        </div>
        <p className="mt-4 text-sm text-text-secondary">
          Cards use a 1 px border and no shadow. Hover, focus, menus and dialogs animate for 120 to 200 ms with an
          ease-out curve; with reduced motion requested, every transition and animation is off.
        </p>
      </Card>
    </div>
  );
}

export function FoundationsSection() {
  return (
    <Section
      id="foundations"
      title="Colour, type and shape"
      intro="One teal brand over navy neutrals. Colours come from tokens in both themes; nothing on screen uses a raw palette class."
    >
      <ThemePair>
        <div className="space-y-8">
          <Ramp />
          <SemanticTokens />
          <TypeAndShape />
        </div>
      </ThemePair>
    </Section>
  );
}
