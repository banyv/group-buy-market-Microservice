# S Pay Agent

`s-pay-agent` is a sidecar Python Agent service for the S Pay Mall and group-buying
microservice project.

Current scope:

- Keep a lightweight FastAPI service skeleton.
- Keep one placeholder `order_ops_agent`.
- Do not call Java services, databases, Redis, or RabbitMQ yet.
- Document the implementation flow for the future group-buying operations Agent.

Planned role:

```text
operator chat
  -> s-pay-agent FastAPI service
  -> order_ops_agent
  -> tools
       -> Java HTTP APIs
       -> MySQL readonly queries
       -> Redis readonly queries
       -> RabbitMQ status queries
       -> project docs/source reading
```

## Quick Check

```bash
python -m compileall src
```

## Service Endpoints

- `GET /health`
- `GET /info`
- `POST /invoke`
- `POST /{agent_id}/invoke`

The current `order_ops_agent` is a placeholder. It explains the intended
diagnostic steps and does not perform real side effects.

