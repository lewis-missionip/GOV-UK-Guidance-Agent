# ADR 0001: Use the Responses API with an explicit tool-calling loop

- **Status:** Accepted
- **Date:** 2026-12

## Context

The assistant needs to call tools (GOV.UK search and content retrieval, and one
write action) and return a grounded answer. Options considered:

1. Chat Completions API with function calling
2. Responses API with a hand-written loop
3. A framework (OpenAI Agents SDK, LangChain, etc.)

Government buyers will want to know exactly what the system does on every step:
what was sent to the model, which tools ran, with which arguments, and who approved
any action with side effects.

## Decision

Use the **Responses API** with a **small explicit loop** (`govuk_agent/agent.py`).

- The Responses API is OpenAI's current primary interface for tool use and is
  required for tool calling on the newest models.
- An explicit loop keeps every step visible, so it is easy to audit, test with a fake client
  and explain to a security reviewer.
- Each tool has a `requires_approval` flag; side-effecting tools are blocked unless a human approves.

## Consequences

- More code than a framework.
- Easy to swap in a gateway (e.g. LiteLLM) or a self-hosted open-weight model behind an
  OpenAI-compatible endpoint by changing the client's `base_url`.
- If the workflow grows (multiple agents, handoffs), revisit and consider the Agents SDK.
