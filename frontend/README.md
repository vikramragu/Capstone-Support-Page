# Frontend

React, Vite, TypeScript, Tailwind CSS, Motion, Recharts and TanStack Query, deployed on Cloudflare Pages.

- `design/`: the Google Stitch export (HTML per screen and the design system). The app's look comes from it.
- `src/chat/`: Ask the Agent, the public chat.
- `src/staff/`: the staff area (sign-in, Weekly Pulse, Review Queue, Approvals, Sources, Flagged Facts, Explainers, FAQ, Gap Log, Evaluation).
- `src/components/ui.tsx`: shared components with the design's Tailwind classes.
- `src/lib/api.ts`: backend calls, the streamed chat, and the staff token (session storage).

```bash
npm install
npm run dev        # http://localhost:5173, backend at VITE_API_URL (default http://127.0.0.1:8000)
npm test
npm run build      # needs VITE_API_URL (edge case OP-05)
```

`public/_redirects` sends every path to `index.html`, so links such as `/staff/queue` work on Cloudflare Pages.
