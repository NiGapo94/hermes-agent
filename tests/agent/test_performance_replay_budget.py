"""Regression for upstream 562e6e4824: ciphertext is not prompt text."""
from copy import deepcopy
import pytest
from agent.model_metadata import estimate_messages_tokens_rough
from agent.context_compressor import _estimate_msg_budget_tokens

@pytest.mark.parametrize("kind", ["reasoning", "compaction"])
def test_ciphertext_length_does_not_inflate_local_budget(kind):
    small = {"role": "assistant", "content": "Keep the user's decision.",
             "codex_reasoning_items": [{"type": kind, "encrypted_content": "x"}]}
    large = deepcopy(small)
    large["codex_reasoning_items"][0]["encrypted_content"] = "x" * 100000
    original = deepcopy(large)
    assert estimate_messages_tokens_rough([small]) == estimate_messages_tokens_rough([large])
    assert _estimate_msg_budget_tokens(small) == _estimate_msg_budget_tokens(large)
    assert large == original

def test_plaintext_still_costs_tokens():
    short = {"role": "user", "content": "decision"}
    long = {"role": "user", "content": "decision " * 2000}
    assert estimate_messages_tokens_rough([long]) > estimate_messages_tokens_rough([short])
    assert _estimate_msg_budget_tokens(long) > _estimate_msg_budget_tokens(short)
