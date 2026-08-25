"""Template discovery, schema validation, and version gating.

A template is the contract: loading an unknown or malformed template must
fail loudly here, at load time, never mid-batch. `discover_templates`
therefore validates every file up front and raises a single aggregated
error if anything is wrong, rather than silently dropping bad files.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from omr.models import Template

SUPPORTED_TEMPLATE_VERSIONS = {"1.0"}


class TemplateLoadError(Exception):
    """Raised when one or more template files fail to load or validate."""


def load_template_file(path: str | Path) -> Template:
    path = Path(path)
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TemplateLoadError(f"{path}: could not read file - {exc}") from exc

    try:
        raw = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise TemplateLoadError(f"{path}: invalid JSON - {exc}") from exc

    if not isinstance(raw, dict):
        raise TemplateLoadError(f"{path}: template must be a JSON object")

    version = raw.get("version")
    if version not in SUPPORTED_TEMPLATE_VERSIONS:
        supported = ", ".join(sorted(SUPPORTED_TEMPLATE_VERSIONS))
        raise TemplateLoadError(
            f"{path}: template version {version!r} is not supported by this engine "
            f"(supported: {supported}). Migrate the template to a supported version "
            "or upgrade the engine."
        )

    try:
        return Template.model_validate(raw)
    except ValidationError as exc:
        raise TemplateLoadError(f"{path}: schema validation failed:\n{exc}") from exc


def discover_templates(directory: str | Path) -> dict[str, Template]:
    """Load and validate every ``*.json`` file in ``directory``.

    Returns a dict keyed by ``template_id``. Raises ``TemplateLoadError``
    listing every problem found if any file is malformed or two files
    declare the same ``template_id`` - the caller never gets a partially
    loaded, silently-degraded template set.
    """
    directory = Path(directory)
    if not directory.is_dir():
        raise TemplateLoadError(f"Template directory not found: {directory}")

    templates: dict[str, Template] = {}
    errors: list[str] = []
    for path in sorted(directory.glob("*.json")):
        try:
            template = load_template_file(path)
        except TemplateLoadError as exc:
            errors.append(str(exc))
            continue
        if template.template_id in templates:
            errors.append(
                f"{path}: duplicate template_id '{template.template_id}' "
                "(already loaded from another file)"
            )
            continue
        templates[template.template_id] = template

    if errors:
        raise TemplateLoadError(
            f"Failed to load {len(errors)} template(s):\n\n" + "\n\n".join(errors)
        )
    return templates
