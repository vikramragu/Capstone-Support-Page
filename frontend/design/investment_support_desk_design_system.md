---
name: "Investment Support Desk"
description: "Calm, trustworthy, neutral fintech design system for Groww investors and internal support staff."
---

## Overview

**Investment Support Desk** ("for Groww investors") is a calm, trustworthy, neutral fintech system designed for two audiences: retail mutual fund investors seeking verified, source-cited facts in a public chat, and internal Groww support and product staff reviewing replies, managing approvals, and auditing data freshness.

The aesthetic is **Corporate / Modern Minimalism** inspired by shadcn/ui: crisp white cards on a cool slate canvas (`#F8FAFC`), 1px hairline borders (`#E2E8F0`), 12px card corners, soft ambient elevation, and a single deep teal accent (`#0F766E`). No Groww brand colors or logos are used.

## Colors

The palette pairs a cool slate neutral foundation with a single deep teal accent (`#0F766E`) and clear semantic status colors (green for approved/live, amber for pending/flagged/stale, red for failed/withdrawn, slate for neutral).

- **Primary (`#0F766E`):** Deep teal used exclusively for primary actions, active navigation states, and key focus indicators.
- **Surfaces:** Page background is `#F8FAFC` (`surface`); cards and drawers sit on `#FFFFFF` (`surface-container-lowest`) with 1px `#E2E8F0` (`outline-variant`) borders.
- **Status:** Semantic colors are never used decoratively and are always paired with a text label or icon.

```yaml
colors:
  primary: "#0F766E"
  on-primary: "#FFFFFF"
  primary-container: "#CCFBF1"
  on-primary-container: "#0F514B"
  surface: "#F8FAFC"
  on-surface: "#0F172A"
  on-surface-variant: "#475569"
  surface-container-lowest: "#FFFFFF"
  surface-container-low: "#F1F5F9"
  surface-container: "#E2E8F0"
  outline: "#CBD5E1"
  outline-variant: "#E2E8F0"
  success: "#15803D"
  on-success: "#FFFFFF"
  success-container: "#DCFCE7"
  on-success-container: "#14532D"
  warning: "#B45309"
  on-warning: "#FFFFFF"
  warning-container: "#FEF3C7"
  on-warning-container: "#78350F"
  error: "#B91C1C"
  on-error: "#FFFFFF"
  error-container: "#FEE2E2"
  on-error-container: "#7F1D1D"
  neutral: "#475569"
  on-neutral: "#FFFFFF"
  neutral-container: "#F1F5F9"
  on-neutral-container: "#334155"
```

## Typography

**Inter** is used across all headings, body copy, and UI controls for high legibility and clean tabular figures (`tabular-nums`) on NAVs, percentages, dates, and review counts. **JetBrains Mono** is used for technical routing notes and audit logs. Every icon is paired with a text label.

```yaml
typography:
  headline-lg:
    fontFamily: "Inter"
    fontSize: 28px
    fontWeight: 600
    lineHeight: 34px
    letterSpacing: -0.5px
  headline-md:
    fontFamily: "Inter"
    fontSize: 22px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.3px
  headline-sm:
    fontFamily: "Inter"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.2px
  title-md:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: -0.1px
  body-lg:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 21px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 19px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 500
    lineHeight: 20px
    letterSpacing: 0px
  label-md:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  label-sm:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.1px
  mono-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
```

## Layout & Spacing

The layout uses an **8px grid** with a 4px half-step for tight inline controls.
- **Public Chat (Desktop & Mobile):** Centered reading column (`max-w-3xl` for chat, expanding cleanly when the collapsible FAQ side panel is open on desktop; full-width with bottom sheet FAQ on 390px mobile).
- **Staff Portal (Desktop & Tablet):** Fixed 240px left sidebar on desktop (`min-h-screen`), collapsing to a top navigation bar on tablet/smaller viewports, paired with a sticky top bar and generous 24px–32px content padding.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 40px
  page-margin: 24px
```

## Elevation & Depth

Hierarchy relies on surface contrast (`#FFFFFF` cards on `#F8FAFC` background) and crisp 1px `#E2E8F0` borders, paired with soft, low-opacity shadows (`shadow-sm` for cards, `shadow-lg` for drawers, dialogs, and toasts). No heavy drop shadows or glassmorphic blurs are used.

## Shapes

Cards, panels, and dialogs use a consistent **12px** (`rounded-md`) corner radius. Buttons, inputs, and table rows use **8px** (`rounded`), while status badges and filter chips use **9999px** (`rounded-full`) or **6px** (`rounded-sm`) for compact tags.

```yaml
rounded:
  sm: 6px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  full: 9999px
```

## Motion & Micro-interaction

Motion is subtle and restrained—limited to quick opacity fades and short vertical or horizontal slides (`transform` and `opacity` only). Nothing loops decoratively.

```yaml
motion:
  state-change:
    duration: 150ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

- **Tone:** Calm, factual, transparent, and plain-spoken. Never speculative, promotional, or advisory.
- **Capitalisation:** Sentence case for headings, labels, buttons, and table headers.
- **Numbers & Dates:** Always use `tabular-nums`. Dates follow `DD MMM YYYY` (e.g. `01 Dec 2026`, `23 Nov 2026`). Currency uses `₹` with Indian grouping (`₹5,123.4567`).
- **States:** Every list and page defines an explicit empty state (icon, one line, next step) and a skeleton loading state.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
- **Tabs** → `@components/tabs.html` — `tabs-horizontal`, `tabs-with-icon`
