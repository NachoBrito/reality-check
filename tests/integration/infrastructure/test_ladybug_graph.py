"""Offline integration tests for LadybugGraphRepository (:memory: and temp .lbdb)."""

from pathlib import Path

import ladybug as lb
import pytest

from reality_check.application.ports import ValidatedBatch
from reality_check.domain.edges import GraphEdge, make_edge_id
from reality_check.domain.enums import (
    CoverageLevel,
    EdgeType,
    LifecycleStatus,
    RuleSeverity,
    SchemaKind,
    TraversalDirection,
)
from reality_check.domain.nodes import (
    Attribute,
    BusinessRule,
    DomainEntity,
    Endpoint,
    SchemaDTO,
    SchemaProperty,
    Service,
    StandardConcept,
    TermAlias,
    UIComponent,
    make_attribute_id,
    make_business_rule_id,
    make_domain_entity_id,
    make_endpoint_id,
    make_schema_dto_id,
    make_schema_property_id,
    make_service_id,
    make_standard_concept_id,
    make_term_alias_id,
    make_ui_component_id,
)
from reality_check.domain.query import TraversalQuery
from reality_check.infrastructure.ladybug_graph import LadybugGraphRepository


def _full_sample_batch() -> ValidatedBatch:
    p_id = make_domain_entity_id("Product")
    a_id = make_attribute_id("Product", "sku")
    al_id = make_term_alias_id("SKU", "PRD")
    r_id = make_business_rule_id("BR-1")
    std_id = make_standard_concept_id("Schema.org", "schema:Product")
    svc_id = make_service_id("Catalog")
    ep_id = make_endpoint_id("Catalog", "getProduct")
    ep_legacy_id = make_endpoint_id("Catalog", "oldOp")
    dto_id = make_schema_dto_id("Catalog", SchemaKind.SHARED, "ProductDTO")
    prop_id = make_schema_property_id("Catalog", SchemaKind.SHARED, "ProductDTO", "sku")
    ui_id = make_ui_component_id("@ui/ProductCard", "ProductCard")
    ui_unmapped_id = make_ui_component_id("@ui/Footer", "Footer")

    nodes = (
        DomainEntity(p_id, "e1", "Product", "Sellable item", "Catalog", (1.0, 0.0), "embed-v1"),
        Attribute(a_id, "a1", "Product", "sku", "string", True, "SKU code"),
        TermAlias(al_id, "SKU", "PRD", "glossary", (0.9, 0.1), "embed-v1"),
        BusinessRule(r_id, "BR-1", "SKU must be unique", RuleSeverity.ERROR),
        StandardConcept(
            std_id, "schema:Product", "Schema.org", "Product", "28.1", "Schema product"
        ),
        Service(svc_id, "Catalog", "1.0.0", "https://api.local", "core", LifecycleStatus.ACTIVE),
        Endpoint(
            ep_id,
            "Catalog",
            "getProduct",
            "GET",
            "/products/{id}",
            "Get",
            "Fetch",
            LifecycleStatus.ACTIVE,
            (0.8, 0.2),
            "embed-v1",
        ),
        Endpoint(ep_legacy_id, "Catalog", "oldOp", "GET", "/old", "Old", ""),
        SchemaDTO(dto_id, "Catalog", "ProductDTO", SchemaKind.SHARED, '{"type":"object"}'),
        SchemaProperty(prop_id, dto_id, "sku", "string", True, ("A", "B")),
        UIComponent(ui_id, "ProductCard", "@ui/ProductCard", "Card", "{}", (0.7, 0.3), "embed-v1"),
        UIComponent(ui_unmapped_id, "Footer", "@ui/Footer", "Footer", "{}"),
    )
    edges = (
        GraphEdge(
            make_edge_id(EdgeType.HAS_ATTRIBUTE, p_id, a_id), EdgeType.HAS_ATTRIBUTE, p_id, a_id
        ),
        GraphEdge(
            make_edge_id(EdgeType.REFERS_TO, al_id, p_id),
            EdgeType.REFERS_TO,
            al_id,
            p_id,
            confidence=0.95,
        ),
        GraphEdge(make_edge_id(EdgeType.APPLIES_TO, r_id, p_id), EdgeType.APPLIES_TO, r_id, p_id),
        GraphEdge(
            make_edge_id(EdgeType.MAPPED_TO_STANDARD, p_id, std_id),
            EdgeType.MAPPED_TO_STANDARD,
            p_id,
            std_id,
        ),
        GraphEdge(make_edge_id(EdgeType.EXPOSES, svc_id, ep_id), EdgeType.EXPOSES, svc_id, ep_id),
        GraphEdge(
            make_edge_id(EdgeType.EXPOSES, svc_id, ep_legacy_id),
            EdgeType.EXPOSES,
            svc_id,
            ep_legacy_id,
        ),
        GraphEdge(
            make_edge_id(EdgeType.RETURNS, ep_id, dto_id, "200"),
            EdgeType.RETURNS,
            ep_id,
            dto_id,
            discriminator="200",
            status_code="200",
        ),
        GraphEdge(
            make_edge_id(EdgeType.HAS_PROPERTY, dto_id, prop_id),
            EdgeType.HAS_PROPERTY,
            dto_id,
            prop_id,
        ),
        GraphEdge(
            make_edge_id(EdgeType.IMPLEMENTS, dto_id, p_id),
            EdgeType.IMPLEMENTS,
            dto_id,
            p_id,
            verified=True,
            coverage=CoverageLevel.FULL,
        ),
        GraphEdge(
            make_edge_id(EdgeType.MAPS_TO, prop_id, a_id),
            EdgeType.MAPS_TO,
            prop_id,
            a_id,
            verified=True,
        ),
        GraphEdge(
            make_edge_id(EdgeType.READS, ep_id, p_id, "get"),
            EdgeType.READS,
            ep_id,
            p_id,
            discriminator="get",
            verified=True,
            operation="get",
        ),
        GraphEdge(
            make_edge_id(EdgeType.RENDERS, ui_id, p_id),
            EdgeType.RENDERS,
            ui_id,
            p_id,
            verified=True,
        ),
        GraphEdge(
            make_edge_id(EdgeType.CONSUMES, ui_id, ep_id),
            EdgeType.CONSUMES,
            ui_id,
            ep_id,
            verified=True,
        ),
    )
    return ValidatedBatch(
        nodes=nodes,
        edges=edges,
        service_endpoints=(("Catalog", (ep_id, ep_legacy_id)),),
    )


def test_ladybug_roundtrip_idempotency_deprecation_stage2_and_embeddings(tmp_path: Path) -> None:
    db_file = str(tmp_path / "knowledge_graph.lbdb")
    batch = _full_sample_batch()

    with LadybugGraphRepository(db_file) as repo:
        delta1 = repo.apply_ingestion_batch(batch)
        assert sum(c.created for _, c in delta1.node_counts) == 12
        assert sum(c.created for _, c in delta1.edge_counts) == 13
        assert delta1.verified_created == 5

        # Idempotent re-run -> 0 created, 0 updated
        delta2 = repo.apply_ingestion_batch(batch)
        assert sum(c.created for _, c in delta2.node_counts) == 0
        assert sum(c.updated for _, c in delta2.node_counts) == 0
        assert sum(c.created for _, c in delta2.edge_counts) == 0
        assert sum(c.updated for _, c in delta2.edge_counts) == 0

        # Embeddings loaded for all 4 searchable types
        embs = repo.load_embeddings(())
        assert len(embs) == 4

        # Stage 2 inferred link on unmapped Footer + attempt to downgrade verified ProductCard
        footer_id = make_ui_component_id("@ui/Footer", "Footer")
        p_id = make_domain_entity_id("Product")
        card_id = make_ui_component_id("@ui/ProductCard", "ProductCard")
        inferred = (
            GraphEdge(
                make_edge_id(EdgeType.RENDERS, footer_id, p_id),
                EdgeType.RENDERS,
                footer_id,
                p_id,
                verified=False,
                confidence=0.65,
            ),
            GraphEdge(
                make_edge_id(EdgeType.RENDERS, card_id, p_id),
                EdgeType.RENDERS,
                card_id,
                p_id,
                verified=False,
                confidence=0.2,
            ),
        )
        inf_delta = repo.apply_inferred_links(inferred)
        assert inf_delta.created == 1
        assert inf_delta.unchanged == 1  # verified edge protected

        # Re-running Stage 2 with higher confidence updates idempotently
        inf_delta2 = repo.apply_inferred_links(
            (
                GraphEdge(
                    make_edge_id(EdgeType.RENDERS, footer_id, p_id),
                    EdgeType.RENDERS,
                    footer_id,
                    p_id,
                    verified=False,
                    confidence=0.81,
                ),
            )
        )
        assert inf_delta2.updated == 1

        # Alias lookup and traversal filtering
        aliases = repo.find_aliases("sku", context="PRD")
        assert len(aliases) == 1
        assert aliases[0].entity.canonical_name == "Product"

        trav_verified = repo.traverse(
            TraversalQuery(
                start_node_ids=(p_id,),
                direction=TraversalDirection.INCOMING,
                max_hops=1,
                verified_only=True,
            )
        )
        assert footer_id not in trav_verified.evidence_node_ids
        assert card_id in trav_verified.evidence_node_ids

    # Re-open persisted file and deprecate oldOp while preserving Product embedding
    with LadybugGraphRepository(db_file) as repo_reopened:
        p_id = make_domain_entity_id("Product")
        ep_id = make_endpoint_id("Catalog", "getProduct")
        v2_batch = ValidatedBatch(
            nodes=(DomainEntity(p_id, "e1", "Product", "Sellable item", "Catalog"),),
            edges=(),
            service_endpoints=(("Catalog", (ep_id,)),),
        )
        delta_v2 = repo_reopened.apply_ingestion_batch(v2_batch)
        assert len(delta_v2.deprecated_endpoints) == 1
        assert delta_v2.deprecated_endpoints[0].operation_id == "oldOp"
        # Existing embedding preserved when incoming node has embedding=None
        persisted_product = repo_reopened.get_node(p_id)
        assert isinstance(persisted_product, DomainEntity)
        assert persisted_product.embedding is not None
        assert len(persisted_product.embedding) == 2


def test_ladybug_read_only_mode_and_load_all_nodes_and_edges(tmp_path: Path) -> None:
    db_file = str(tmp_path / "readonly.lbdb")
    batch = _full_sample_batch()
    with LadybugGraphRepository(db_file) as writer:
        writer.apply_ingestion_batch(batch)

    with LadybugGraphRepository(db_file, read_only=True) as reader:
        nodes, edges = reader.load_all_nodes_and_edges()
        assert len(nodes) == 12
        assert len(edges) == 13
        assert [n.node_id for n in nodes] == sorted(n.node_id for n in nodes)
        assert [e.edge_id for e in edges] == sorted(e.edge_id for e in edges)

        # Write operations are rejected at the storage engine level in read-only mode
        with pytest.raises(RuntimeError):
            reader.apply_ingestion_batch(batch)

    # Empty initialized DB is valid in read-only mode
    empty_db = str(tmp_path / "empty.lbdb")
    with LadybugGraphRepository(empty_db):
        pass
    with LadybugGraphRepository(empty_db, read_only=True) as empty_reader:
        assert empty_reader.load_all_nodes_and_edges() == ((), ())


def test_ladybug_read_only_fail_fast_on_invalid_paths_and_schema(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="filesystem path"):
        LadybugGraphRepository(":memory:", read_only=True)

    with pytest.raises(FileNotFoundError, match="not found"):
        LadybugGraphRepository(str(tmp_path / "missing.lbdb"), read_only=True)

    with pytest.raises(ValueError, match="readable file"):
        LadybugGraphRepository(str(tmp_path), read_only=True)

    # Corrupt non-database file fails fast
    corrupt = tmp_path / "corrupt.lbdb"
    corrupt.write_text("not a ladybug db", encoding="utf-8")
    with pytest.raises(RuntimeError):
        LadybugGraphRepository(str(corrupt), read_only=True)

    # Valid LadybugDB file missing KgMeta schema_version fails fast
    uninit = str(tmp_path / "uninit.lbdb")
    raw_db = lb.Database(uninit)
    raw_db.close()
    with pytest.raises((RuntimeError, ValueError)):
        LadybugGraphRepository(uninit, read_only=True)
