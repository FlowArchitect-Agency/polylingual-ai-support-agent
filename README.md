# PolyLingual AI Support Agent

A production-oriented French/English support automation platform. It retrieves grounded answers from a pgvector knowledge base, uses NVIDIA NIM-hosted GLM 5.2 structured tool calling when credentials are supplied, and only auto-resolves tickets above a configurable confidence threshold.

## Live portfolio demo

Open the public dashboard at [PolyLingual AI Support Agent](https://d15fb7gio4xmdn.cloudfront.net). It is a rate-limited portfolio demo backed by CloudFront, ECS Fargate, PostgreSQL RDS, and NVIDIA NIM. Submit the included delivery question to inspect the cited answer, confidence-gated decision, trace ID, and persisted operations ledger.

## What it demonstrates

- **Bilingual customer support:** detects French or English, preserves the customer's language, and returns a resolution with sources, confidence, escalation decision, latency, and estimated model cost.
- **Code-first RAG:** FastAPI service, PostgreSQL + pgvector schema, and a transparent hybrid ranker that combines lexical policy matches with vector similarity.
- **Operational readiness:** Slack, Zendesk, and inbound email webhook adapters; Prometheus metrics; Grafana dashboard; Docker; GitHub Actions; Terraform for private S3 + CloudFront, ECS, and RDS.
- **Resilient public-demo path:** routine NVIDIA requests use one schema-validated model round trip, a 35-second ceiling with no hidden retry, thinking disabled by default, CloudFront origin verification, anonymous request limiting, and a grounded human-handoff response if the model is unavailable.

## Run the complete local demo

1. Copy `.env.example` to `.env` and leave `PROVIDER_MODE=mock` for a credential-free demo.
2. Run `docker compose up --build`.
3. Open `http://localhost:3000`, submit one of the prefilled tickets, and inspect the resolution decision.

The mock provider keeps the product demonstrable without inventing an LLM response. It uses the same retrieval, confidence, cost, connector, and API paths. Switch to `PROVIDER_MODE=nvidia`, set `NVIDIA_API_KEY`, and keep `NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1` to activate the NVIDIA NIM GLM 5.2 agent. `NVIDIA_ENABLE_THINKING=false` is the recommended setting for routine support tickets; turn it on only for complex agentic work. The Anthropic adapter remains available as an optional fallback.

## API surface

| Endpoint | Purpose |
| --- | --- |
| `POST /api/v1/tickets/resolve` | Resolve one French or English support ticket. |
| `POST /api/v1/knowledge/documents` | Add a knowledge-base article. |
| `GET /api/v1/metrics/overview` | Dashboard metrics including auto-resolution rate and cost. |
| `GET /api/v1/tickets/recent` | Persisted recent-case ledger for the operations dashboard. |
| `POST /api/v1/webhooks/slack` | Verify and receive Slack events. |
| `POST /api/v1/webhooks/zendesk` | Receive Zendesk ticket webhooks. |
| `POST /api/v1/webhooks/email` | Receive signed inbound-email webhooks. |
| `GET /metrics` | Prometheus scrape endpoint. |

## Deployment path

`infra/terraform` provisions a public HTTPS portfolio endpoint without requiring a custom domain: a private S3 static dashboard behind CloudFront, a CloudFront-only ALB origin, ECS Fargate, CloudWatch logs, Secrets Manager, and PostgreSQL RDS. The dashboard calls the API through the same HTTPS CloudFront origin. The first apply requires an AWS account, a region, a strong database password, the NVIDIA API key, and a pushed backend image URI. See `infra/terraform/terraform.tfvars.example`. The Terraform configuration generates a database password when `db_password` is left blank; free-tier AWS accounts use one day of RDS backup retention.

Build the static dashboard before applying Terraform so the `frontend/out` directory can be uploaded to the private bucket. Bootstrap ECR first, push the immutable API image, then run the full apply. The Terraform output `public_url` is the recruiter-facing HTTPS demo link.

Before connecting real customer data, set real webhook secrets, configure connector accounts, and replace the public demo warning with your organisation's privacy notice. The code rejects invalid signed webhooks; do not use the example secrets outside local development.

## Validation

```text
docker compose up --build
docker compose exec backend pytest
docker compose exec backend ruff check app tests
```

GitHub Actions reproduces the backend tests, frontend static build, and Terraform formatting/validation on every pull request. See [docs/RECRUITER_DEMO.md](docs/RECRUITER_DEMO.md) for a concise demo script and evidence checklist.
