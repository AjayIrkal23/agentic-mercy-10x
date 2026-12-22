---
name: design-sources
description: "Where good material for a design is and how to fetch it: real sites and objects to look at, open fonts by script, colour from a photo or from print, component registries, shaders, 3D examples. Use when a new page or screen needs a direction of its own, a typeface, a palette or a ready animated block."
---

# Design sources

Material, not rules. Use what serves the brief and ignore the rest. The brief and the client's brand come first.

## Look before you design (new surfaces)

Pick three to five references, at least two of them not websites: a place, object, sign, book, tool or uniform from the
subject's own world. Save each picture to the scratch folder and open it with Read. Note one relationship to borrow from each
(scale, spacing, material, order), never the whole look. Then close them.

- The client's own photos, shopfront, vehicles, drawings and old print come first.
- Sites: land-book.com, lapa.ninja, minimal.gallery, awwwards.com/websites, navbar.gallery
- Motion and app detail: 60fps.design. Type in use: fontsinuse.com. Objects: rijksmuseum.nl/en/collection
- The page source holds the image links; read it with `curl` or lightpanda, one page at a time, and stop on a 403 or 429
  (siteinspire.com and behance.net refuse). These pictures are for looking, not for shipping.

## Type

`https://api.fontsource.org/v1/fonts` lists about 2,400 open families; filter by `subsets`, `category` and `variable`. Install
with npm: `@fontsource-variable/<id>` or `@fontsource/<id>`. For Kannada, Hindi, Tamil or Telugu filter by script first: only 11
to 65 families have them. Set the real headline in four to six faces, render once, then choose.

## Colour

- From the subject: `magick photo.jpg -resize 200x -colors 6 -unique-colors txt:-` (without ImageMagick: `sharp` or ffmpeg's
  `palettegen`).
- From print: `colors.json` in `mattdesl/dictionary-of-colour-combinations`, 348 combinations, MIT.

## Components and motion for React

`npx shadcn@latest search @<registry> -q "<need>"`, then `view` before `add`. The directory lists 673 registries. Good first
ones: @react-bits, @magicui, @animate-ui, @cult-ui, @aceternity, @illos; backgrounds: @shaderscn, @hazeglow. What you take is
restyled to the project's tokens, otherwise it looks borrowed.

KokonutUI is only for when the user names it: `npx shadcn@latest add @kokonutui/<component>`, on Tailwind 4, many blocks with
Motion; docs in context7 `/websites/kokonutui`. Its gradients and second palette give way to the project's tokens.

Scroll: CSS scroll timelines or Motion's `useScroll`, `nateherk-design:scroll-craft` for a whole scroll-driven page. Which engine
moves what: `motion-dev`.

## Shaders and 3D

`@paper-design/shaders-react` with an exact version: about 30 canvas shaders, Apache 2.0. `threejs.org/examples` for technique,
618 examples with source. A finished 3D file: Higgsfield `generate_3d`.

## Making it

Pictures, 3D and sound: Higgsfield. Film takes: OpenArt where the project says so. Video from HTML: the `video` skill.
