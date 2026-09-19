from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import hermes_cli.memory_setup as memory_setup
from hermes_cli.memory_setup import _CANCELLED, _curses_select








def test_cmd_setup_generic_choice_cancel_writes_nothing(tmp_path, monkeypatch):
    class ChoiceProvider:
        def __init__(self):
            self.save_config = MagicMock()

        def get_config_schema(self):
            return [{
                "key": "mode",
                "description": "Mode",
                "default": "one",
                "choices": ["one", "two"],
            }]

    provider = ChoiceProvider()
    selections = iter([0, _CANCELLED])
    save_config = MagicMock()
    install_dependencies = MagicMock()

    monkeypatch.setattr(memory_setup, "_get_available_providers", lambda: [("fake", "local", provider)])
    monkeypatch.setattr(memory_setup, "_curses_select", lambda *args, **kwargs: next(selections))
    monkeypatch.setattr(memory_setup, "_install_dependencies", install_dependencies)
    monkeypatch.setattr(memory_setup, "get_hermes_home", lambda: tmp_path)
    monkeypatch.setattr("hermes_cli.config.load_config", lambda: {"memory": {}})
    monkeypatch.setattr("hermes_cli.config.save_config", save_config)

    memory_setup.cmd_setup(SimpleNamespace())

    install_dependencies.assert_called_once_with("fake")
    save_config.assert_not_called()
    provider.save_config.assert_not_called()
    assert not (tmp_path / ".env").exists()


# _write_env_vars's CR/LF-stripping, denylist, and plain-value-roundtrip
# behavior is covered by tests/hermes_cli/test_memory_setup_env_denylist.py,
# which exercises the current save_env_value-routed signature
# (env_writes, hermes_home=None) \u2014 these three tests pinned the prior direct
# Path.write_text(env_path, env_writes) signature/implementation and were
# removed along with it (#60587).


# ---------------------------------------------------------------------------
# _provider_dependency_plan — plugin-owned mode-aware dep expansion (#70636)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["local", "local_embedded"])
def test_hindsight_embedded_dependencies_use_lightweight_manager(mode):
    manifest = {
        "pip_dependencies": ["hindsight-client>=0.9.2,<0.11"],
        "mode_dependencies": {
            mode: {
                "pip_dependencies": ["hindsight-embed>=0.9.2,<0.11"],
                "install_timeout": 600,
            }
        },
    }

    deps, timeout = memory_setup._provider_dependency_plan(
        "hindsight", manifest=manifest, mode=mode
    )

    assert deps == [
        "hindsight-client>=0.9.2,<0.11",
        "hindsight-embed>=0.9.2,<0.11",
    ]
    assert all("hindsight-all" not in dep for dep in deps)
    assert timeout == 600


def test_dependency_plan_skips_config_read_without_mode_dependencies(monkeypatch):
    import hermes_cli.memory_dependencies as memory_dependencies

    monkeypatch.setattr(
        memory_dependencies,
        "get_hermes_home",
        lambda: (_ for _ in ()).throw(AssertionError("config should not be read")),
    )

    deps, timeout = memory_dependencies.provider_dependency_plan(
        "honcho",
        manifest={"pip_dependencies": ["honcho-ai"]},
    )

    assert deps == ["honcho-ai"]
    assert timeout == 120


def test_dashboard_marks_local_embedded_missing_when_embed_is_absent(
    tmp_path, monkeypatch
):
    import hermes_cli.memory_dependencies as memory_dependencies
    import hermes_cli.web_server_memory as web_memory

    config_path = tmp_path / "hindsight" / "config.json"
    config_path.parent.mkdir(parents=True)
    config_path.write_text('{"mode":"local_embedded"}', encoding="utf-8")
    manifest = {
        "pip_dependencies": ["hindsight-client>=0.9.2,<0.11"],
        "mode_dependencies": {
            "local_embedded": {
                "pip_dependencies": ["hindsight-embed>=0.9.2,<0.11"],
                "install_timeout": 600,
            }
        },
    }
    monkeypatch.setattr(memory_dependencies, "get_hermes_home", lambda: tmp_path)
    monkeypatch.setattr(web_memory, "_memory_provider_manifest", lambda name: manifest)
    monkeypatch.setattr(
        web_memory,
        "_dependency_importable",
        lambda dep: not dep.startswith("hindsight-embed"),
    )

    setup = web_memory._memory_provider_setup_info("hindsight")

    assert setup["pip_dependencies"] == [
        "hindsight-client>=0.9.2,<0.11",
        "hindsight-embed>=0.9.2,<0.11",
    ]
    assert setup["pip_install_timeout"] == 600
    assert setup["dependencies_installed"] is False


def test_install_dependencies_force_reinstalls_versioned_specs(tmp_path, monkeypatch):
    """force=True hands every declared spec (version ranges intact) to pip,
    so a downgraded/stripped bridge package is restored on hermes update."""
    import yaml as _yaml

    plugin_dir = tmp_path / "mem0"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.yaml").write_text(
        _yaml.safe_dump({"pip_dependencies": ["mem0ai>=2.0.10,<3"]}), encoding="utf-8"
    )
    monkeypatch.setattr(
        "plugins.memory.find_provider_dir", lambda name: plugin_dir
    )

    installed = []

    def fake_install_specs(specs, timeout=120):
        installed.append(list(specs))
        return SimpleNamespace(ok=True, blocked=False, reason="", stderr="")

    monkeypatch.setattr("tools.lazy_deps.install_specs", fake_install_specs)

    memory_setup._install_dependencies("mem0", force=True)

    assert installed, "force=True must reach the install step"
    assert any("mem0ai>=2.0.10,<3" in specs for specs in installed)


def test_cmd_status_memory_tool_gate_disabled(capsys, monkeypatch):
    """When both memory stores are disabled, Memory status reports memory tool as disabled."""
    _cfg = {"memory": {"memory_enabled": False, "user_profile_enabled": False}}
    monkeypatch.setattr("hermes_cli.config.load_config", lambda: _cfg)
    # check_memory_requirements() reads the readonly loader, not load_config.
    monkeypatch.setattr(
        "hermes_cli.config.load_config_readonly", lambda: _cfg, raising=False
    )
    monkeypatch.setattr(memory_setup, "_get_available_providers", lambda: [])

    memory_setup.cmd_status(SimpleNamespace())

    captured = capsys.readouterr().out
    assert "Memory tool:        disabled ✗" in captured
    assert "Memory injection:   disabled ✗" in captured
    assert "User profile:       disabled ✗" in captured


def test_cmd_status_memory_tool_gate_enabled(capsys, monkeypatch):
    """When at least one memory store is enabled, Memory status reports memory tool as enabled."""
    _cfg = {"memory": {"memory_enabled": True, "user_profile_enabled": False}}
    monkeypatch.setattr("hermes_cli.config.load_config", lambda: _cfg)
    monkeypatch.setattr(
        "hermes_cli.config.load_config_readonly", lambda: _cfg, raising=False
    )
    monkeypatch.setattr(memory_setup, "_get_available_providers", lambda: [])

    memory_setup.cmd_status(SimpleNamespace())

    captured = capsys.readouterr().out
    assert "Memory tool:        enabled ✓" in captured
    assert "Memory injection:   enabled ✓" in captured
    assert "User profile:       disabled ✗" in captured
