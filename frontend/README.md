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

## Backend

The app needs the FastAPI backend, which its own README explains how to start. The app looks for it at
`http://localhost:8000/api/v1`. Set `NEXT_PUBLIC_API_URL` for another address, with `/api/v1` and
without a slash at the end. It is read when the app is built, so build again after a change.

The backend must know this app too. In its `.env`:

- `TRUSAMPLE_CORS_ORIGINS=["http://localhost:3000"]` lets the app call it.
- `TRUSAMPLE_FRONTEND_URL` is the address of this app, which the links in its emails open.
- `TRUSAMPLE_EMAIL_MODE=log` writes the emails to its log, to sign up on your own computer. It needs
  `TRUSAMPLE_ENVIRONMENT=development`. The backend's README explains how to send real ones.

Open the app at `localhost`, not `127.0.0.1`. When hosted, serve both on the same main domain, such as
`app.example.org` and `api.example.org`. Otherwise browsers do not send the session.

## Demo

`/demo` opens the same app with sample data: invented projects, files, findings, AI explanations and
reports. It has storage of its own, which is removed when you exit, and works without the backend.
Validation works on its sample datasets only.

## Structure

```text
src/
  app/          Routes: page.tsx is the landing page, (app) holds the product, (auth) the account screens
  assets/       Logo files, cropped from the original without other changes
  components/   shared/ holds the design system; other folders follow the product areas
  hooks/        Data loading, form submission, URL filters, stored preferences
  navigation/   Route builders and sidebar items
  services/     Contracts, errors, the backend in api/, and Demo Mode in demo/ and mock/
  types/        Domain types
  utils/        Formatting, labels, class names
```

Design tokens are in `src/app/globals.css`. Backend requirements and decisions are in
[docs/backend-integration.md](docs/backend-integration.md).
