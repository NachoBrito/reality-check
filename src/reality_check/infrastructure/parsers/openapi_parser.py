"""Deterministic OpenAPI 3.0/3.1 YAML/JSON parser with Stage 1 x-domain-* linking."""

import re
from dataclasses import dataclass

from reality_check.application.ports import ArtifactSource, ParseOutcome
from reality_check.domain.edges import GraphEdge, make_edge_id
from reality_check.domain.enums import (
    ArtifactKind,
    CoverageLevel,
    EdgeType,
    LifecycleStatus,
    SchemaKind,
)
from reality_check.domain.nodes import (
    VALID_HTTP_METHODS,
    Endpoint,
    SchemaDTO,
    SchemaProperty,
    Service,
    derive_operation_id,
    make_attribute_id,
    make_domain_entity_id,
    make_endpoint_id,
    make_schema_dto_id,
    make_schema_property_id,
    make_service_id,
)
from reality_check.domain.report import ValidationIssue
from reality_check.domain.validation import PendingEdge, PendingNode
from reality_check.infrastructure.parsers.loader import (
    ParseContext,
    as_list,
    as_mapping,
    canonical_json,
    load_structured_mapping,
    optional_str,
    require_str,
)

OPENAPI_VERSION_RE = re.compile(r"^3\.(0|1)\.\d+")
REF_PREFIX = "#/components/schemas/"
READ_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(slots=True)
class _OpenAPIAccumulator:
    ctx: ParseContext
    service_name: str
    component_schemas: dict[str, str]
    nodes: list[PendingNode]
    edges: list[PendingEdge]
    endpoint_ids: list[str]


@dataclass(frozen=True, slots=True)
class _SchemaPropsSpec:
    schema_obj: dict[str, object]
    dto_name: str
    schema_kind: SchemaKind
    parent_entity: str | None
    location: str


@dataclass(frozen=True, slots=True)
class _OperationSpec:
    service_id: str
    path_str: str
    method: str
    op_map: dict[str, object]
    location: str


@dataclass(frozen=True, slots=True)
class _AccessListSpec:
    op_map: dict[str, object]
    key: str
    edge_type: EdgeType
    endpoint_id: str
    location: str


def _normalize_schema_type(schema_obj: dict[str, object]) -> str:
    raw_type = schema_obj.get("type")
    nullable = bool(schema_obj.get("nullable", False))
    if isinstance(raw_type, list):
        parts = [str(part) for part in raw_type if isinstance(part, str) and part.strip()]
        return "|".join(parts) if parts else "object"
    if isinstance(raw_type, str) and raw_type.strip():
        base = raw_type.strip()
        return f"{base}|null" if nullable and "null" not in base else base
    if "$ref" in schema_obj:
        return "ref"
    return "object|null" if nullable else "object"


def _extract_first_media_schema(content_obj: object) -> dict[str, object] | None:
    if not isinstance(content_obj, dict):
        return None
    preferred = ("application/json", "application/problem+json")
    for media_type in preferred:
        media_entry = content_obj.get(media_type)
        if isinstance(media_entry, dict) and isinstance(media_entry.get("schema"), dict):
            return {str(k): v for k, v in media_entry["schema"].items()}
    for media_entry in content_obj.values():
        if isinstance(media_entry, dict) and isinstance(media_entry.get("schema"), dict):
            return {str(k): v for k, v in media_entry["schema"].items()}
    return None


def _parse_coverage(schema_obj: dict[str, object], loc: str, ctx: ParseContext) -> CoverageLevel:
    raw = schema_obj.get("x-domain-coverage")
    if raw is None:
        return CoverageLevel.PARTIAL
    if isinstance(raw, str):
        try:
            return CoverageLevel(raw.strip().lower())
        except ValueError:
            pass
    ctx.add_error(f"{loc}.x-domain-coverage", "x-domain-coverage must be 'full' or 'partial'.")
    return CoverageLevel.PARTIAL


def _resolve_attribute_target(
    raw_attr: str,
    parent_entity: str | None,
    loc: str,
    ctx: ParseContext,
) -> str | None:
    cleaned = raw_attr.strip()
    if "." in cleaned:
        entity_name, attr_name = cleaned.split(".", maxsplit=1)
        if entity_name.strip() and attr_name.strip():
            return make_attribute_id(entity_name.strip(), attr_name.strip())
        ctx.add_error(loc, f"Invalid x-domain-attribute '{raw_attr}'.")
        return None
    if parent_entity is None:
        ctx.add_error(
            loc,
            f"x-domain-attribute '{raw_attr}' must use 'Entity.attribute' format when "
            "parent schema does not declare x-domain-entity.",
        )
        return None
    return make_attribute_id(parent_entity, cleaned)


class OpenAPIParser:
    """Parses OpenAPI 3.0 and 3.1 YAML/JSON specifications deterministically."""

    @property
    def artifact_kind(self) -> ArtifactKind:
        return ArtifactKind.OPENAPI

    def parse(self, source: ArtifactSource) -> ParseOutcome:
        payload, load_err = load_structured_mapping(source.source_path, source.raw_text)
        if load_err is not None or payload is None:
            return ParseOutcome(errors=(load_err,) if load_err else ())

        errors: list[ValidationIssue] = []
        ctx = ParseContext(source_path=source.source_path, errors=errors)
        version = require_str(payload, "openapi", "$", ctx)
        if version is not None and not OPENAPI_VERSION_RE.match(version):
            ctx.add_error(
                "$.openapi",
                f"Unsupported OpenAPI version '{version}'; expected OpenAPI 3.0.x or 3.1.x.",
            )

        service = self._parse_service(payload, ctx)
        if service is None:
            return ParseOutcome(errors=tuple(errors))

        acc = _OpenAPIAccumulator(
            ctx=ctx,
            service_name=service.name,
            component_schemas={},
            nodes=[PendingNode(node=service, source_file=ctx.source_path, location="$.info")],
            edges=[],
            endpoint_ids=[],
        )
        self._parse_component_schemas(payload, acc)
        self._parse_paths(payload, service.node_id, acc)

        svc_endpoints = ((service.name, tuple(sorted(acc.endpoint_ids))),)
        return ParseOutcome(
            nodes=tuple(acc.nodes),
            edges=tuple(acc.edges),
            service_endpoints=svc_endpoints,
            errors=tuple(errors),
        )

    def _parse_service(self, payload: dict[str, object], ctx: ParseContext) -> Service | None:
        info = as_mapping(payload.get("info"), "$.info", ctx)
        if info is None:
            return None
        title = require_str(info, "title", "$.info", ctx)
        svc_version = require_str(info, "version", "$.info", ctx)
        if title is None or svc_version is None:
            return None
        svc_name = optional_str(info, "x-service-name", "$.info", ctx, default=title) or title
        owner_team = optional_str(info, "x-owner-team", "$.info", ctx)
        status_raw = optional_str(
            info, "x-service-status", "$.info", ctx, default=LifecycleStatus.ACTIVE.value
        )
        try:
            status = LifecycleStatus(status_raw.lower())
        except ValueError:
            ctx.add_error(
                "$.info.x-service-status",
                f"Invalid service status '{status_raw}'; expected 'active' or 'deprecated'.",
            )
            return None

        base_url = self._extract_base_url(payload)
        return Service(
            node_id=make_service_id(svc_name),
            name=svc_name,
            version=svc_version,
            base_url=base_url,
            owner_team=owner_team,
            status=status,
        )

    @staticmethod
    def _extract_base_url(payload: dict[str, object]) -> str:
        servers = payload.get("servers")
        if isinstance(servers, list) and servers:
            first = servers[0]
            if isinstance(first, dict):
                raw_url = first.get("url")
                if isinstance(raw_url, str):
                    return raw_url.strip()
        return ""

    def _parse_component_schemas(
        self,
        payload: dict[str, object],
        acc: _OpenAPIAccumulator,
    ) -> None:
        components = payload.get("components")
        if not isinstance(components, dict):
            return
        schemas = components.get("schemas")
        if not isinstance(schemas, dict):
            return
        for name, raw_schema in schemas.items():
            loc = f"components.schemas.{name}"
            schema_obj = as_mapping(raw_schema, loc, acc.ctx)
            if schema_obj is None:
                continue
            dto_id = self._register_schema_dto(
                name=str(name),
                schema_kind=SchemaKind.SHARED,
                schema_obj=schema_obj,
                loc=loc,
                acc=acc,
            )
            acc.component_schemas[str(name)] = dto_id

    def _register_schema_dto(
        self,
        *,
        name: str,
        schema_kind: SchemaKind,
        schema_obj: dict[str, object],
        loc: str,
        acc: _OpenAPIAccumulator,
    ) -> str:
        dto_id = make_schema_dto_id(acc.service_name, schema_kind, name)
        acc.nodes.append(
            PendingNode(
                node=SchemaDTO(
                    node_id=dto_id,
                    service_name=acc.service_name,
                    name=name,
                    schema_type=schema_kind,
                    json_schema=canonical_json(schema_obj),
                ),
                source_file=acc.ctx.source_path,
                location=loc,
            )
        )
        parent_entity = self._parse_schema_domain_link(schema_obj, dto_id, loc, acc)
        self._parse_schema_properties(
            _SchemaPropsSpec(schema_obj, name, schema_kind, parent_entity, loc), acc
        )
        return dto_id

    def _parse_schema_domain_link(
        self,
        schema_obj: dict[str, object],
        dto_id: str,
        loc: str,
        acc: _OpenAPIAccumulator,
    ) -> str | None:
        raw_entity = schema_obj.get("x-domain-entity")
        if raw_entity is None:
            return None
        if not isinstance(raw_entity, str) or not raw_entity.strip():
            acc.ctx.add_error(f"{loc}.x-domain-entity", "x-domain-entity must be non-empty.")
            return None
        entity_name = raw_entity.strip()
        target_id = make_domain_entity_id(entity_name)
        coverage = _parse_coverage(schema_obj, loc, acc.ctx)
        acc.edges.append(
            PendingEdge(
                edge=GraphEdge(
                    edge_id=make_edge_id(EdgeType.IMPLEMENTS, dto_id, target_id),
                    edge_type=EdgeType.IMPLEMENTS,
                    source_id=dto_id,
                    target_id=target_id,
                    verified=True,
                    coverage=coverage,
                ),
                source_file=acc.ctx.source_path,
                location=f"{loc}.x-domain-entity",
            )
        )
        return entity_name

    def _parse_schema_properties(
        self,
        spec: _SchemaPropsSpec,
        acc: _OpenAPIAccumulator,
    ) -> None:
        raw_props = spec.schema_obj.get("properties")
        if not isinstance(raw_props, dict):
            return
        raw_required = spec.schema_obj.get("required")
        required_set = (
            {str(item) for item in raw_required} if isinstance(raw_required, list) else set()
        )
        dto_id = make_schema_dto_id(acc.service_name, spec.schema_kind, spec.dto_name)

        for prop_name_obj, raw_prop in raw_props.items():
            prop_name = str(prop_name_obj)
            ploc = f"{spec.location}.properties.{prop_name}"
            prop_map = as_mapping(raw_prop, ploc, acc.ctx)
            if prop_map is None:
                continue
            prop_id = make_schema_property_id(
                acc.service_name, spec.schema_kind, spec.dto_name, prop_name
            )
            enum_raw = prop_map.get("enum")
            enum_values = tuple(str(v) for v in enum_raw) if isinstance(enum_raw, list) else ()
            acc.nodes.append(
                PendingNode(
                    node=SchemaProperty(
                        node_id=prop_id,
                        schema_dto_id=dto_id,
                        name=prop_name,
                        prop_type=_normalize_schema_type(prop_map),
                        required=prop_name in required_set,
                        enum_values=enum_values,
                    ),
                    source_file=acc.ctx.source_path,
                    location=ploc,
                )
            )
            acc.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(EdgeType.HAS_PROPERTY, dto_id, prop_id),
                        edge_type=EdgeType.HAS_PROPERTY,
                        source_id=dto_id,
                        target_id=prop_id,
                    ),
                    source_file=acc.ctx.source_path,
                    location=ploc,
                )
            )
            raw_attr = prop_map.get("x-domain-attribute")
            if isinstance(raw_attr, str) and raw_attr.strip():
                attr_target = _resolve_attribute_target(
                    raw_attr, spec.parent_entity, f"{ploc}.x-domain-attribute", acc.ctx
                )
                if attr_target is not None:
                    acc.edges.append(
                        PendingEdge(
                            edge=GraphEdge(
                                edge_id=make_edge_id(EdgeType.MAPS_TO, prop_id, attr_target),
                                edge_type=EdgeType.MAPS_TO,
                                source_id=prop_id,
                                target_id=attr_target,
                                verified=True,
                            ),
                            source_file=acc.ctx.source_path,
                            location=f"{ploc}.x-domain-attribute",
                        )
                    )

    def _parse_paths(
        self,
        payload: dict[str, object],
        service_id: str,
        acc: _OpenAPIAccumulator,
    ) -> None:
        paths = as_mapping(payload.get("paths"), "$.paths", acc.ctx)
        if paths is None:
            return
        for path_str, raw_item in paths.items():
            loc = f"paths.{path_str}"
            if not path_str.startswith("/"):
                acc.ctx.add_error(loc, f"OpenAPI path '{path_str}' must start with '/'.")
                continue
            path_item = as_mapping(raw_item, loc, acc.ctx)
            if path_item is None:
                continue
            for method_key, raw_op in path_item.items():
                method_upper = method_key.upper()
                if method_upper not in VALID_HTTP_METHODS:
                    continue
                op_loc = f"{loc}.{method_key}"
                op_map = as_mapping(raw_op, op_loc, acc.ctx)
                if op_map is None:
                    continue
                self._parse_operation(
                    _OperationSpec(service_id, path_str, method_upper, op_map, op_loc), acc
                )

    def _parse_operation(self, spec: _OperationSpec, acc: _OpenAPIAccumulator) -> None:
        raw_op_id = optional_str(spec.op_map, "operationId", spec.location, acc.ctx)
        operation_id = raw_op_id or derive_operation_id(spec.method, spec.path_str)
        summary = optional_str(spec.op_map, "summary", spec.location, acc.ctx)
        description = optional_str(spec.op_map, "description", spec.location, acc.ctx)
        status = (
            LifecycleStatus.DEPRECATED
            if spec.op_map.get("deprecated") is True
            else LifecycleStatus.ACTIVE
        )

        endpoint_id = make_endpoint_id(acc.service_name, operation_id)
        acc.endpoint_ids.append(endpoint_id)
        acc.nodes.append(
            PendingNode(
                node=Endpoint(
                    node_id=endpoint_id,
                    service_name=acc.service_name,
                    operation_id=operation_id,
                    method=spec.method,
                    path=spec.path_str,
                    summary=summary,
                    description=description,
                    status=status,
                ),
                source_file=acc.ctx.source_path,
                location=spec.location,
            )
        )
        acc.edges.append(
            PendingEdge(
                edge=GraphEdge(
                    edge_id=make_edge_id(EdgeType.EXPOSES, spec.service_id, endpoint_id),
                    edge_type=EdgeType.EXPOSES,
                    source_id=spec.service_id,
                    target_id=endpoint_id,
                ),
                source_file=acc.ctx.source_path,
                location=spec.location,
            )
        )

        self._parse_request_body(spec.op_map, endpoint_id, operation_id, spec.location, acc)
        self._parse_responses(spec.op_map, endpoint_id, operation_id, spec.location, acc)
        self._parse_operation_domain_links(
            spec.op_map, endpoint_id, spec.method, spec.location, acc
        )

    def _resolve_or_register_schema(
        self,
        schema_obj: dict[str, object],
        inline_name: str,
        schema_kind: SchemaKind,
        loc: str,
        acc: _OpenAPIAccumulator,
    ) -> str | None:
        ref = schema_obj.get("$ref")
        if isinstance(ref, str):
            if not ref.startswith(REF_PREFIX):
                acc.ctx.add_error(loc, f"Unsupported $ref '{ref}'; expected '{REF_PREFIX}<Name>'.")
                return None
            ref_name = ref.removeprefix(REF_PREFIX)
            dto_id = acc.component_schemas.get(ref_name)
            if dto_id is None:
                acc.ctx.add_error(loc, f"Broken schema $ref '{ref}': component not found.")
                return None
            return dto_id
        return self._register_schema_dto(
            name=inline_name,
            schema_kind=schema_kind,
            schema_obj=schema_obj,
            loc=loc,
            acc=acc,
        )

    def _parse_request_body(
        self,
        op_map: dict[str, object],
        endpoint_id: str,
        operation_id: str,
        loc: str,
        acc: _OpenAPIAccumulator,
    ) -> None:
        req_body = op_map.get("requestBody")
        if not isinstance(req_body, dict):
            return
        schema_obj = _extract_first_media_schema(req_body.get("content"))
        if schema_obj is None:
            return
        dto_id = self._resolve_or_register_schema(
            schema_obj,
            f"{operation_id}_request",
            SchemaKind.REQUEST,
            f"{loc}.requestBody",
            acc,
        )
        if dto_id is not None:
            acc.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(EdgeType.ACCEPTS, endpoint_id, dto_id),
                        edge_type=EdgeType.ACCEPTS,
                        source_id=endpoint_id,
                        target_id=dto_id,
                    ),
                    source_file=acc.ctx.source_path,
                    location=f"{loc}.requestBody",
                )
            )

    def _parse_responses(
        self,
        op_map: dict[str, object],
        endpoint_id: str,
        operation_id: str,
        loc: str,
        acc: _OpenAPIAccumulator,
    ) -> None:
        responses = op_map.get("responses")
        if not isinstance(responses, dict):
            return
        for status_code_obj, raw_resp in responses.items():
            status_code = str(status_code_obj)
            if not isinstance(raw_resp, dict):
                continue
            schema_obj = _extract_first_media_schema(raw_resp.get("content"))
            if schema_obj is None:
                continue
            rloc = f"{loc}.responses.{status_code}"
            dto_id = self._resolve_or_register_schema(
                schema_obj,
                f"{operation_id}_response_{status_code}",
                SchemaKind.RESPONSE,
                rloc,
                acc,
            )
            if dto_id is not None:
                acc.edges.append(
                    PendingEdge(
                        edge=GraphEdge(
                            edge_id=make_edge_id(
                                EdgeType.RETURNS, endpoint_id, dto_id, status_code
                            ),
                            edge_type=EdgeType.RETURNS,
                            source_id=endpoint_id,
                            target_id=dto_id,
                            discriminator=status_code,
                            status_code=status_code,
                        ),
                        source_file=acc.ctx.source_path,
                        location=rloc,
                    )
                )

    def _parse_operation_domain_links(
        self,
        op_map: dict[str, object],
        endpoint_id: str,
        method: str,
        loc: str,
        acc: _OpenAPIAccumulator,
    ) -> None:
        self._parse_access_list(
            _AccessListSpec(op_map, "x-domain-reads", EdgeType.READS, endpoint_id, loc), acc
        )
        self._parse_access_list(
            _AccessListSpec(op_map, "x-domain-writes", EdgeType.WRITES, endpoint_id, loc), acc
        )

        raw_entity = op_map.get("x-domain-entity")
        if isinstance(raw_entity, str) and raw_entity.strip():
            edge_type = EdgeType.READS if method in READ_METHODS else EdgeType.WRITES
            default_op = "read" if edge_type is EdgeType.READS else method.lower()
            operation = (
                optional_str(op_map, "x-domain-operation", loc, acc.ctx, default=default_op)
                or default_op
            )
            target_id = make_domain_entity_id(raw_entity.strip())
            acc.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(edge_type, endpoint_id, target_id, operation),
                        edge_type=edge_type,
                        source_id=endpoint_id,
                        target_id=target_id,
                        discriminator=operation,
                        verified=True,
                        operation=operation,
                    ),
                    source_file=acc.ctx.source_path,
                    location=f"{loc}.x-domain-entity",
                )
            )

    def _parse_access_list(self, spec: _AccessListSpec, acc: _OpenAPIAccumulator) -> None:
        raw_items = spec.op_map.get(spec.key)
        if raw_items is None:
            return
        items = as_list(raw_items, f"{spec.location}.{spec.key}", acc.ctx)
        if items is None:
            return
        default_op = "read" if spec.edge_type is EdgeType.READS else "write"
        for idx, item in enumerate(items):
            iloc = f"{spec.location}.{spec.key}[{idx}]"
            if isinstance(item, str) and item.strip():
                entity_name, operation = item.strip(), default_op
            elif isinstance(item, dict):
                emap = {str(k): v for k, v in item.items()}
                ent = require_str(emap, "entity", iloc, acc.ctx)
                if ent is None:
                    continue
                entity_name = ent
                operation = optional_str(emap, "operation", iloc, acc.ctx, default=default_op)
            else:
                acc.ctx.add_error(
                    iloc, f"{spec.key} entries must be strings or objects with 'entity'."
                )
                continue

            target_id = make_domain_entity_id(entity_name)
            acc.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(
                            spec.edge_type, spec.endpoint_id, target_id, operation
                        ),
                        edge_type=spec.edge_type,
                        source_id=spec.endpoint_id,
                        target_id=target_id,
                        discriminator=operation,
                        verified=True,
                        operation=operation,
                    ),
                    source_file=acc.ctx.source_path,
                    location=iloc,
                )
            )
