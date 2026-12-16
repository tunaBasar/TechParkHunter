Expo web app, desktop only. It runs in Chrome or Edge and installs as a PWA. There is no Android or iOS build.

## Expo has changed, check the docs

Expo ships breaking changes every SDK release. Before touching an Expo or React Native API, read the `expo` major in `package.json` and fetch `https://docs.expo.dev/versions/v<major>.0.0/`. For anything else start from https://docs.expo.dev/llms.txt.

## Rules

- Web only. Components render through `react-native-web`. Use packages that work on web, and use browser APIs (`window`, `fetch`, `Blob`, `navigator.clipboard`) directly where a web path is simpler.
- JS-only dependencies. Add packages with `npx expo install <package>`. Native modules, config plugins, `android/` and `ios/` directories, EAS builds and push notifications stay out. A leftover untracked `android/` directory is ignored, keep it out of commits.
- Routes live in `app/`: every file is a screen, `_layout.tsx` defines the navigator. Components, hooks and utils live in `src/`. Navigation through `expo-router`.
- Layout targets wide screens: sidebar in `src/ui/Sidebar.tsx`, tokens in `src/theme/tokens.ts`, shared primitives in `src/ui/index.tsx`. UI text is Turkish.

## Done check

```bash
npx tsc --noEmit
npx jest
npx expo export -p web --output-dir dist --clear
grep -lqF '"./_layout.tsx"' dist/_expo/static/js/web/entry-*.js && echo routes-ok
```

The export is green only when `routes-ok` prints. A bundle without the `"./_layout.tsx"` marker has an empty router and serves a blank page. `deploy/sync.sh` runs the same check and stops the release. Delete `dist/` afterwards.
