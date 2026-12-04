# Deployment considerations for a public-sector setting

This demo uses only public GOV.UK content. A real departmental deployment would
need to answer the questions below before go-live.

## Data classification and residency
- What classification is the data the assistant will see (e.g. OFFICIAL, OFFICIAL-SENSITIVE)?
- Where does inference happen? Options range from a hosted API with regional data
  residency, through a private or sovereign cloud deployment, to fully on-premise
  open-weight models (e.g. gpt-oss) for air-gapped or higher-classification environments.
- Retention: confirm prompt and response retention settings with the provider, and align
  the audit log retention with the department's records policy.

## Identity and access
- Put the assistant behind the department's SSO (e.g. Entra ID or Keycloak via OIDC).
- Use role-based access for tools: read-only tools for everyone, side-effecting tools
  only for roles that need them, with human approval.
- Handle joiners, movers and leavers through existing identity processes, not app-local accounts.

## Model gateway
- Route all model traffic through a gateway (e.g. LiteLLM) to enforce the approved model list,
  budgets and rate limits, and to give one place for logging.
- The OpenAI SDK's `base_url` setting lets this code point at a gateway without changes.

## Observability and audit
- This repo writes a JSONL audit trail (`logs/audit.jsonl`) with every model call, tool call
  and approval decision, keyed by session id.
- In production, ship these events to the department's SIEM or observability stack (e.g. Elastic),
  and add tracing (e.g. Langfuse or OpenTelemetry) for latency and cost per request.

## Safety and guardrails
- Tools are allow-listed; the page fetcher only accepts GOV.UK hosts (no arbitrary URLs).
- Tool-call and turn limits stop runaway loops.
- Retrieved content is treated as data, not instructions (prompt-injection mitigation),
  and the system prompt forbids storing personal data.
- Evaluate before and after every prompt or model change (see the companion eval harness repo).

## Rollout
- Start with a small pilot group, measure answer quality (evals) and adoption (usage,
  task completion, user feedback), then expand.
- Document a handover pack: architecture, runbook, threat model, eval results and known limitations.
