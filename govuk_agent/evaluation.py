"""Run guidance evaluation cases and check their citation URLs."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from .agent import run_agent


def run_evaluation(cases_path: Path, *, client, model: str, session) -> list[dict]:
    """Run the cases and return citation checks, answers, and usage metrics."""
    # Load the dataset once. Keep the output in the same order as the cases.
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    results = []
    # Evaluation logs are temporary. The result rows retain the retrieved URLs
    # and metrics needed for comparison after the files are removed.
    with TemporaryDirectory(prefix="govuk-eval-") as tmp:
        directory = Path(tmp)
        for index, case in enumerate(cases):
            # A separate audit file keeps retrievals from other cases out of
            # the citation check, even if the same question is repeated.
            log_path = directory / f"case-{index}.jsonl"
            start = monotonic()
            # Exercise the same agent as the CLI. Deny note writes so a case
            # can run unattended even if the model requests a side effect.
            result = run_agent(
                case["question"], client=client, model=model, session=session,
                notes_dir=directory / "notes", log_path=log_path,
                session_id=str(uuid4()),
                approve=lambda *_: False,
            )
            # Measure the agent run itself, before parsing the log or scoring.
            elapsed = monotonic() - start

            # Successful retrieval events contain the exact URLs supplied to
            # the model. Search candidates do not count as retrieved evidence.
            events = [
                json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()
            ]
            retrieved_urls = {
                event["details"]["url"] for event in events if event["event"] == "page_retrieved"
            }
            # Read citations from the Sources section so a URL mentioned only
            # in the answer body does not satisfy the citation requirement.
            source_sections = re.split(r"(?im)^\s*Sources:\s*", result["answer"], maxsplit=1)
            source_text = source_sections[1] if len(source_sections) == 2 else ""
            # Accept bare URLs and Markdown link targets. Use a set because a
            # source listed twice represents the same retrieved page.
            cited_urls = {
                url.rstrip(".,;") for url in re.findall(r"https?://[^\s<>()\[\]]+", source_text)
            }

            # Citation matching is automatic. The answer and full rubric are
            # returned for a reviewer to check factual accuracy and support.
            # A missing Sources section fails both checks. The nonempty test
            # prevents an empty set from passing the retrieval comparison.
            results.append({
                "id": case["id"],
                "question": case["question"],
                "answer": result["answer"],
                "stopped": result["stopped"],
                "cited_urls": sorted(cited_urls),
                "retrieved_urls": sorted(retrieved_urls),
                "expected_source_cited": case["expected_source_url"] in cited_urls,
                "all_citations_retrieved": bool(cited_urls) and cited_urls <= retrieved_urls,
                "elapsed_seconds": elapsed,
                "input_tokens": result["input_tokens"],
                "output_tokens": result["output_tokens"],
                "pass_criteria": case["pass_criteria"],
            })
    return results
