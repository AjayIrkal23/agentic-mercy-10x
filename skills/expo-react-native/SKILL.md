---
name: expo-react-native
description: "Expo and React Native facts: which web rules do not apply, Expo Router layout, permissions, secure storage, lists, native builds, checks without Metro. Use for an app with app.json or app.config and react-native in package.json. Not for a web app wrapped in a WebView."
---
# Expo and React Native

Read the app's own `CLAUDE.md` first; it wins.

## Web rules that do not apply

`rules/frontend.md` and the web skills load on every `.tsx`, mobile files included. In a React Native file:

- No `div`, `button`, `className`, CSS files, or Tailwind classes, unless the app uses NativeWind (look in `package.json`). Use `View`,
  `Text`, `Pressable`, `Image`, `FlatList` and `StyleSheet.create`.
- No `window`, `document`, `localStorage`, `IntersectionObserver`, `motion/react` or other browser packages.
- The look follows the app's theme module.

## Expo Router

- Routes are the files under `src/app/` (older apps: `app/`). `_layout.tsx` defines the navigator of its folder and is where auth
  gating belongs; `(group)` adds no URL segment; `[id].tsx` is read with `useLocalSearchParams()`.
- Navigate with `<Link href>` or `router.push()`. From SDK 56 most direct imports from `@react-navigation/*` no longer work with
  Expo Router.
- Screens stay thin: fetching in hooks or API modules, state in the store, presentation in `components/`.

## Traps

- Install with `npx expo install <pkg>`, so the version fits the SDK; a bare `npm i` breaks native builds.
- A change to a config plugin or `app.json` needs a new native build. A reload does not pick it up; say so.
- Auth tokens and secrets go to `expo-secure-store`, never AsyncStorage.
- Ask for a permission at the point of use and handle `denied` and `undetermined`. Android 13 and 14 split the media permissions:
  look at the declared permissions when something works on iOS only.
- Long lists use `FlatList` or `FlashList` with a stable `keyExtractor` and a memoised `renderItem`, never `ScrollView` plus `map`.
- Screens sit in the app's safe-area container; forms avoid the keyboard. Touchables carry `accessibilityRole` and
  `accessibilityLabel`.

## Before a store build

App id and bundle id, version and build number raised, icons and splash, permission texts, environment per profile in `eas.json`.

## Checking

He runs Metro, the emulator and the device. From the app root: `npx tsc --noEmit`, the app's lint script, and its test script in
one-shot mode if it has one. Name what still needs a device: permissions, camera, platform layout.
