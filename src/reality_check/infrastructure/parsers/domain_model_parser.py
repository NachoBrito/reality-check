"""Deterministic YAML/JSON parser for the Domain Model (Semantic Object Model)."""

from reality_check.application.ports import ArtifactSource, ParseOutcome
from reality_check.domain.edges import GraphEdge, make_edge_id
from reality_check.domain.enums import ArtifactKind, EdgeType, RuleSeverity
from reality_check.domain.nodes import (
    Attribute,
    BusinessRule,
    DomainEntity,
    TermAlias,
    make_attribute_id,
    make_business_rule_id,
    make_domain_entity_id,
    make_standard_concept_id,
    make_term_alias_id,
)
from reality_check.domain.validation import PendingEdge, PendingNode
from reality_check.infrastructure.parsers.loader import (
    ParseBuffer,
    as_list,
    as_mapping,
    begin_parse,
    optional_float_unit,
    optional_str,
    require_bool,
    require_str,
)


class DomainModelParser:
    """Parses e-commerce Domain Model YAML/JSON files into validated domain bundles."""

    @property
    def artifact_kind(self) -> ArtifactKind:
        return ArtifactKind.DOMAIN_MODEL

    def parse(self, source: ArtifactSource) -> ParseOutcome:
        payload, buf, err_outcome = begin_parse(source)
        if err_outcome is not None or payload is None or buf is None:
            return err_outcome or ParseOutcome()

        self._parse_entities(payload, buf)
        self._parse_relationships(payload, buf)
        self._parse_aliases(payload, buf)
        self._parse_business_rules(payload, buf)
        return buf.to_outcome()

    def _parse_entities(self, payload: dict[str, object], buf: ParseBuffer) -> None:
        entities_list = as_list(payload.get("entities"), "entities", buf.ctx)
        if entities_list is None:
            return
        if not entities_list:
            buf.ctx.add_error("entities", "Domain model must declare at least one entity.")
            return

        for idx, item in enumerate(entities_list):
            loc = f"entities[{idx}]"
            entry = as_mapping(item, loc, buf.ctx)
            if entry is not None:
                self._parse_single_entity(entry, loc, buf)

    def _parse_single_entity(
        self,
        entry: dict[str, object],
        loc: str,
        buf: ParseBuffer,
    ) -> None:
        canonical_name = require_str(entry, "canonical_name", loc, buf.ctx)
        bounded_context = require_str(entry, "bounded_context", loc, buf.ctx)
        description = optional_str(entry, "description", loc, buf.ctx)
        if canonical_name is None or bounded_context is None:
            return

        node_id = make_domain_entity_id(canonical_name)
        entity_id = optional_str(entry, "id", loc, buf.ctx, default=node_id) or node_id
        buf.nodes.append(
            PendingNode(
                node=DomainEntity(
                    node_id=node_id,
                    entity_id=entity_id,
                    canonical_name=canonical_name,
                    description=description,
                    bounded_context=bounded_context,
                ),
                source_file=buf.ctx.source_path,
                location=loc,
            )
        )
        self._parse_entity_attributes(entry, canonical_name, loc, buf)
        self._parse_entity_standards(entry, node_id, loc, buf)

    def _parse_entity_attributes(
        self,
        entry: dict[str, object],
        entity_name: str,
        loc: str,
        buf: ParseBuffer,
    ) -> None:
        raw_attrs = entry.get("attributes")
        if raw_attrs is None:
            return
        attrs_list = as_list(raw_attrs, f"{loc}.attributes", buf.ctx)
        if attrs_list is None:
            return

        entity_node_id = make_domain_entity_id(entity_name)
        for aidx, raw_attr in enumerate(attrs_list):
            aloc = f"{loc}.attributes[{aidx}]"
            amap = as_mapping(raw_attr, aloc, buf.ctx)
            if amap is None:
                continue
            name = require_str(amap, "name", aloc, buf.ctx)
            data_type = require_str(amap, "data_type", aloc, buf.ctx)
            required = require_bool(amap, "required", aloc, buf.ctx)
            description = optional_str(amap, "description", aloc, buf.ctx)
            if name is None or data_type is None or required is None:
                continue

            attr_node_id = make_attribute_id(entity_name, name)
            attr_id = optional_str(amap, "id", aloc, buf.ctx, default=attr_node_id) or attr_node_id
            buf.nodes.append(
                PendingNode(
                    node=Attribute(
                        node_id=attr_node_id,
                        attribute_id=attr_id,
                        entity_canonical_name=entity_name,
                        name=name,
                        data_type=data_type,
                        required=required,
                        description=description,
                    ),
                    source_file=buf.ctx.source_path,
                    location=aloc,
                )
            )
            buf.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(EdgeType.HAS_ATTRIBUTE, entity_node_id, attr_node_id),
                        edge_type=EdgeType.HAS_ATTRIBUTE,
                        source_id=entity_node_id,
                        target_id=attr_node_id,
                    ),
                    source_file=buf.ctx.source_path,
                    location=aloc,
                )
            )

    def _parse_entity_standards(
        self,
        entry: dict[str, object],
        entity_node_id: str,
        loc: str,
        buf: ParseBuffer,
    ) -> None:
        raw_stds = entry.get("standard_concepts")
        if raw_stds is None:
            return
        stds_list = as_list(raw_stds, f"{loc}.standard_concepts", buf.ctx)
        if stds_list is None:
            return
        for sidx, raw_std in enumerate(stds_list):
            sloc = f"{loc}.standard_concepts[{sidx}]"
            smap = as_mapping(raw_std, sloc, buf.ctx)
            if smap is None:
                continue
            vocab = require_str(smap, "vocabulary", sloc, buf.ctx)
            concept_id = require_str(smap, "concept_id", sloc, buf.ctx)
            if vocab is None or concept_id is None:
                continue
            target_id = make_standard_concept_id(vocab, concept_id)
            buf.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(
                            EdgeType.MAPPED_TO_STANDARD, entity_node_id, target_id
                        ),
                        edge_type=EdgeType.MAPPED_TO_STANDARD,
                        source_id=entity_node_id,
                        target_id=target_id,
                    ),
                    source_file=buf.ctx.source_path,
                    location=sloc,
                )
            )

    def _parse_relationships(self, payload: dict[str, object], buf: ParseBuffer) -> None:
        raw_rels = payload.get("relationships")
        if raw_rels is None:
            return
        rels_list = as_list(raw_rels, "relationships", buf.ctx)
        if rels_list is None:
            return
        for idx, item in enumerate(rels_list):
            loc = f"relationships[{idx}]"
            rmap = as_mapping(item, loc, buf.ctx)
            if rmap is None:
                continue
            src = require_str(rmap, "source", loc, buf.ctx)
            tgt = require_str(rmap, "target", loc, buf.ctx)
            rel_type = require_str(rmap, "relation_type", loc, buf.ctx)
            cardinality = require_str(rmap, "cardinality", loc, buf.ctx)
            if src is None or tgt is None or rel_type is None or cardinality is None:
                continue
            src_id = make_domain_entity_id(src)
            tgt_id = make_domain_entity_id(tgt)
            buf.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(EdgeType.RELATES_TO, src_id, tgt_id, rel_type),
                        edge_type=EdgeType.RELATES_TO,
                        source_id=src_id,
                        target_id=tgt_id,
                        discriminator=rel_type,
                        relation_type=rel_type,
                        cardinality=cardinality,
                    ),
                    source_file=buf.ctx.source_path,
                    location=loc,
                )
            )

    def _parse_aliases(self, payload: dict[str, object], buf: ParseBuffer) -> None:
        raw_aliases = payload.get("aliases")
        if raw_aliases is None:
            return
        aliases_list = as_list(raw_aliases, "aliases", buf.ctx)
        if aliases_list is None:
            return
        for idx, item in enumerate(aliases_list):
            loc = f"aliases[{idx}]"
            amap = as_mapping(item, loc, buf.ctx)
            if amap is None:
                continue
            term = require_str(amap, "term", loc, buf.ctx)
            refers_to = require_str(amap, "refers_to", loc, buf.ctx)
            context = optional_str(amap, "context", loc, buf.ctx, default="default") or "default"
            source_ref = optional_str(amap, "source", loc, buf.ctx, default=buf.ctx.source_path)
            confidence = optional_float_unit(amap, "confidence", loc, buf.ctx, default=1.0)
            if term is None or refers_to is None:
                continue

            alias_id = make_term_alias_id(term, context)
            entity_id = make_domain_entity_id(refers_to)
            buf.nodes.append(
                PendingNode(
                    node=TermAlias(node_id=alias_id, term=term, context=context, source=source_ref),
                    source_file=buf.ctx.source_path,
                    location=loc,
                )
            )
            buf.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(EdgeType.REFERS_TO, alias_id, entity_id),
                        edge_type=EdgeType.REFERS_TO,
                        source_id=alias_id,
                        target_id=entity_id,
                        confidence=confidence,
                    ),
                    source_file=buf.ctx.source_path,
                    location=loc,
                )
            )

    def _parse_business_rules(self, payload: dict[str, object], buf: ParseBuffer) -> None:
        raw_rules = payload.get("business_rules")
        if raw_rules is None:
            return
        rules_list = as_list(raw_rules, "business_rules", buf.ctx)
        if rules_list is None:
            return
        for idx, item in enumerate(rules_list):
            loc = f"business_rules[{idx}]"
            rmap = as_mapping(item, loc, buf.ctx)
            if rmap is None:
                continue
            rule_id = require_str(rmap, "id", loc, buf.ctx)
            description = require_str(rmap, "description", loc, buf.ctx)
            sev_raw = require_str(rmap, "severity", loc, buf.ctx)
            if rule_id is None or description is None or sev_raw is None:
                continue
            try:
                severity = RuleSeverity(sev_raw.lower())
            except ValueError:
                buf.ctx.add_error(
                    f"{loc}.severity",
                    f"Invalid BusinessRule severity '{sev_raw}'; expected error, warning, or info.",
                )
                continue

            rule_node_id = make_business_rule_id(rule_id)
            buf.nodes.append(
                PendingNode(
                    node=BusinessRule(
                        node_id=rule_node_id,
                        rule_id=rule_id,
                        description=description,
                        severity=severity,
                    ),
                    source_file=buf.ctx.source_path,
                    location=loc,
                )
            )
            self._parse_rule_targets(rmap, rule_node_id, loc, buf)

    def _parse_rule_targets(
        self,
        rmap: dict[str, object],
        rule_node_id: str,
        loc: str,
        buf: ParseBuffer,
    ) -> None:
        raw_targets = rmap.get("applies_to")
        if raw_targets is None:
            return
        targets = as_list(raw_targets, f"{loc}.applies_to", buf.ctx)
        if targets is None:
            return
        for tidx, entity_name in enumerate(targets):
            tloc = f"{loc}.applies_to[{tidx}]"
            if not isinstance(entity_name, str) or not entity_name.strip():
                buf.ctx.add_error(tloc, "applies_to entries must be non-empty entity names.")
                continue
            entity_id = make_domain_entity_id(entity_name)
            buf.edges.append(
                PendingEdge(
                    edge=GraphEdge(
                        edge_id=make_edge_id(EdgeType.APPLIES_TO, rule_node_id, entity_id),
                        edge_type=EdgeType.APPLIES_TO,
                        source_id=rule_node_id,
                        target_id=entity_id,
                    ),
                    source_file=buf.ctx.source_path,
                    location=tloc,
                )
            )
