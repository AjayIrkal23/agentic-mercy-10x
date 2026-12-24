## Quick Reference

```bash
# Create a new project.
~/.claude/bin/mercy-run npx shadcn@latest init --name my-app --preset base-nova
~/.claude/bin/mercy-run npx shadcn@latest init --name my-app --preset a2r6bw --template vite

# Create a design system app (then follow design-system.md).
~/.claude/bin/mercy-run npx shadcn@latest init --name my-ds --preset b0 --template vite --no-monorepo -y
~/.claude/bin/mercy-run npx shadcn@latest init --name my-ds --base base --preset maia --template vite --no-monorepo -y
~/.claude/bin/mercy-run npx shadcn@latest init --name my-ds --base ui-sdk --preset maia --template vite --no-monorepo -y
~/.claude/bin/mercy-run npx shadcn@latest add --all -y

# Create a monorepo project.
~/.claude/bin/mercy-run npx shadcn@latest init --name my-app --preset base-nova --monorepo
~/.claude/bin/mercy-run npx shadcn@latest init --name my-app --preset base-nova --template next --monorepo

# Initialize existing project.
~/.claude/bin/mercy-run npx shadcn@latest init --preset base-nova
~/.claude/bin/mercy-run npx shadcn@latest init --defaults  # shortcut: --template=next --preset=nova (base style implied)

# Apply a preset to an existing project.
~/.claude/bin/mercy-run npx shadcn@latest apply a2r6bw
~/.claude/bin/mercy-run npx shadcn@latest apply a2r6bw --only theme
~/.claude/bin/mercy-run npx shadcn@latest apply a2r6bw --only font
~/.claude/bin/mercy-run npx shadcn@latest apply a2r6bw --only theme,font

# Inspect preset codes and project preset state.
~/.claude/bin/mercy-run npx shadcn@latest preset decode a2r6bw
~/.claude/bin/mercy-run npx shadcn@latest preset url a2r6bw
~/.claude/bin/mercy-run npx shadcn@latest preset open a2r6bw
~/.claude/bin/mercy-run npx shadcn@latest preset resolve
~/.claude/bin/mercy-run npx shadcn@latest preset resolve --json

# Add components.
~/.claude/bin/mercy-run npx shadcn@latest add button card dialog
~/.claude/bin/mercy-run npx shadcn@latest add @magicui/shimmer-button
~/.claude/bin/mercy-run npx shadcn@latest add owner/repo/item
~/.claude/bin/mercy-run npx shadcn@latest add --all

# Preview changes before adding/updating.
~/.claude/bin/mercy-run npx shadcn@latest add button --dry-run
~/.claude/bin/mercy-run npx shadcn@latest add button --diff button.tsx
~/.claude/bin/mercy-run npx shadcn@latest add @acme/form --view button.tsx
~/.claude/bin/mercy-run npx shadcn@latest add owner/repo/item --dry-run

# Search registries.
~/.claude/bin/mercy-run npx shadcn@latest search @shadcn -q "sidebar"
~/.claude/bin/mercy-run npx shadcn@latest search @tailark -q "stats"
~/.claude/bin/mercy-run npx shadcn@latest search owner/repo -q "login"
~/.claude/bin/mercy-run npx shadcn@latest search                          # all configured registries
~/.claude/bin/mercy-run npx shadcn@latest search @shadcn -q "menu" -t ui  # filter by item type

# Get component docs and example URLs.
~/.claude/bin/mercy-run npx shadcn@latest docs button dialog select

# View registry item details (for items not yet installed).
~/.claude/bin/mercy-run npx shadcn@latest view @shadcn/button
~/.claude/bin/mercy-run npx shadcn@latest view owner/repo/item
```

**Named presets:** `nova`, `vega`, `maia`, `lyra`, `mira`, `luma`, `rhea`, `sera`
**Bases:** `base` (Base UI, the default), `radix`, `aria` (React Aria) and `ui-sdk` (UI SDK, beta)
**Templates:** `next`, `vite`, `start`, `react-router`, `astro` (all support `--monorepo`) and `laravel` (not supported for monorepo)
**Preset codes:** Version-prefixed base62 strings (e.g. `a2r6bw` or `b0`), from [ui.shadcn.com](https://ui.shadcn.com).
