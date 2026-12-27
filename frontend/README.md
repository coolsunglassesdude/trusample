# TruSample frontend

Next.js, TypeScript and Tailwind CSS. Requires Node.js 20.9 or later.

```bash
npm install
npm run dev
```

Open http://localhost:3000 for the landing page, or http://localhost:3000/dashboard for the app.

| Command | Purpose |
| --- | --- |
| `npm run dev` | Development server |
| `npm run build` | Production build |
| `npm start` | Serve the production build |
| `npm run lint` | ESLint |
| `npm run typecheck` | TypeScript |

## Landing page

`/` shows the landing page from `src/components/landing/`. The picture in the hero copies values from
the sample dataset "Grain Yield by Plot" v2. Its motion is in `landing.css`; the page is complete
without scripts and with reduced motion.

## App and demo data

The backend is not connected yet. The app starts empty and keeps what you add in your browser. To
start over, clear the site data in the browser.

`/demo` opens the same app with sample data: invented projects, files, findings, AI explanations and
reports. It has storage of its own, which is removed when you exit.

Validation works on the sample datasets in the demo only. CSV files you upload can be inspected and
mapped, but checking them needs the Python backend.

## Accounts

`/sign-in`, `/sign-up`, `/forgot-password` and `/verify-email` are screens only. Authentication is
not operational: no request succeeds and nothing typed there is saved or sent. The app itself opens
without signing in.

## Structure

```text
src/
  app/          Routes: page.tsx is the landing page, (app) holds the product, (auth) the account screens
  assets/       Logo files, cropped from the original without other changes
  components/   shared/ holds the design system; other folders follow the product areas
  hooks/        Data loading, form submission, URL filters, stored preferences
  navigation/   Route builders and sidebar items
  services/     Contracts, errors, the simulated backend in mock/ and Demo Mode in demo/
  types/        Domain types
  utils/        Formatting, labels, class names
```

Design tokens are in `src/app/globals.css`. Backend requirements and open decisions are in
[docs/backend-integration.md](docs/backend-integration.md).
