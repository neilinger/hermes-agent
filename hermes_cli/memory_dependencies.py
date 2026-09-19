"""Shared memory-provider dependency metadata and import probes."""

from __future__ import annotations

import re
from typing import Any

from hermes_constants import get_hermes_home
from utils import read_json_or_empty

_DEFAULT_INSTALL_TIMEOUT = 120
_IMPORT_NAMES = {
    "honcho-ai": "honcho",
    "mem0ai": "mem0",
    "hindsight-client": "hindsight_client",
    "hindsight-embed": "hindsight_embed",
}


def load_provider_manifest(provider_name: str) -> dict[str, Any]:
    """Load a memory provider's plugin manifest, or return an empty mapping."""
    from plugins.memory import find_provider_dir

    plugin_dir = find_provider_dir(provider_name)
    if plugin_dir is None:
        return {}
    try:
        import yaml

        with (plugin_dir / "plugin.yaml").open(encoding="utf-8-sig") as handle:
            manifest = yaml.safe_load(handle) or {}
    except Exception:
        return {}
    return manifest if isinstance(manifest, dict) else {}


def provider_dependency_plan(
    provider_name: str,
    *,
    manifest: dict[str, Any] | None = None,
    mode: str | None = None,
) -> tuple[list[str], int]:
    """Resolve baseline plus active-mode dependencies from plugin metadata."""
    if manifest is None:
        manifest = load_provider_manifest(provider_name)
    if not isinstance(manifest, dict):
        return [], _DEFAULT_INSTALL_TIMEOUT

    dependencies = [
        str(dependency)
        for dependency in manifest.get("pip_dependencies") or []
        if str(dependency).strip()
    ]
    mode_dependencies = manifest.get("mode_dependencies") or {}
    if not isinstance(mode_dependencies, dict) or not mode_dependencies:
        return list(dict.fromkeys(dependencies)), _DEFAULT_INSTALL_TIMEOUT

    if mode is None:
        config = read_json_or_empty(get_hermes_home() / provider_name / "config.json")
        mode = str(config.get("mode") or "")

    mode_metadata = mode_dependencies.get(mode or "", {})
    if not isinstance(mode_metadata, dict):
        return list(dict.fromkeys(dependencies)), _DEFAULT_INSTALL_TIMEOUT

    dependencies.extend(
        str(dependency)
        for dependency in mode_metadata.get("pip_dependencies") or []
        if str(dependency).strip()
    )
    try:
        timeout = int(mode_metadata.get("install_timeout", _DEFAULT_INSTALL_TIMEOUT))
    except (TypeError, ValueError):
        timeout = _DEFAULT_INSTALL_TIMEOUT
    return list(dict.fromkeys(dependencies)), max(1, timeout)


def dependency_package(requirement: str) -> str:
    """Return the distribution name from a PEP 508-style requirement string."""
    return re.split(r"[\[<>=!~;]", requirement, maxsplit=1)[0].strip()


def dependency_import_name(requirement: str) -> str:
    """Map a dependency requirement to its importable top-level package."""
    package = dependency_package(requirement)
    return _IMPORT_NAMES.get(package, package.replace("-", "_"))


def dependency_importable(requirement: str) -> bool:
    """Whether the dependency's mapped top-level package can be imported."""
    import_name = dependency_import_name(requirement)
    try:
        return bool(import_name) and __import__(import_name) is not None
    except ImportError:
        return False
