"""Regressions for bounded local context-compression ownership."""

from unittest.mock import patch

import agent.auxiliary_client as aux


def test_configured_compression_timeout_is_not_silently_raised():
    """A 30-second operator deadline must not become the old 300-second floor."""
    with patch.object(aux, "_get_task_timeout", return_value=30.0):
        assert aux._effective_aux_timeout("compression", None) == 30.0


def test_explicit_compression_timeout_remains_authoritative():
    with patch.object(aux, "_get_task_timeout", return_value=180.0):
        assert aux._effective_aux_timeout("compression", 12.0) == 12.0