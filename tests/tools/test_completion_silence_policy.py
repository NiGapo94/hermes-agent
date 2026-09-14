"""Every autonomous completion carries the same no-redundant-reply contract."""
import pytest
from tools.process_registry import format_process_notification

@pytest.mark.parametrize("event", [
    {"type": "completion", "session_id": "proc_test", "exit_code": 0, "output": "verified"},
    {"type": "completion", "session_id": "proc_test", "exit_code": 1, "output": "failure"},
    {"type": "async_delegation", "delegation_id": "test", "summary": "verified"},
    {"type": "async_delegation", "delegation_id": "test", "is_batch": True,
     "results": [{"task_index": 0, "status": "completed", "summary": "verified"}]},
])
def test_each_completion_supports_exact_silence(event):
    text = format_process_notification(event)
    assert isinstance(text, str)
    assert "NO_REPLY" in text
    assert "not a new user request" in text
    assert "new failure" in text
    assert event.get("output", "verified") in text

def test_watch_pattern_still_reaches_consumer():
    text = format_process_notification({"type": "watch_match", "session_id": "p", "pattern": "ready", "output": "ready"})
    assert isinstance(text, str)
    assert 'watch pattern "ready"' in text
