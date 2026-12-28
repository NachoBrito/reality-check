"""Safe YAML/JSON boundary loader and typed field-extraction helpers."""

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from reality_check.application.ports import ArtifactSource, ParseOutcome
from reality_check.domain.report import ValidationIssue
from reality_check.domain.validation import PendingEdge, PendingNode


@dataclass(frozen=True, slots=True)
class ParseContext:
    """Shared context for boundary schema validation helpers."""

    source_path: str
    errors: list[ValidationIssue]

    def add_error(self, location: str, message: str) -> None:
        self.errors.append(schema_error(self.source_path, location, message))


@dataclass(slots=True)
class ParseBuffer:
    """Mutable parse accumulator shared across format parsers."""

    ctx: ParseContext
    nodes: list[PendingNode] = field(default_factory=list)
    edges: list[PendingEdge] = field(default_factory=list)

    def to_outcome(self) -> ParseOutcome:
        return ParseOutcome(
            nodes=tuple(self.nodes),
            edges=tuple(self.edges),
            errors=tuple(self.ctx.errors),
        )


def begin_parse(
    source: ArtifactSource,
) -> tuple[dict[str, object] | None, ParseBuffer | None, ParseOutcome | None]:
    """Load top-level mapping and initialize a ParseBuffer, or return an error ParseOutcome."""
    payload, load_err = load_structured_mapping(source.source_path, source.raw_text)
    if load_err is not None or payload is None:
        return None, None, ParseOutcome(errors=(load_err,) if load_err else ())
    buf = ParseBuffer(ctx=ParseContext(source_path=source.source_path, errors=[]))
    return payload, buf, None


class LocalFileReader:
    """Boundary filesystem text reader implementing SourceReader."""

    def read_text(self, path: str) -> str:
        return Path(path).read_text(encoding="utf-8")


def canonical_json(value: object) -> str:
    """Serialize any JSON-compatible value into deterministic canonical JSON text."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def load_structured_mapping(
    source_path: str,
    raw_text: str,
) -> tuple[dict[str, object] | None, ValidationIssue | None]:
    """Parse JSON/JSON-LD or YAML text into a top-level mapping with actionable errors."""
    suffix = Path(source_path).suffix.lower()
    try:
        parsed: object = (
            json.loads(raw_text) if suffix in {".json", ".jsonld"} else yaml.safe_load(raw_text)
        )
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        return None, ValidationIssue(
            code="SCHEMA_VALIDATION_ERROR",
            file=source_path,
            location="$",
            message=f"Malformed syntax in '{source_path}': {exc}",
        )

    if not isinstance(parsed, dict):
        return None, ValidationIssue(
            code="SCHEMA_VALIDATION_ERROR",
            file=source_path,
            location="$",
            message="Top-level document must be a mapping/object.",
        )

    typed_map: dict[str, object] = {}
    for key, val in parsed.items():
        if not isinstance(key, str):
            return None, ValidationIssue(
                code="SCHEMA_VALIDATION_ERROR",
                file=source_path,
                location="$",
                message=f"All mapping keys must be strings, got {type(key).__name__}.",
            )
        typed_map[key] = val
    return typed_map, None


def schema_error(source_path: str, location: str, message: str) -> ValidationIssue:
    return ValidationIssue(
        code="SCHEMA_VALIDATION_ERROR",
        file=source_path,
        location=location,
        message=message,
    )


def require_str(
    mapping: dict[str, object],
    key: str,
    location: str,
    ctx: ParseContext,
) -> str | None:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        ctx.add_error(
            f"{location}.{key}", f"Field '{key}' is required and must be a non-empty string."
        )
        return None
    return value.strip()


def optional_str(
    mapping: dict[str, object],
    key: str,
    location: str,
    ctx: ParseContext,
    default: str = "",
) -> str:
    if key not in mapping or mapping[key] is None:
        return default
    value = mapping[key]
    if not isinstance(value, str):
        ctx.add_error(f"{location}.{key}", f"Field '{key}' must be a string when provided.")
        return default
    return value.strip()


def require_bool(
    mapping: dict[str, object],
    key: str,
    location: str,
    ctx: ParseContext,
) -> bool | None:
    value = mapping.get(key)
    if not isinstance(value, bool):
        ctx.add_error(f"{location}.{key}", f"Field '{key}' is required and must be a boolean.")
        return None
    return value


def optional_float_unit(
    mapping: dict[str, object],
    key: str,
    location: str,
    ctx: ParseContext,
    default: float = 1.0,
) -> float:
    if key not in mapping or mapping[key] is None:
        return default
    value = mapping[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        ctx.add_error(f"{location}.{key}", f"Field '{key}' must be a number in [0.0, 1.0].")
        return default
    fval = float(value)
    if not math.isfinite(fval) or not (0.0 <= fval <= 1.0):
        ctx.add_error(f"{location}.{key}", f"Field '{key}' must be within [0.0, 1.0], got {fval}.")
        return default
    return fval


def as_mapping(
    value: object,
    location: str,
    ctx: ParseContext,
) -> dict[str, object] | None:
    if not isinstance(value, dict):
        ctx.add_error(location, "Expected an object/mapping.")
        return None
    return {str(k): v for k, v in value.items()}


def as_list(
    value: object,
    location: str,
    ctx: ParseContext,
) -> list[object] | None:
    if not isinstance(value, list):
        ctx.add_error(location, "Expected a list/array.")
        return None
    return value
