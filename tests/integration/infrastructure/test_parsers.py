"""Integration tests for all four deterministic artifact format parsers."""

import json
from pathlib import Path

from reality_check.application.ports import ArtifactSource
from reality_check.domain.enums import ArtifactKind, EdgeType, NodeType, SchemaKind
from reality_check.domain.nodes import Endpoint, SchemaProperty
from reality_check.infrastructure.parsers.domain_model_parser import DomainModelParser
from reality_check.infrastructure.parsers.openapi_parser import OpenAPIParser
from reality_check.infrastructure.parsers.standard_vocab_parser import StandardVocabParser
from reality_check.infrastructure.parsers.ui_catalog_parser import UICatalogParser

EXAMPLES_DIR = Path(__file__).resolve().parents[3] / "examples" / "ecommerce" / "ingest"


def test_domain_model_parser_parses_sample_yaml_and_rejects_bad_input() -> None:
    parser = DomainModelParser()
    raw = (EXAMPLES_DIR / "domain_model.yaml").read_text(encoding="utf-8")
    outcome = parser.parse(ArtifactSource(ArtifactKind.DOMAIN_MODEL, "domain_model.yaml", raw))
    assert outcome.errors == ()
    node_types = {p.node.node_type for p in outcome.nodes}
    assert node_types == {
        NodeType.DOMAIN_ENTITY,
        NodeType.ATTRIBUTE,
        NodeType.TERM_ALIAS,
        NodeType.BUSINESS_RULE,
    }
    edge_types = {p.edge.edge_type for p in outcome.edges}
    assert {
        EdgeType.HAS_ATTRIBUTE,
        EdgeType.RELATES_TO,
        EdgeType.REFERS_TO,
        EdgeType.MAPPED_TO_STANDARD,
        EdgeType.APPLIES_TO,
    } == edge_types

    bad = parser.parse(ArtifactSource(ArtifactKind.DOMAIN_MODEL, "bad.yaml", "entities: []"))
    assert len(bad.errors) == 1
    assert bad.errors[0].code == "SCHEMA_VALIDATION_ERROR"


def test_standard_vocab_parser_supports_jsonld_and_manifest_json() -> None:
    parser = StandardVocabParser()
    raw_ld = (EXAMPLES_DIR / "schema_org_ecommerce.jsonld").read_text(encoding="utf-8")
    ld_out = parser.parse(
        ArtifactSource(ArtifactKind.STANDARD_VOCAB, "schema_org_ecommerce.jsonld", raw_ld)
    )
    assert ld_out.errors == ()
    assert len(ld_out.nodes) == 7
    assert any(e.edge.edge_type is EdgeType.SUBCLASS_OF for e in ld_out.edges)

    manifest = json.dumps(
        {
            "vocabulary": "GS1",
            "version": "1.0",
            "concepts": [
                {"concept_id": "gs1:Item", "type_name": "Item", "description": "Base"},
                {
                    "concept_id": "gs1:TradeItem",
                    "type_name": "TradeItem",
                    "subclass_of": ["gs1:Item"],
                },
            ],
        }
    )
    json_out = parser.parse(ArtifactSource(ArtifactKind.STANDARD_VOCAB, "gs1.json", manifest))
    assert json_out.errors == ()
    assert len(json_out.nodes) == 2
    assert len(json_out.edges) == 1


def test_openapi_parser_handles_30_nullable_31_arrays_fallback_op_id_and_broken_ref() -> None:
    parser = OpenAPIParser()
    raw_v1 = (EXAMPLES_DIR / "orders_catalog_api.yaml").read_text(encoding="utf-8")
    out = parser.parse(ArtifactSource(ArtifactKind.OPENAPI, "orders_catalog_api.yaml", raw_v1))
    assert out.errors == ()
    props = [p.node for p in out.nodes if isinstance(p.node, SchemaProperty)]
    subtitle = next(p for p in props if p.name == "subtitle")
    assert subtitle.prop_type == "string|null"
    status_prop = next(p for p in props if p.name == "status")
    assert "shipped" in status_prop.enum_values
    assert all(e.edge.verified is True for e in out.edges if e.edge.verified is not None)

    # OpenAPI 3.0 nullable: true + omitted operationId + inline schema
    spec_30 = """
openapi: "3.0.3"
info:
  title: "Cart API"
  version: "1.0.0"
paths:
  /carts/{cartId}:
    get:
      summary: "Fetch cart"
      responses:
        "200":
          description: "OK"
          content:
            application/json:
              schema:
                type: "object"
                properties:
                  coupon:
                    type: "string"
                    nullable: true
"""
    out_30 = parser.parse(ArtifactSource(ArtifactKind.OPENAPI, "cart_30.yaml", spec_30))
    assert out_30.errors == ()
    endpoints = [p.node for p in out_30.nodes if isinstance(p.node, Endpoint)]
    assert endpoints[0].operation_id == "get_carts_cartid"
    props_30 = [p.node for p in out_30.nodes if isinstance(p.node, SchemaProperty)]
    assert props_30[0].prop_type == "string|null"
    assert any(
        p.node.node_type is NodeType.SCHEMA_DTO and p.node.schema_type is SchemaKind.RESPONSE  # type: ignore[union-attr]
        for p in out_30.nodes
    )

    # Broken $ref fails fast
    bad_ref = """
openapi: "3.1.0"
info:
  title: "Broken"
  version: "1.0.0"
paths:
  /x:
    get:
      responses:
        "200":
          description: "OK"
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/MissingDTO"
"""
    bad_out = parser.parse(ArtifactSource(ArtifactKind.OPENAPI, "bad_ref.yaml", bad_ref))
    assert len(bad_out.errors) == 1
    assert "MissingDTO" in bad_out.errors[0].message


def test_ui_catalog_parser_handles_canonical_and_storybook_exports() -> None:
    parser = UICatalogParser()
    raw = (EXAMPLES_DIR / "ui_catalog.json").read_text(encoding="utf-8")
    out = parser.parse(ArtifactSource(ArtifactKind.UI_CATALOG, "ui_catalog.json", raw))
    assert out.errors == ()
    assert len(out.nodes) == 4
    assert any(e.edge.edge_type is EdgeType.RENDERS and e.edge.verified is True for e in out.edges)
    assert any(e.edge.edge_type is EdgeType.CONSUMES and e.edge.verified is True for e in out.edges)

    storybook = json.dumps(
        {
            "entries": {
                "catalog-productcard--default": {
                    "title": "Catalog/ProductCard",
                    "importPath": "./src/ProductCard.stories.tsx",
                    "description": "Storybook export",
                    "argTypes": {"productId": {"control": "text"}},
                    "parameters": {
                        "domain": {
                            "renders": ["Product"],
                            "consumes": ["Commerce Core API:getProductById"],
                        }
                    },
                }
            }
        }
    )
    sb_out = parser.parse(ArtifactSource(ArtifactKind.UI_CATALOG, "index.json", storybook))
    assert sb_out.errors == ()
    assert len(sb_out.nodes) == 1
    assert len(sb_out.edges) == 2
