---
name: tailwind-design-system
description: "Design tokens and theming with Tailwind: semantic colour roles, dark mode, themes, what differs between Tailwind 3 and 4. Use when changing colours, theme, dark mode, spacing scale or the CSS entry file, or moving a project from v3 to v4. Components come from shadcn."
---
# Tailwind Design System

`shadcn` owns components (CLI, registry, `components/ui`). This skill owns tokens, semantic roles and utility conventions.

## Read the major first
His older apps run Tailwind 3, the newer ones 4. Stay on the major the project has; a migration is its own task.

| | Tailwind 3 | Tailwind 4 |
|---|---|---|
| Entry | `@tailwind base; @tailwind components; @tailwind utilities;` | `@import "tailwindcss";` |
| Tokens | `tailwind.config.{js,ts}` plus HSL triplets in `:root` | `@theme` / `@theme inline` in CSS, no config file |
| shadcn colours | `hsl(var(--primary))` | OKLCH values, `var(--primary)` |
| Dark mode | `darkMode: ["class"]` | `@custom-variant dark (&:is(.dark *));` |
| Animation helper | `tailwindcss-animate` | `tw-animate-css` |
| Vite | PostCSS plugin | `@tailwindcss/vite` |

## Working with tokens
1. Look for existing tokens, utilities, theme packs and component primitives before adding any.
2. Organize theme work around semantic tokens for surfaces, text, borders, accents and data-viz roles instead of hardcoded
   one-off values.
3. Keep design-system changes in shared, reusable layers instead of one-off screens.

## Theme structure
- Define one clear theme contract before adding variants: background, surface, text, border, accent, muted, destructive, and chart
  or status roles.
- Keep named themes as data or token layers that can be swapped without rewriting component code.
- When adding a new theme, document the intended mood, core palette roles and typography pairing instead of only listing hex values.
- Preserve accessibility and contrast across light, dark and branded variants. In v4 a class built from a string
  (`bg-${color}-500`) is not generated: map to full class names.
