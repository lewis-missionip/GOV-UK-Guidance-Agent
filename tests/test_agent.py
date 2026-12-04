"""Offline regression checks for the Responses API loop."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from govuk_agent.agent import dispatch_tool_call, run_agent


def test_run_agent_enforces_tool_budget():
    """Verify that the agent skips excess tool calls and still returns an answer."""
    # Simulate a response with two tool calls when the agent has room for one.
    # Give each call a distinct ID so we can check which one ran.
    calls = [
        SimpleNamespace(
            type="function_call", name="search_govuk", call_id=call_id,
            arguments='{"query": "passport"}',
        )
        for call_id in ("call-1", "call-2")
    ]
    usage = SimpleNamespace(input_tokens=20, output_tokens=5)
    client = Mock()
    # The fake model requests tools on the first turn and answers on the second.
    client.responses.create.side_effect = [
        SimpleNamespace(id="r1", status="completed", usage=usage, output=calls),
        SimpleNamespace(
            id="r2", status="completed", usage=usage, output=[],
            output_text="I could not find enough guidance to answer.",
        ),
    ]
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        log_path = directory / "audit.jsonl"
        # Set the budget to one so the first call runs and the second is skipped.
        # Stub dispatch to avoid HTTP requests and isolate the loop's behavior.
        with (
            patch("govuk_agent.agent.MAX_TOOL_CALLS", 1),
            patch("govuk_agent.agent.dispatch_tool_call", return_value={"results": []}) as dispatch,
        ):
            result = run_agent(
                "How do I renew my passport?",
                client=client, model="fake-model", session=Mock(),
                notes_dir=directory / "notes", log_path=log_path, session_id="test-session",
            )
        # Confirm only one request reached dispatch, then read the real audit log.
        dispatch.assert_called_once()
        events = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]

    # Once the call budget is spent, the next model request must disable tools.
    first_request, final_request = [call.kwargs for call in client.responses.create.call_args_list]
    assert first_request["tool_choice"] == "auto"
    assert final_request["tool_choice"] == "none"

    # The API needs an output for each call ID. The first gets search results
    # and the skipped call gets an error explaining why it did not run.
    executed, skipped = final_request["input"][-2:]
    assert executed["call_id"] == "call-1"
    assert json.loads(executed["output"]) == {"results": []}
    assert skipped["call_id"] == "call-2"
    assert json.loads(skipped["output"]) == {"error": "Tool call budget exhausted."}

    # Count only the executed tool call and add token usage from both model turns.
    assert result == {
        "answer": "I could not find enough guidance to answer.",
        "stopped": "completed", "tool_calls": 1, "input_tokens": 40, "output_tokens": 10,
    }
    # Dispatch was stubbed, so this test checks audit entries from the loop.
    assert [event["event"] for event in events] == [
        "model_call", "model_response", "model_call", "model_response",
    ]


def test_save_note_requires_audited_approval():
    """Verify that a note is written only after approval is recorded."""
    text = "Renew your passport online."
    arguments = json.dumps({"text": text})
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        notes_dir = directory / "notes"
        log_path = directory / "audit.jsonl"
        options = {
            "session": Mock(), "notes_dir": notes_dir,
            "log_path": log_path, "session_id": "test-session",
        }

        # Simulate a denial and verify dispatch leaves the note directory untouched.
        denied = Mock(return_value=False)
        result = dispatch_tool_call("save_note", arguments, approve=denied, **options)
        denied.assert_called_once_with("save_note", {"text": text})
        assert result == {"error": "The user did not approve saving the note."}
        assert not notes_dir.exists()

        # An approval must be logged before the write. Simulate an audit
        # failure after the tool attempt has been recorded.
        approved = Mock(return_value=True)
        with patch("govuk_agent.agent.append_audit_event", side_effect=[None, OSError("disk full")]):
            try:
                dispatch_tool_call("save_note", arguments, approve=approved, **options)
            except OSError as error:
                assert str(error) == "disk full"
            else:
                raise AssertionError("Dispatch continued after the approval log failed.")
        assert not notes_dir.exists()

        # With a working audit log, the same approval creates exactly one note.
        result = dispatch_tool_call("save_note", arguments, approve=approved, **options)
        note = notes_dir / result["filename"]
        assert list(notes_dir.iterdir()) == [note]
        assert note.read_text(encoding="utf-8") == text

        # Both decisions appear under the same session. The note text stays
        # out of the audit log.
        raw_log = log_path.read_text(encoding="utf-8")
        assert text not in raw_log
        events = [json.loads(line) for line in raw_log.splitlines()]
        assert [event["event"] for event in events] == [
            "tool_call", "approval", "tool_call", "approval",
        ]
        assert all(event["session_id"] == "test-session" for event in events)
        assert events[1]["details"] == {"tool": "save_note", "approved": False}
        assert events[3]["details"] == {"tool": "save_note", "approved": True}
