"""Deterministic JSON/YAML parser for UI Component Catalogs (including Storybook metadata)."""

from dataclasses import dataclass

from reality_check.application.ports import ArtifactSource, ParseOutcome
from reality_check.domain.edges import GraphEdge, make_edge_id
from reality_check.domain.enums import ArtifactKind, EdgeType
from reality_check.domain.nodes import (
    UIComponent,
    make_domain_entity_id,
    make_endpoint_id,
    make_ui_component_id,
)
from reality_check.domain.validation import PendingEdge, PendingNode
from reality_check.infrastructure.parsers.loader import (
    ParseBuffer,
    ParseContext,
    as_list,
    as_mapping,
    begin_parse,
    canonical_json,
    optional_str,
    require_str,
)


@dataclass(frozen=True, slots=True)
class _ComponentSpec:
    component_name: str
    library_path: str
    description: str
    entry: dict[str, object]
    location: str


def _extract_storybook_domain(entry: dict[str, object]) -> dict[str, object]:
    params = entry.get("parameters")
    if isinstance(params, dict) and isinstance(params.get("domain"), dict):
        return {str(k): v for k, v in params["domain"].items()}
    return entry


def _extract_props_schema(entry: dict[str, object]) -> str:
    raw = entry.get("props_schema")
    if raw is None:
        raw = entry.get("argTypes")
    return "{}" if raw is None else canonical_json(raw)


class UICatalogParser:
    """Parses canonical UI Component Catalog manifests and Storybook-style metadata exports."""

    @property
    def artifact_kind(self) -> ArtifactKind:
        return ArtifactKind.UI_CATALOG

    def parse(self, source: ArtifactSource) -> ParseOutcome:
        payload, buf, err_outcome = begin_parse(source)
        if err_outcome is not None or payload is None or buf is None:
            return err_outcome or ParseOutcome()

        if "components" in payload:
            self._parse_canonical_components(payload["components"], buf)
        elif "entries" in payload or "stories" in payload:
            key = "entries" if "entries" in payload else "stories"
            self._parse_storybook_entries(payload[key], key, buf)
        else:
            buf.ctx.add_error("$", "UI catalog must contain 'components', 'entries', or 'stories'.")

        return buf.to_outcome()

    def _parse_canonical_components(self, raw_components: object, buf: ParseBuffer) -> None:
        items = as_list(raw_components, "components", buf.ctx)
        if items is None:
            return
        if not items:
            buf.ctx.add_error("components", "UI catalog 'components' must not be empty.")
            return
        for idx, raw_item in enumerate(items):
            loc = f"components[{idx}]"
            entry = as_mapping(raw_item, loc, buf.ctx)
            if entry is None:
                continue
            comp_name = require_str(entry, "component_name", loc, buf.ctx)
            lib_path = require_str(entry, "library_path", loc, buf.ctx)
            description = optional_str(entry, "description", loc, buf.ctx)
            if comp_name is None or lib_path is None:
                continue
            self._emit_component(_ComponentSpec(comp_name, lib_path, description, entry, loc), buf)

    def _parse_storybook_entries(
        self,
        raw_entries: object,
        root_key: str,
        buf: ParseBuffer,
    ) -> None:
        mapping = as_mapping(raw_entries, root_key, buf.ctx)
        if mapping is None:
            return
        if not mapping:
            buf.ctx.add_error(root_key, f"UI catalog '{root_key}' must not be empty.")
            return

        seen_ids: set[str] = set()
        for entry_key, raw_item in mapping.items():
            loc = f"{root_key}.{entry_key}"
            entry = as_mapping(raw_item, loc, buf.ctx)
            if entry is None:
                continue
            raw_name = entry.get("component_name") or entry.get("title")
            raw_path = entry.get("library_path") or entry.get("importPath")
            if not isinstance(raw_name, str) or not raw_name.strip():
                buf.ctx.add_error(loc, "Storybook entry requires 'component_name' or 'title'.")
                continue
            if not isinstance(raw_path, str) or not raw_path.strip():
                buf.ctx.add_error(loc, "Storybook entry requires 'library_path' or 'importPath'.")
                continue
            comp_name = raw_name.strip().split("/")[-1]
            lib_path = raw_path.strip()
            comp_id = make_ui_component_id(lib_path, comp_name)
            if comp_id in seen_ids:
                continue
            seen_ids.add(comp_id)
            description = optional_str(entry, "description", loc, buf.ctx)
            self._emit_component(_ComponentSpec(comp_name, lib_path, description, entry, loc), buf)

    def _emit_component(self, spec: _ComponentSpec, buf: ParseBuffer) -> None:
        node_id = make_ui_component_id(spec.library_path, spec.component_name)
        buf.nodes.append(
            PendingNode(
                node=UIComponent(
                    node_id=node_id,
                    component_name=spec.component_name,
                    library_path=spec.library_path,
                    description=spec.description,
                    props_schema=_extract_props_schema(spec.entry),
                ),
                source_file=buf.ctx.source_path,
                location=spec.location,
            )
        )
        domain_meta = _extract_storybook_domain(spec.entry)
        self._parse_renders(domain_meta, node_id, spec.location, buf)
        self._parse_consumes(domain_meta, node_id, spec.location, buf)

    def _parse_renders(
        self,
        entry: dict[str, object],
        component_id: str,
        loc: str,
        buf: ParseBuffer,
    ) -> None:
        raw_renders = entry.get("renders")
        if raw_renders is None:
            return
        items = as_list(raw_renders, f"{loc}.renders", buf.ctx)
        if items is None:
            return
        for idx, item in enumerate(items):
            rloc = f"{loc}.renders[{idx}]"
            if not isinstance(item, str) or not item.strip():
                buf.ctx.add_error(rloc, "renders entries must be non-empty domain entity names.")
                continue
            target_id = make_domain_entity_id(item.strip())
            buf.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(EdgeType.RENDERS, component_id, target_id),
                        edge_type=EdgeType.RENDERS,
                        source_id=component_id,
                        target_id=target_id,
                        verified=True,
                    ),
                    source_file=buf.ctx.source_path,
                    location=rloc,
                )
            )

    def _parse_consumes(
        self,
        entry: dict[str, object],
        component_id: str,
        loc: str,
        buf: ParseBuffer,
    ) -> None:
        raw_consumes = entry.get("consumes")
        if raw_consumes is None:
            return
        items = as_list(raw_consumes, f"{loc}.consumes", buf.ctx)
        if items is None:
            return
        for idx, item in enumerate(items):
            cloc = f"{loc}.consumes[{idx}]"
            target_id = self._parse_consume_target(item, cloc, buf.ctx)
            if target_id is None:
                continue
            buf.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(EdgeType.CONSUMES, component_id, target_id),
                        edge_type=EdgeType.CONSUMES,
                        source_id=component_id,
                        target_id=target_id,
                        verified=True,
                    ),
                    source_file=buf.ctx.source_path,
                    location=cloc,
                )
            )

    @staticmethod
    def _parse_consume_target(item: object, loc: str, ctx: ParseContext) -> str | None:
        if isinstance(item, dict):
            emap = {str(k): v for k, v in item.items()}
            service = require_str(emap, "service", loc, ctx)
            op_id = require_str(emap, "operation_id", loc, ctx)
            if service is None or op_id is None:
                return None
            return make_endpoint_id(service, op_id)
        if isinstance(item, str) and ":" in item:
            service, op_id = item.split(":", maxsplit=1)
            if service.strip() and op_id.strip():
                return make_endpoint_id(service.strip(), op_id.strip())
        ctx.add_error(
            loc,
            "consumes entries must be {'service': ..., 'operation_id': ...} "
            "or 'Service:operation_id'.",
        )
        return None
