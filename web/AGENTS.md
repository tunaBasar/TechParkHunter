Expo web app, desktop only. The local launcher opens it in a Chrome/Edge/Chromium desktop app window, served by the loopback backend. There is no Android or iOS build.

## Expo has changed, check the docs

Expo ships breaking changes every SDK release. Before touching an Expo or React Native API, read the `expo` major in `package.json` and fetch `https://docs.expo.dev/versions/v<major>.0.0/`. For anything else start from https://docs.expo.dev/llms.txt.

## Local runtime

- `make install-local` builds `web/dist`; `make run-local` starts the local backend and app window. Run these from the repository root.
- The backend serves the exported app on the same origin. Use the running origin, not a hardcoded backend port or remote address. Default port 8765 can change when occupied.
- Local use has no registration, invite, login or remote OAuth connector. Claude Desktop uses local stdio MCP configured through the app. Preserve the user approval step before changing its configuration.
- Development uses `npx expo start --web` with the local backend. Do not restore a remote-server requirement in UI text or connection setup.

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

The export is green only when `routes-ok` prints. A bundle without the `"./_layout.tsx"` marker has an empty router and serves a blank page. Verify this marker for local exports too. Delete `dist/` afterwards.
