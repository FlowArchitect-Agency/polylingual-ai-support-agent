# PolyLingual Support Dashboard

Next.js 14, TypeScript, Tailwind CSS, and reusable shadcn-style UI primitives for the PolyLingual support-agent demo.

## Local development

```bash
npm ci
npm run dev
```

Set `NEXT_PUBLIC_API_BASE_URL` in `.env.local` if the FastAPI service is not running on `http://localhost:8000/api/v1`.

## Validation

```bash
npm run lint
npm run build
```
