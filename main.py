"""Command-line entry point for the GOV.UK guidance agent."""

import argparse
import json
import sys
from pathlib import Path
from time import monotonic
from uuid import uuid4

from govuk_agent.agent import run_agent
from govuk_agent.config import load_settings
from govuk_agent.evaluation import run_evaluation


def main() -> int:
    """Run a single question, prompt interactively, or evaluate saved cases."""
    # A missing question selects interactive mode. An explicitly supplied
    # question must contain text so a blank shell argument gets a clear error.
    parser = argparse.ArgumentParser(description="Ask a question about GOV.UK guidance.")
    parser.add_argument("question", nargs="?", help="Leave blank for interactive mode.")
    # An optional path lets a reviewer override the default evaluation dataset.
    parser.add_argument(
        "--eval", nargs="?", const=Path("evals/cases.json"), type=Path,
        metavar="CASES", help="Run saved evaluation cases (default: evals/cases.json).",
    )
    args = parser.parse_args()
    if args.eval is not None and args.question is not None:
        parser.error("choose either a question or --eval")
    if args.question is not None and not args.question.strip():
        parser.error("question must contain non-whitespace text")

    # Import dependencies after parsing so --help works before installation.
    try:
        import requests
        from dotenv import load_dotenv
        from openai import OpenAI
    except ImportError:
        print("Install the dependencies with python -m pip install -e .", file=sys.stderr)
        return 1

    # Environment variables take precedence over values in the local .env file.
    load_dotenv(".env", override=False)
    try:
        settings = load_settings()
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1

    try:
        # Keep separate clients for model requests and public GOV.UK requests.
        # The context managers close both clients when the CLI exits.
        with OpenAI(api_key=settings.api_key, base_url=settings.base_url) as client:
            with requests.Session() as session:
                if args.eval is not None:
                    try:
                        results = run_evaluation(
                            args.eval, client=client, model=settings.model, session=session,
                        )
                    except (ValueError, KeyError, TypeError) as error:
                        print(f"Could not run the evaluation: {error}", file=sys.stderr)
                        return 1

                    # Keep stdout as JSON so it can be saved or read by tools.
                    # Exit status reflects automated checks and completion only.
                    print(json.dumps({"model": settings.model, "results": results}, indent=2))
                    passed = results and all(
                        result["stopped"] == "completed"
                        and result["expected_source_cited"]
                        and result["all_citations_retrieved"]
                        for result in results
                    )
                    return 0 if passed else 1

                print(f"Model: {settings.model} | audit log: {settings.audit_log}")
                # Group audit events from this invocation under one ID.
                session_id = str(uuid4())
                while True:
                    # Share clients and the audit session ID across questions.
                    # Each question starts a fresh API conversation in run_agent.
                    question = args.question
                    if question is None:
                        question = input("\nQuestion (blank to exit): ").strip()
                        if not question:
                            return 0

                    start = monotonic()
                    # The agent handles tool calls, note approval, and audit
                    # events. The CLI supplies the clients and local paths.
                    result = run_agent(
                        question, client=client, model=settings.model, session=session,
                        notes_dir=settings.notes_dir, log_path=settings.audit_log,
                        session_id=session_id,
                    )
                    elapsed = monotonic() - start

                    # Send the answer to stdout and any missing-answer message
                    # to stderr. Always show the run summary for diagnostics.
                    if result["answer"]:
                        print(f"\n{result['answer']}")
                    else:
                        print("\nThe agent did not return an answer.", file=sys.stderr)
                    print(
                        f"\n-- {result['tool_calls']} tool call(s), "
                        f"{result['input_tokens']} in / {result['output_tokens']} out tokens, "
                        f"{elapsed:.1f}s, stopped: {result['stopped']}"
                    )
                    if args.question is not None:
                        # Scripts can inspect the exit status after a one-shot run.
                        return 0 if result["stopped"] == "completed" else 1
    except EOFError:
        return 0
    except KeyboardInterrupt:
        return 130
    except OSError as error:
        print(f"Could not access a local resource: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
