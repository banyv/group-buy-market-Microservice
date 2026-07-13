# S Pay Agent

`s-pay-agent` is a read-only sidecar diagnosis service for the S Pay Mall and
group-buying microservices. A GPT/OpenAI-compatible model plans allowlisted queries,
reads their observations, and produces an evidence-backed diagnosis. A fine-tuned Qwen3
endpoint is optional and disabled by default.

```text
operator question with order_id
  -> GPT emits collect_order_path
  -> protected fixed workflow executes read-only order-chain queries
  -> evidence observations return to GPT
  -> GPT optionally selects an allowlisted supplemental tool or finishes
  -> evidence and safety guard
  -> structured DiagnosisResult
```

The first version cannot refund, close an order, retry a task, publish MQ, update
DCC, or execute arbitrary SQL.

## Configure

Copy the keys from `.env.example` into a local `.env` and provide:

- A `SELECT`-only account for the `s-pay-mall` database.
- A `SELECT`-only account for the `group_buy_market` database.
- A RabbitMQ Management API read-only account.
- Health URLs for both `group-buy-market` (`8091`) and `s-pay-mall` (`8080`).
- The UTC rollout time for the mall consumer-audit migration.
- A primary GPT/OpenAI-compatible API model.
- An optional future fine-tuned Qwen3 endpoint using the same API contract.
- A dedicated internal tool secret for protected `/internal/tools/*` POST calls.

Development mode permits missing dependencies and returns a partial diagnosis.
Production mode requires `S_PAY_AGENT_AUTH_SECRET`; authenticated requests should
also include `X-Operator-Id` for audit logs. Model-driven production additionally
requires `S_PAY_AGENT_INTERNAL_TOOL_SECRET`.

The model profiles are selected with:

```text
S_PAY_AGENT_MODEL_PRIMARY=api
S_PAY_AGENT_MODEL_FALLBACK=none
```

After a fine-tuned Qwen3 is served behind an OpenAI-compatible endpoint, configure
the `FINETUNED_LLM_*` values and switch to:

```text
S_PAY_AGENT_MODEL_PRIMARY=finetuned
S_PAY_AGENT_MODEL_FALLBACK=api
```

No workflow code change is required. If both models fail, `/diagnose` returns
`PARTIAL/MODEL_UNAVAILABLE` with any evidence already collected; it does not
silently use the legacy rule engine.

## Run

```bash
python -m pip install -e .
python -m s_pay_agent.run_service
```

The service listens on `http://127.0.0.1:8808` by default. The read-only
operations console is available at `/`, and OpenAPI documentation is available
at `/docs`.

The console calls `/diagnose`, `/ready`, and `/info` on the same origin. In
production, open **访问设置** and provide the configured Bearer token and an
operator id. The token stays in page memory; only the operator id is retained in
session storage.

The mall Vue application exposes the console at `/ops` through an isolated
iframe. It uses `VITE_AGENT_CONSOLE_URL` when configured and falls back to
`http://127.0.0.1:8808/` for local development. Configure
`S_PAY_AGENT_UI_FRAME_ANCESTORS` with the mall web origin before deployment.
Both applications must use HTTPS in production to avoid mixed-content blocking.

## Endpoints

- `GET /health`: process liveness only.
- `GET /`: read-only operations console.
- `GET /static/*`: packaged console assets.
- `GET /ready`: configured dependency status.
- `GET /info`: registered Agent metadata.
- `POST /diagnose`: structured `DiagnosisResult`.
- `POST /invoke`: backward-compatible text response.
- `POST /{agent_id}/invoke`: explicit Agent text response.

The eight `/internal/tools/*` endpoints are intentionally omitted from OpenAPI and
require their own internal secret. Models never receive these URLs or credentials.

## Real Order Path

When a request contains `order_id`, GPT must first emit the controlled
`collect_order_path` action. Only then does the Agent use allowlisted internal
read-only tools to collect the payment order, matching group-buy records, team,
notification tasks, matching mall consumer audit, RabbitMQ Management state, and
both Java health checks. The model receives this evidence before making its final
diagnosis. A sent notification is `CONFIRMED` only when its post-rollout audit is
`SUCCEEDED` and the mall order has reached the matching terminal state. Historical
orders remain `HISTORICAL_UNVERIFIED`; no SQL, write operation, or queue publish is
exposed to the model.

Use `S_PAY_AGENT_DIAGNOSIS_MODE=shadow` during rollout to return the model result
with an additional legacy-reference comparison. A mismatch is for manual review;
the Agent never performs a compensating action.

`GET /ready` reports the core mall payment schema and the optional-but-required-for-
closure `mall_notify_consume_audit` schema separately. It verifies configured database
connectivity and the exact columns needed by the read-only tools. It
probes RabbitMQ Management `/api/overview`, both allowlisted queues, both Java health
URLs, the post-migration audit timestamp, and the configured model profile. Give each
MySQL account `SELECT` permission only.

After the Agent, Java services, RabbitMQ Management API, and model endpoint are
running, perform an explicit real-order check:

```bash
python scripts/live_e2e.py --order-id YOUR_EXISTING_ORDER_ID
```

The command stops before diagnosis when `/ready` is degraded. For an opt-in Pytest
check, set `S_PAY_AGENT_RUN_LIVE_E2E=1` and `S_PAY_AGENT_E2E_ORDER_ID`; it is skipped
by default and is the only test that can call the configured model.

For final rollout acceptance, create three orders after the migration and run in
`S_PAY_AGENT_DIAGNOSIS_MODE=shadow`:

```bash
python scripts/verify_order_lifecycle.py \
  --completed-order-id POST_AUDIT_COMPLETED_ORDER \
  --refund-order-id POST_AUDIT_REFUND_ORDER \
  --pending-order-id POST_AUDIT_PENDING_OR_FAILED_ORDER \
  --require-shadow-match
```

This requires `ORDER_COMPLETED + CONFIRMED`, `REFUND_COMPLETED + CONFIRMED`, and a
non-confirmed pending or failed result respectively. The detailed deployment sequence
is in `docs/真实订单闭环上线验收.md`.

Example:

```bash
curl -X POST http://127.0.0.1:8808/diagnose \
  -H "Content-Type: application/json" \
  -H "X-Operator-Id: local-operator" \
  -d '{"order_id":"202607100001"}'
```

## Verify

```bash
python -m compileall src
python -m pytest
```

The legacy deterministic implementation and evidence limits are documented in
`docs/拼团交易智能运维Agent实现流程.md`.

The current GPT model-first workflow is documented in `讲解/讲解.md`. The older
`docs/Qwen3模型驱动运维Agent执行步骤.md` describes a previous proposal and is not the
runtime source of truth.
