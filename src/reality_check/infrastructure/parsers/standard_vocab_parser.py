"""Deterministic JSON/JSON-LD parser for Standard Vocabulary definitions (e.g., Schema.org)."""

from dataclasses import dataclass

from reality_check.application.ports import ArtifactSource, ParseOutcome
from reality_check.domain.edges import GraphEdge, make_edge_id
from reality_check.domain.enums import ArtifactKind, EdgeType
from reality_check.domain.nodes import StandardConcept, make_standard_concept_id
from reality_check.domain.validation import PendingEdge, PendingNode
from reality_check.infrastructure.parsers.loader import (
    ParseBuffer,
    ParseContext,
    as_list,
    as_mapping,
    begin_parse,
    optional_str,
    require_str,
)


@dataclass(frozen=True, slots=True)
class _VocabHeader:
    vocabulary: str
    version: str


def _extract_label_text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, dict):
        val = value.get("@value")
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _extract_parent_ids(raw_parents: object) -> list[str]:
    if raw_parents is None:
        return []
    items = raw_parents if isinstance(raw_parents, list) else [raw_parents]
    result: list[str] = []
    for item in items:
        if isinstance(item, str) and item.strip():
            result.append(item.strip())
        elif isinstance(item, dict):
            ref = item.get("@id")
            if isinstance(ref, str) and ref.strip():
                result.append(ref.strip())
    return result


class StandardVocabParser:
    """Parses Schema.org JSON-LD (@graph) and simplified JSON standard vocabularies."""

    @property
    def artifact_kind(self) -> ArtifactKind:
        return ArtifactKind.STANDARD_VOCAB

    def parse(self, source: ArtifactSource) -> ParseOutcome:
        payload, buf, err_outcome = begin_parse(source)
        if err_outcome is not None or payload is None or buf is None:
            return err_outcome or ParseOutcome()

        vocabulary = self._resolve_vocabulary(payload, buf.ctx)
        version = optional_str(payload, "version", "$", buf.ctx)
        if vocabulary is None:
            return buf.to_outcome()

        header = _VocabHeader(vocabulary=vocabulary, version=version)
        if "@graph" in payload:
            self._parse_jsonld_graph(payload["@graph"], header, buf)
        elif "concepts" in payload:
            self._parse_concept_manifest(payload["concepts"], header, buf)
        else:
            buf.ctx.add_error("$", "Standard vocabulary must contain '@graph' or 'concepts'.")

        return buf.to_outcome()

    def _resolve_vocabulary(self, payload: dict[str, object], ctx: ParseContext) -> str | None:
        vocab = payload.get("vocabulary")
        if isinstance(vocab, str) and vocab.strip():
            return vocab.strip()
        context = payload.get("@context")
        if isinstance(context, dict) and "schema" in context:
            return "Schema.org"
        ctx.add_error("$.vocabulary", "Field 'vocabulary' is required.")
        return None

    def _emit_concept_and_parents(
        self,
        concept: StandardConcept,
        parent_ids: list[str],
        loc: str,
        buf: ParseBuffer,
    ) -> None:
        buf.nodes.append(PendingNode(node=concept, source_file=buf.ctx.source_path, location=loc))
        for pidx, parent_cid in enumerate(parent_ids):
            parent_id = make_standard_concept_id(concept.vocabulary, parent_cid)
            buf.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(EdgeType.SUBCLASS_OF, concept.node_id, parent_id),
                        edge_type=EdgeType.SUBCLASS_OF,
                        source_id=concept.node_id,
                        target_id=parent_id,
                    ),
                    source_file=buf.ctx.source_path,
                    location=f"{loc}.parent[{pidx}]",
                )
            )

    def _parse_jsonld_graph(
        self,
        raw_graph: object,
        header: _VocabHeader,
        buf: ParseBuffer,
    ) -> None:
        items = as_list(raw_graph, "@graph", buf.ctx)
        if items is None:
            return
        if not items:
            buf.ctx.add_error("@graph", "Standard vocabulary '@graph' must not be empty.")
            return

        for idx, raw_item in enumerate(items):
            loc = f"@graph[{idx}]"
            entry = as_mapping(raw_item, loc, buf.ctx)
            if entry is None:
                continue
            concept_id = require_str(entry, "@id", loc, buf.ctx)
            type_name = _extract_label_text(entry.get("rdfs:label")) or _extract_label_text(
                entry.get("name")
            )
            if type_name is None:
                buf.ctx.add_error(f"{loc}.rdfs:label", "Concept requires 'rdfs:label' or 'name'.")
            description = _extract_label_text(entry.get("rdfs:comment")) or ""
            if concept_id is None or type_name is None:
                continue

            concept = StandardConcept(
                node_id=make_standard_concept_id(header.vocabulary, concept_id),
                concept_id=concept_id,
                vocabulary=header.vocabulary,
                type_name=type_name,
                version=header.version,
                description=description,
            )
            self._emit_concept_and_parents(
                concept, _extract_parent_ids(entry.get("rdfs:subClassOf")), loc, buf
            )

    def _parse_concept_manifest(
        self,
        raw_concepts: object,
        header: _VocabHeader,
        buf: ParseBuffer,
    ) -> None:
        items = as_list(raw_concepts, "concepts", buf.ctx)
        if items is None:
            return
        if not items:
            buf.ctx.add_error("concepts", "Standard vocabulary 'concepts' must not be empty.")
            return

        for idx, raw_item in enumerate(items):
            loc = f"concepts[{idx}]"
            entry = as_mapping(raw_item, loc, buf.ctx)
            if entry is None:
                continue
            concept_id = require_str(entry, "concept_id", loc, buf.ctx)
            type_name = require_str(entry, "type_name", loc, buf.ctx)
            description = optional_str(entry, "description", loc, buf.ctx)
            if concept_id is None or type_name is None:
                continue

            concept = StandardConcept(
                node_id=make_standard_concept_id(header.vocabulary, concept_id),
                concept_id=concept_id,
                vocabulary=header.vocabulary,
                type_name=type_name,
                version=header.version,
                description=description,
            )
            self._emit_concept_and_parents(
                concept, _extract_parent_ids(entry.get("subclass_of")), loc, buf
            )
