# PolyLingual - recruiter demo and evidence

## Public demo

[Open the live HTTPS dashboard](https://d15fb7gio4xmdn.cloudfront.net). The deployed portfolio instance is rate-limited and uses demo knowledge only. It deliberately routes uncertain or unavailable-model cases to human review instead of inventing an answer.

## Two-minute walkthrough

1. Open the dashboard and point out the operational overview: persisted cases, auto-resolution rate, confidence, and latency.
2. Submit the included English delivery ticket. Show the retrieved shipping policy, grounded response, confidence gate, trace ID, and routing decision.
3. Switch to French and repeat. The agent changes both the interface and response language while retrieving the French delivery policy first.
4. Refresh the page. The recent-case ledger and KPI totals remain because ticket records are stored in PostgreSQL, not browser state.
5. Open `/docs` to show the typed FastAPI API surface, then show `docker compose ps`, Prometheus, and Grafana as deployment/observability evidence.

## Technical claims you can support

- Next.js + TypeScript static operations dashboard with a bilingual FR/EN case workflow.
- FastAPI, PostgreSQL, pgvector, LangChain, NVIDIA NIM GLM 5.2, structured function calling, and confidence-gated routing.
- Hybrid retrieval: vector similarity plus lexical policy matching to avoid weak evidence ranking in the credential-free embedding fallback.
- Docker Compose local environment, GitHub Actions validation, and Terraform for a CloudFront + S3 + ECS + RDS deployment.
- Signed Slack, Zendesk, and email webhook adapters. The adapters and signature checks are unit tested; only claim a live integration after configuring and testing the relevant external account.

## Claims not to make yet

- Do not claim a specific real-world auto-resolution rate from the sample tickets.
- Do not claim real Slack, Zendesk, or email delivery until their production credentials and callbacks are configured.
- Do not call the NVIDIA API trial a guaranteed production SLA. The public demo enforces a timeout and rate limit; a paid or self-hosted inference option is appropriate for real customer traffic.

## Local validation record

Run the following before recording a demo or pushing a release:

```text
docker compose up --build
docker compose exec backend pytest -q -p no:cacheprovider
docker compose exec backend ruff check app tests
cd frontend && npm run build
cd infra/terraform && terraform fmt -check && terraform validate
```

## Public release verification

- CloudFront HTTPS dashboard and API route returned HTTP 200.
- A production delivery-ticket test returned a cited, 90% confidence auto-resolution and persisted the case in PostgreSQL.
- The operations endpoint reported the stored case, language breakdown, latency, confidence, and zero estimated NVIDIA prototype cost.
- Terraform formatting and validation passed after the production release.
