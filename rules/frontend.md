---
paths:
  - "**/*.{tsx,jsx,vue,svelte,astro,html}"
  - "**/src/{api,apis,components,features,hooks,pages,redux,store}/**/*.ts"
  - "**/*.{css,scss}"
  - "**/tailwind.config.*"
  - "**/components.json"
---
# Frontend (loads on FE files)

**React Native / Expo files** (an app with `app.json`/`app.config.*` and `react-native` in
its `package.json`) also match these globs, but the DOM, CSS, Tailwind, `motion/react`
and Higgsfield-web-asset rules below do not apply there: use `expo-react-native` and the
app's own `CLAUDE.md`.

**Baseline skills:** `frontend-standards-always-follow` + `frontend-structure-standards`
first; then the ones the change needs (`react-hooks-patterns`, `frontend-response-handling`,
`frontend-server-data-patterns`, `tailwind-design-system`, `webapp-testing`). No client-side
filtering of server data; the API layer parses envelopes → typed data; types live in
`src/types/<domain>/`.

**Look and feel:** the brief and my own words come first, then the project's design system or the
client's brand, then `frontend-design:frontend-design`. A screen inside an existing product matches
its approved siblings. What I send back most often on screens of my apps, with the sizes I accepted,
is in `app-screens`. A new surface starts from three different directions and one is chosen; the
other design skills are tools for when they are asked for. Whoever hands design work on passes facts,
audience, brand and limits, and leaves palette, type, layout and motif open unless I or the client
fixed them.

**Always holds:** keyboard access and visible focus, text contrast 4.5:1 or better, reduced motion
respected, works at 390, 768 and 1440 px, colours and fonts as tokens, real copy, no emoji as icons.
Linters run once a design exists; a style finding never overrules the chosen direction.

**Motion:** React UI → Motion (`motion/react`); SVG, standalone timelines and pages without React →
anime.js, which I also call animate.js; CSS alone for hover, focus and simple entrances. How:
`motion-dev`. GSAP only in a project that already has it, or when I name it.
**Scroll-driven, pinned or parallax pages:** `nateherk-design:scroll-craft` first; it owns the scroll
timeline and page grammar. Its kie.ai asset path needs my OK each time.

**Assets are generated, never placeholders:** no grey boxes, gradient stand-ins, stock links or
lorem-image services. Higgsfield is the default engine (the claude.ai connector; the `higgsfield` CLI
when the connector is logged out or has no credits). OpenArt is the second engine where the project's
memory or `CLAUDE.md` says so. Let the service choose the model (`auto`) unless I name one or the job
has a special need; `models_explore` lists the current ones. Look at the balance once before a batch,
and tell me the expected credits before a large one. If a login is missing, ask once and report the
assets as pending. Upload local photos and videos yourself: `media_upload`, `curl` PUT to the address
it returns, `media_confirm`. The upload widget shows nothing in a terminal.

**3D:** a GLB asset → Higgsfield `generate_3d`; a procedural Three.js model coded from a reference
image → `img2threejs`; consuming a GLB in React → `threejs-r3f`.

**PWA (every new app and website, standing order 2026-10-25).** Apps, phone apps,
marketing and plain content sites all ship as installable PWAs from the first commit.
Libraries, CLIs, APIs and browser extensions are out of scope. The bar:
- Manifest: `id`, `name`, `short_name`, `start_url`, `scope`, `display: standalone`,
  `theme_color`, `background_color`; PNG icons 192 + 512 (`any` and `maskable`), 180 px
  `apple-touch-icon`, `apple-mobile-web-app-*` tags, iOS launch images.
- Service worker in prompt mode (Vite: `vite-plugin-pwa` injectManifest + Workbox; other
  stacks: their maintained PWA plugin or a hand-written worker). App: precache the shell,
  answer navigations from `index.html`, never cache `/api`. Content site: network-first
  pages with an offline page, so readers never get a stale page.
- Update: a big, visible "New version ready" banner with Reload that reloads on
  `controllerchange` (vite-plugin-pwa's `onNeedReload` misses a first-visit tab); check
  hourly and when the tab comes back. Install: a button from `beforeinstallprompt`, the
  Share › Add to Home Screen hint on iOS. Offline: a notice, never a blank screen.
- Phone fit: `viewport-fit=cover`, safe-area insets on fixed bars, `100dvh` (not `100vh`),
  `theme-color` that follows the theme.
- Hosting: HTTPS; `sw.js`, `index.html` and the manifest `no-cache`; hashed assets immutable.
- Done = a post-build check (manifest, icons, worker, precache list) and a live check that
  the worker controls the page and the app is installable.

**Checking the result:** look at the app I already have open (playwright, or reticle where the app has
it), or at the build shown from its folder, which needs no server (how: `ui-floor-check`). If neither
works, build, lint and test, and say that it was not seen rendered.
