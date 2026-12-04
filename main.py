"""Command-line entry point for the GOV.UK guidance agent."""

import argparse
import sys
from time import monotonic
from uuid import uuid4

from govuk_agent.agent import run_agent
from govuk_agent.config import load_settings


def main() -> int:
    """Run a single question or prompt for questions until the user exits."""
    # A missing question selects interactive mode. An explicitly supplied
    # question must contain text so a blank shell argument gets a clear error.
    parser = argparse.ArgumentParser(description="Ask a question about GOV.UK guidance.")
    parser.add_argument("question", nargs="?", help="Leave blank for interactive mode.")
    args = parser.parse_args()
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

    print(f"Model: {settings.model} | audit log: {settings.audit_log}")
    # Group all audit events from this invocation under one ID.
    session_id = str(uuid4())
    try:
        # Keep separate clients for model requests and public GOV.UK requests.
        # The context managers close both clients when the CLI exits.
        with OpenAI(api_key=settings.api_key, base_url=settings.base_url) as client:
            with requests.Session() as session:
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
