---
name: motion-dev
description: "The owner's two animation libraries for the web: Motion (motion.dev, formerly Framer Motion) for React, and anime.js, which he also calls animate.js, for SVG, standalone timelines and pages without React. Use when adding or fixing an animation or transition, or to decide which engine it needs."
---
# Motion on a page

| What moves | Engine |
|---|---|
| Hover, focus, a simple entrance | plain CSS |
| React components: enter and exit, layout, shared elements, gestures, values that follow the scroll position | Motion |
| SVG that draws itself, morphs or follows a path; a timeline that stands alone; a page without React | anime.js |
| A whole scroll-driven page | `nateherk-design:scroll-craft` |

These two do different jobs, so a project may have both. A third library is not added: GSAP is for a project that already has it, or when
he names it (`gsap-react`, `gsap-scrolltrigger`).

## Motion for React

Package `motion`, import from `motion/react`. Older apps of his import `framer-motion` 12, which has the same API: follow what the
project has and do not add the second package. Exact API: context7 `/websites/motion_dev`.

```jsx
import { motion, AnimatePresence, stagger, useScroll, useTransform, useReducedMotion } from "motion/react";

<AnimatePresence>{open && <motion.div key="panel" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />}</AnimatePresence>

<motion.div layout />                    // size and position changes
<motion.div layoutId="card" />           // the same element in two places

const list = { show: { transition: { delayChildren: stagger(0.05) } } };   // staggerChildren is deprecated
const item = { hidden: { opacity: 0, y: 12 }, show: { opacity: 1, y: 0 } };
<motion.ul variants={list} initial="hidden" animate="show"><motion.li variants={item} /></motion.ul>
```

- `AnimatePresence` needs direct children with a stable `key`, and must stay mounted itself; otherwise nothing leaves.
- Exiting children are inert from version 15: a click on a closing panel does nothing.
- Use `layout` for size and position. Animating `width`, `height`, `top` or `margin` makes the page lay out on every frame.
- `<MotionConfig reducedMotion="user">` at the root covers most of `prefers-reduced-motion`; `useReducedMotion()` for the rest.
- A second click in the middle of an animation should turn it round: drive it with `animate` props or variants, not with a one-shot
  sequence.
- Do not add `whileInView` to content above the fold: it starts invisible, and a slow phone shows an empty page.

## anime.js

Package `animejs`; versions 4 and 5 share what stands here. Exact API: context7 `/websites/animejs`.

```js
import { animate, createScope, createTimeline, stagger, svg } from "animejs";

animate(svg.createDrawable(".line"), { draw: ["0 0", "0 1"], duration: 1200, ease: "inOut(3)" });   // a line draws itself
animate("#from", { d: svg.morphTo("#to"), duration: 500 });                                          // on a polygon: points, not d
animate(".car", { ...svg.createMotionPath("#road"), duration: 5000, ease: "linear" });               // follows a path

createTimeline({ defaults: { ease: "out(3)" } })
  .add(".title", { y: [20, 0], opacity: [0, 1] })
  .add(".card", { y: [20, 0], opacity: [0, 1], delay: stagger(60) }, "-=150");                        // starts 150 ms before the end

useEffect(() => {                                                                                     // inside React
  const scope = createScope({ root, mediaQueries: { calm: "(prefers-reduced-motion: reduce)" } })
    .add((self) => { if (!self.matches.calm) animate(".logo", { rotate: 360 }); });
  return () => scope.revert();
}, []);
```

- It is `ease`, not `easing`, with names such as `"out(3)"`, `"inOutQuad"` or `"linear"`. The version 3 form, `import anime` and
  `anime({ ... })`, is gone.
- In React everything goes into one scope with the component's `ref` as `root`, and `revert()` on unmount; otherwise it runs twice in
  development and leaks after navigation.
- `spring({ bounce, duration })` as `ease` decides the length by itself: the `duration` of the animation no longer counts.
- Something to drag outside React: `createDraggable`. Motion that follows the scroll position there: `autoplay: onScroll({ ... })`.

## Starting values

Good defaults, open to the brief and the design: hover and press 100 to 150 ms, panels and dialogs 200 to 300 ms, a hero up to 600 ms;
ease out for what enters; a bouncy spring for what a finger released. Put durations and easings into the design tokens. One movement
that explains what changed is worth more than many that decorate. Every animation has a still version for reduced motion.
