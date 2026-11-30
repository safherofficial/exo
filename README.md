# EXO — The Sanctum

A browser-based third-person exploration prototype built with Three.js.

## Visual direction

The reference is the refined pixel aesthetic described by Danieljan Design: pixel-based, but with more finish and dimensional lighting. The scene translates that direction into a candlelit sanctum with deep blue shadows, restrained amber light, readable architectural silhouettes, soft atmospheric depth and a deliberately controlled pixel pass.

Reference: https://x.com/danjan_design/status/2126826472409071720

## Controls

- **WASD / Arrow keys:** walk
- **Shift:** run
- **Mouse drag:** orbit the gameplay camera
- **Mouse wheel:** zoom
- **Touch:** on-screen movement pad on small screens

## Development

Requires a current Node.js LTS release.

```bash
npm install
npm run dev
```

Production build:

```bash
npm run build
npm run preview
```

The playable character is loaded from `assets/nightdude-rigged.glb`. Its IDLE, WALK and RUN clips are cross-faded through Three.js `AnimationMixer`.

## Technical notes

- Three.js WebGL renderer with a low-resolution pixelated render pass and restrained bloom.
- Smooth third-person follow camera with user orbit and zoom.
- Delta-time movement, collision circles and world bounds.
- Static architecture and repeated props are created procedurally; no external environment assets or database are required.
- The model remains a skinned GLB; the visual treatment is applied at runtime rather than destructively altering the source asset.

## GitHub Pages test environment

The project is published to GitHub Pages for browser testing while development is in progress.

- **Test URL:** https://safherofficial.github.io/exo/
- **Deployment source:** the `main` branch, built with Vite and deployed by GitHub Actions.
- **Automatic updates:** pushes to game source, the character asset, or build configuration trigger a new Pages deployment.
- **Production hosting:** Vercel is intentionally deferred until the game is finished.

The Vite build uses a relative asset base (`./`) so scripts, styles and the rigged GLB resolve correctly under the repository subpath.

### One-time repository setting

In **Settings → Pages → Build and deployment**, set **Source** to **GitHub Actions**. The workflow at `.github/workflows/pages.yml` then builds and publishes the game automatically. Check the **Actions** tab for build and deployment status.
