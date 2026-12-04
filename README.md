# GOV.UK Guidance Agent

A small AI assistant for UK government guidance, built on the **OpenAI Responses API**
with function calling. It retrieves public GOV.UK pages and instructs the model to
base its answers and citations on those pages.

The demo shows how to retrieve sources, log session events, require human approval
for note writes, and limit the number of tool calls.

> Built with AI-assisted development (OpenAI Codex), with every change reviewed,
> tested and documented by me.

## What it does

Example output:

```
$ python main.py "How do I renew my passport?"
Model: gpt-6.2-sol | audit log: logs/audit.jsonl

You can renew your adult passport online ... 

Sources:
- https://www.gov.uk/renew-adult-passport

-- 2 tool call(s), 5120 in / 410 out tokens, 4.8s, stopped: completed
```

## How it works

```mermaid
flowchart LR
    U[User question] --> A[Agent loop]
    A -->|request + tool schemas| M[OpenAI Responses API]
    M -->|function_call| A
    A --> T1[search_govuk<br/>read-only]
    A --> T2[get_govuk_page<br/>read-only, GOV.UK hosts only]
    A --> H{Human approval?}
    H -->|yes| T3[save_note<br/>writes a file]
    T1 & T2 & T3 -->|function_call_output| A
    M -->|final answer + sources| U
    A -.audit events.-> L[(audit.jsonl)]
```

1. The question goes to the model with three tool definitions (JSON Schemas, `strict` mode).
2. When the model asks for a tool, the agent validates the arguments, checks approval
   if needed, runs the tool, and sends the result back as a `function_call_output`.
3. The loop gives the model up to eight turns and runs up to six tool calls.
   It disables tools on the last turn or once the tool budget is spent.
4. The audit log records model requests and outcomes, dispatched tool names, and
   approval decisions by session ID. Prompts, tool arguments, and note text are omitted.

## Guardrails

| Risk | Control |
|---|---|
| Model fetches arbitrary URLs | Both HTTP tools use fixed `www.gov.uk` endpoints with redirects disabled. The page fetcher validates paths. |
| Runaway tool loops | `MAX_TOOL_CALLS` limit, then the model is forced to answer (`tool_choice="none"`); hard cap on turns |
| Unapproved side effects | The dispatcher requires an interactive `y` and records the decision before writing a note. |
| Bad tool arguments / API errors | The dispatcher returns structured errors for invalid arguments and expected tool failures. The CLI reports a model API failure as `api_error`. |
| Hallucinated answers | The system prompt asks the model to use retrieved page text and cite its sources. |
| Prompt injection via page content | Retrieved text is treated as data; instruction in system prompt |
| No traceability | JSONL audit trail per session |

## Quick start

Clone the project and enter its directory:

```bash
git clone https://github.com/lewis-missionip/GOV-UK-Guidance-Agent.git
cd GOV-UK-Guidance-Agent
```

If you already cloned the project, open that directory and run `git pull --ff-only`
to get the latest changes.

Use Python 3.10 or newer. From the repository root, set up the environment for your shell.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

**macOS or Linux**

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env`, then run `python main.py "How do I check my State Pension age?"`
from the activated environment. With the PowerShell setup above, use
`.\.venv\Scripts\python.exe main.py "How do I check my State Pension age?"`.

Run `main.py` without a question for interactive mode. Each question starts a
fresh model conversation. To try note approval, enter a standalone request such
as “Save a note saying: Check my State Pension age.” Approved notes are written
to `notes/` by default. See [`.env.example`](.env.example) for model, gateway, and
output path settings.

## Tests

```bash
python -m pytest -q
```

With dependencies installed, tests run offline using fake API clients.
The [CI workflow](.github/workflows/ci.yml) is configured for Python 3.10 on
Linux and Python 3.12 on Windows. Four regression tests passed locally. The
HTML extraction test is pending a run with Beautiful Soup installed, and the
live API and hosted CI runs remain unverified.

## Releases

After CI passes for a push to `main`, Python Semantic Release uses Conventional
Commits to determine the next version. Use `fix:` for a patch, `feat:` for a
minor release, and `!` or a `BREAKING CHANGE:` footer for a major release.
A qualifying release updates `pyproject.toml` and `CHANGELOG.md`, creates a tag
such as `v0.2.0`, and publishes a GitHub release.

Release versioning uses Git tags as its history. To preserve `0.1.0` as the
starting version, tag the commit that introduced that version as `v0.1.0`
before enabling the release workflow.

## Project layout

```
govuk_agent/
  agent.py     # the tool-calling loop, guardrails, approval
  tools.py     # tool functions + JSON Schemas
  audit.py     # JSONL audit logger
  config.py    # settings from environment
main.py        # CLI
tests/         # offline unit tests
docs/
  adr/0001-use-responses-api-with-explicit-loop.md
  deployment-considerations.md   # sovereignty, identity, gateway, rollout
```

## Design decisions

See [`docs/adr`](docs/adr) and [`docs/deployment-considerations.md`](docs/deployment-considerations.md)
for how this would be taken into a real departmental environment (data residency,
on-premise and open-weight options, SSO, model gateway, observability, rollout).

## Measuring quality

Run the local evaluation cases with `python main.py --eval`. The command uses
the configured OpenAI model and live GOV.UK tools. To use a different dataset,
pass its path after `--eval`.

The JSON report includes answers, retrieved and cited URLs, elapsed time, and
token usage. Exit code `1` means a case failed to complete or failed its
automated citation checks. Review each answer against the case's
`pass_criteria` for factual accuracy and support.

The companion [`llm-eval-harness`](https://github.com/lewis-missionip/llm-eval-harness)
is intended to compare this agent with a no-tools baseline on accuracy, source
citation, latency, and cost.

## Known limitations

- Uses public GOV.UK Search and Content APIs. User questions are sent to the configured model API.
- The model produces the citations. Citation accuracy and support for individual claims need evaluation.
- Simple HTML-to-text conversion; complex tables may lose structure.
- Single-user CLI; a real deployment would add a web front end behind SSO.

