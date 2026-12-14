"""Validate what the linters cannot: translations, versions and project identity."""

from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[1]
INTEGRATION: Final = ROOT / "custom_components" / "solplanet_inverter"
TRANSLATIONS: Final = INTEGRATION / "translations"

LOCALES: Final = frozenset(
    {
        "ar",
        "da",
        "de",
        "en",
        "es",
        "fi",
        "fr",
        "hu",
        "it",
        "nb",
        "nl",
        "pl",
        "sv",
        "zh-Hans",
        "zh-Hant",
    }
)
MAX_UNTRANSLATED_SHARE: Final = 0.25

FORBIDDEN_NAMES: Final = tuple(
    bytes.fromhex(encoded).decode()
    for encoded in (
        "7a6269676e6965776d6f74796b61",
        "686f6d652d617373697374616e742d736f6c706c616e6574",
    )
)
SKIPPED_DIRECTORIES: Final = frozenset(
    {
        ".git",
        ".ha-config",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "__pycache__",
        "htmlcov",
        "node_modules",
    }
)
BINARY_SUFFIXES: Final = frozenset({".png", ".jpg", ".ico", ".pyc"})

_PLACEHOLDER: Final = re.compile(r"\{(\w+)\}")


def _load_json(path: Path) -> Any:
    """Return the parsed JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def _leaves(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    """Yield every translatable string with its dotted key."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _leaves(item, f"{path}.{key}" if path else key)
    else:
        yield path, value


def check_translations() -> Iterator[str]:
    """Check that every locale translates exactly the strings of strings.json."""
    source = dict(_leaves(_load_json(INTEGRATION / "strings.json")))
    found = {path.stem for path in TRANSLATIONS.glob("*.json")}
    if found != LOCALES:
        yield f"translation locales differ: expected {sorted(LOCALES)}, found {sorted(found)}"

    for locale in sorted(found & LOCALES):
        name = f"translations/{locale}.json"
        try:
            translated = dict(_leaves(_load_json(TRANSLATIONS / f"{locale}.json")))
        except (OSError, ValueError) as err:
            yield f"{name}: {err}"
            continue
        if locale == "en" and translated != source:
            yield f"{name}: must be identical to strings.json"
        if missing := source.keys() - translated.keys():
            yield f"{name}: missing {sorted(missing)}"
        if extra := translated.keys() - source.keys():
            yield f"{name}: unknown {sorted(extra)}"
        shared = sorted(source.keys() & translated.keys())
        for key in shared:
            text = translated[key]
            if not isinstance(text, str) or not text.strip():
                yield f"{name}: {key} is empty"
            elif set(_PLACEHOLDER.findall(text)) != set(_PLACEHOLDER.findall(source[key])):
                yield f"{name}: {key} must keep the placeholders of strings.json"
        untranslated = sum(translated[key] == source[key] for key in shared)
        if locale != "en" and untranslated > len(shared) * MAX_UNTRANSLATED_SHARE:
            yield f"{name}: {untranslated} of {len(shared)} values are still in English"


def check_versions() -> Iterator[str]:
    """Check that the release version is the same everywhere it is written."""
    manifest = _load_json(INTEGRATION / "manifest.json")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    if manifest.get("version") != project["version"]:
        yield (
            f"manifest.json version {manifest.get('version')} differs from "
            f"pyproject.toml version {project['version']}"
        )
    if manifest.get("domain") != INTEGRATION.name:
        yield f"manifest.json domain must be {INTEGRATION.name}"


def check_identity() -> Iterator[str]:
    """Check that no file mentions a forbidden name."""
    for directory, subdirectories, files in os.walk(ROOT):
        subdirectories[:] = sorted(set(subdirectories) - SKIPPED_DIRECTORIES)
        for file in sorted(files):
            path = Path(directory, file)
            if path.suffix not in BINARY_SUFFIXES and _mentions_forbidden_name(path):
                yield f"{path.relative_to(ROOT)}: contains a forbidden name"


def _mentions_forbidden_name(path: Path) -> bool:
    """Tell whether the text names another integration, its author or its repository."""
    try:
        content = path.read_text(encoding="utf-8").lower()
    except OSError, UnicodeDecodeError:
        return False
    return any(name in content for name in FORBIDDEN_NAMES)


def main() -> int:
    """Run every check and return the process exit status."""
    errors = [*check_translations(), *check_versions(), *check_identity()]
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Translations, versions and project identity are consistent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
