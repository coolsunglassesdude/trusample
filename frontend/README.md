# TruSample frontend

Next.js, TypeScript and Tailwind CSS. Requires Node.js 20.9 or later.

```bash
npm install
npm run dev
```

Open http://localhost:3000.

| Command | Purpose |
| --- | --- |
| `npm run dev` | Development server |
| `npm run build` | Production build |
| `npm start` | Serve the production build |
| `npm run lint` | ESLint |
| `npm run typecheck` | TypeScript |

## Sample data

The backend is not connected yet. All projects, files, findings, AI explanations and reports are invented sample data kept in
your browser. Use **Sample data** in the top bar to restore the samples, clear everything to see the
first-time experience, or make requests fail to check error states.

Validation works on the sample datasets only. CSV files you upload can be inspected and mapped, but
checking them needs the Python backend.

## Structure

```text
src/
  app/          Routes. Pages stay thin and render a screen component
  components/   shared/ holds the design system; other folders follow the product areas
  hooks/        Data loading, form submission, URL filters, stored preferences
  navigation/   Route builders and sidebar items
  services/     Contracts, errors and the simulated backend in mock/
  types/        Domain types
  utils/        Formatting, labels, class names
```

Design tokens are in `src/app/globals.css`. Backend requirements and open decisions are in
[docs/backend-integration.md](docs/backend-integration.md).
