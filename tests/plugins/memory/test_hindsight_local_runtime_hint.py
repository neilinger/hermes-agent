"""Actionable message when the lightweight embedded runtime is missing."""

import importlib.metadata
import sys
from types import SimpleNamespace

import plugins.memory.hindsight as hs
from plugins.memory.hindsight import HindsightMemoryProvider, _local_runtime_hint
from plugins.memory.hindsight.embedded import _check_local_runtime


def test_hint_for_missing_hindsight_client():
    hint = _local_runtime_hint("No module named 'hindsight_client'")
    assert "hindsight-client + hindsight-embed" in hint
    assert "hermes memory setup" in hint
    assert sys.executable in hint


def test_hint_for_missing_hindsight_embed():
    hint = _local_runtime_hint("No module named 'hindsight_embed.daemon_embed_manager'")
    assert "hindsight-client + hindsight-embed" in hint


def test_hint_for_unsupported_hindsight_embed_version():
    hint = _local_runtime_hint("hindsight-embed 0.8.0 is outside supported range")
    assert "hindsight-client + hindsight-embed" in hint


def test_runtime_probe_checks_production_symbol_and_supported_versions(monkeypatch):
    modules = {
        "hindsight_client": SimpleNamespace(Hindsight=object),
        "hindsight_embed": SimpleNamespace(get_embed_manager=lambda: object()),
    }
    monkeypatch.setattr(
        "plugins.memory.hindsight.embedded.importlib.import_module",
        lambda name: modules[name],
    )
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "0.9.2")

    assert _check_local_runtime() == (True, None)

    modules["hindsight_embed"] = SimpleNamespace()
    available, reason = _check_local_runtime()
    assert available is False
    assert "get_embed_manager" in reason


def test_no_hint_for_unrelated_runtime_error():
    # e.g. the NumPy-on-old-CPU failure _check_local_runtime also guards against
    assert _local_runtime_hint("Illegal instruction (NumPy SIMD)") == ""
    assert _local_runtime_hint(None) == ""


# unavailable_reason() — surfaces the hint through the reachable path (#7718):
# is_available() gates initialize() out, so the hint must come from here.


def test_unavailable_reason_surfaces_hint_for_local_embedded(monkeypatch):
    monkeypatch.setattr(hs, "_load_config", lambda: {"mode": "local_embedded"})
    monkeypatch.setattr(hs, "_check_local_runtime", lambda: (False, "No module named 'hindsight_embed'"))
    reason = HindsightMemoryProvider().unavailable_reason()
    assert "hindsight-client + hindsight-embed" in reason
    assert reason == reason.strip()  # no leading/trailing whitespace


def test_unavailable_reason_empty_for_cloud(monkeypatch):
    monkeypatch.setattr(hs, "_load_config", lambda: {"mode": "cloud"})
    # Should not even probe the runtime for a cloud provider.
    monkeypatch.setattr(hs, "_check_local_runtime", lambda: (_ for _ in ()).throw(AssertionError("probed")))
    assert HindsightMemoryProvider().unavailable_reason() == ""


def test_unavailable_reason_empty_when_runtime_present(monkeypatch):
    monkeypatch.setattr(hs, "_load_config", lambda: {"mode": "local_embedded"})
    monkeypatch.setattr(hs, "_check_local_runtime", lambda: (True, None))
    assert HindsightMemoryProvider().unavailable_reason() == ""
