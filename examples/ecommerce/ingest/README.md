# E-Commerce Knowledge Graph Sample Bundle

This directory contains a self-contained e-commerce artifact bundle used to populate a local `reality-check` knowledge graph. Together, the files build a unified two-plane property graph linking UI components, OpenAPI contracts, canonical domain entities, informal Product Requirements Document (PRD) terminology, business rules, and Schema.org standard concepts.

Ingesting the v1 baseline bundle produces **49 nodes** and **65 edges** (including **18 verified Stage 1 cross-layer links**). Ingesting the companion v2 OpenAPI file demonstrates incremental updates and endpoint deprecation tracking.

## Included Files

| File | CLI Flag | Plane | Role in the Knowledge Graph |
| :--- | :--- | :--- | :--- |
| [`schema_org_ecommerce.jsonld`](schema_org_ecommerce.jsonld) | `--standard-vocab` | Domain & Semantic | Defines 7 `StandardConcept` nodes from Schema.org v28.1 and their `SUBCLASS_OF` hierarchy. |
| [`domain_model.yaml`](domain_model.yaml) | `--domain` | Domain & Semantic | Defines 5 `DomainEntity` nodes, 10 `Attribute` nodes, 4 inter-entity `RELATES_TO` edges, 4 `TermAlias` nodes, 2 `BusinessRule` nodes, and 4 `MAPPED_TO_STANDARD` links. |
| [`orders_catalog_api.yaml`](orders_catalog_api.yaml) | `--openapi` | Technical Implementation | Defines the `Commerce Core API` v1.0.0 `Service`, 4 `Endpoint` nodes, 4 `SchemaDTO` nodes, 8 `SchemaProperty` nodes, and verified `READS`, `WRITES`, `IMPLEMENTS`, and `MAPS_TO` links via `x-domain-*` extensions. |
| [`orders_catalog_api_v2.yaml`](orders_catalog_api_v2.yaml) | `--openapi` | Technical Implementation | Incremental v2.0.0 contract for `Commerce Core API` that updates `getProductById` metadata and removes `cancelOrderLegacy`, causing ingestion to mark that endpoint `deprecated`. |
| [`ui_catalog.json`](ui_catalog.json) | `--ui-catalog` | Technical Implementation | Defines 4 `UIComponent` nodes and verified `RENDERS` and `CONSUMES` edges to domain entities and API endpoints. |

## Knowledge Graph Overview

The flowchart below shows how all four v1 artifact categories connect across the **Technical Implementation Plane** and the **Domain & Semantic Plane** (for readability, individual `Attribute` and `SchemaProperty` nodes and their `MAPS_TO` links are detailed in the tables below).

```mermaid
flowchart TB
    subgraph TechnicalPlane["Technical Implementation Plane"]
        subgraph UI["UI Component Catalog (ui_catalog.json)"]
            ui_product_card["ProductCard"]
            ui_cart_drawer["CartDrawer"]
            ui_checkout_form["CheckoutForm"]
            ui_promo_banner["PromoBanner (unmapped)"]
        end

        subgraph API["Service & Endpoints (orders_catalog_api.yaml / v2)"]
            svc_commerce["Commerce Core API (v1.0.0 -> v2.0.0)"]
            ep_get_product["getProductById: GET /products/{productId}"]
            ep_create_order["createOrder: POST /orders"]
            ep_cancel_legacy["cancelOrderLegacy: POST /orders/{orderId}/legacy-cancel (deprecated in v2)"]
            ep_health["getHealth: GET /health (unmapped)"]
        end

        subgraph DTOs["Schema DTOs (orders_catalog_api.yaml)"]
            dto_product["ProductResponse (shared)"]
            dto_create_order["CreateOrderRequest (shared)"]
            dto_order["OrderResponse (shared)"]
            dto_health["getHealth_response_200 (inline, unmapped)"]
        end
    end

    subgraph DomainPlane["Domain & Semantic Plane"]
        subgraph Aliases["Term Aliases - PRD (domain_model.yaml)"]
            alias_item["item (0.92)"]
            alias_sku["SKU (0.98)"]
            alias_basket["basket (0.95)"]
            alias_buyer["buyer (0.96)"]
        end

        subgraph Rules["Business Rules (domain_model.yaml)"]
            rule_order["BR-ORDER-001 [error]: No cancel after shipped"]
            rule_cart["BR-CART-001 [warning]: Non-negative subtotal"]
        end

        subgraph Entities["Canonical Domain Entities (domain_model.yaml)"]
            ent_product["Product (Catalog)"]
            ent_cart["Cart (Cart)"]
            ent_order["Order (Orders)"]
            ent_customer["Customer (Identity)"]
            ent_payment["Payment (Payments, unmapped)"]
        end

        subgraph Standards["Standard Vocabulary - Schema.org v28.1 (schema_org_ecommerce.jsonld)"]
            std_thing["schema:Thing"]
            std_intangible["schema:Intangible"]
            std_product["schema:Product"]
            std_order["schema:Order"]
            std_person["schema:Person"]
            std_payment["schema:PaymentMethod"]
            std_offer["schema:Offer (unmapped)"]
        end
    end

    %% UI -> Endpoints (CONSUMES)
    ui_product_card -->|CONSUMES| ep_get_product
    ui_checkout_form -->|CONSUMES| ep_create_order

    %% UI -> Domain Entities (RENDERS)
    ui_product_card -->|RENDERS| ent_product
    ui_cart_drawer -->|RENDERS| ent_cart
    ui_checkout_form -->|RENDERS| ent_order
    ui_checkout_form -->|RENDERS| ent_customer

    %% Service -> Endpoints (EXPOSES)
    svc_commerce -->|EXPOSES| ep_get_product
    svc_commerce -->|EXPOSES| ep_create_order
    svc_commerce -->|EXPOSES| ep_cancel_legacy
    svc_commerce -->|EXPOSES| ep_health

    %% Endpoints -> DTOs (ACCEPTS / RETURNS)
    ep_get_product -->|"RETURNS (200)"| dto_product
    ep_create_order -->|ACCEPTS| dto_create_order
    ep_create_order -->|"RETURNS (201)"| dto_order
    ep_cancel_legacy -->|"RETURNS (200)"| dto_order
    ep_health -->|"RETURNS (200)"| dto_health

    %% Endpoints -> Domain Entities (READS / WRITES)
    ep_get_product -->|"READS (get)"| ent_product
    ep_create_order -->|"WRITES (create)"| ent_order
    ep_cancel_legacy -->|"WRITES (cancel)"| ent_order

    %% DTOs -> Domain Entities (IMPLEMENTS)
    dto_product -->|"IMPLEMENTS (full)"| ent_product
    dto_create_order -->|"IMPLEMENTS (partial)"| ent_order
    dto_order -->|"IMPLEMENTS (full)"| ent_order

    %% Aliases -> Domain Entities (REFERS_TO)
    alias_item -->|REFERS_TO| ent_product
    alias_sku -->|REFERS_TO| ent_product
    alias_basket -->|REFERS_TO| ent_cart
    alias_buyer -->|REFERS_TO| ent_customer

    %% Business Rules -> Domain Entities (APPLIES_TO)
    rule_order -->|APPLIES_TO| ent_order
    rule_cart -->|APPLIES_TO| ent_cart

    %% Domain Entity Relationships (RELATES_TO)
    ent_order -->|"CONTAINS (many-to-many)"| ent_product
    ent_order -->|"PLACED_BY (many-to-one)"| ent_customer
    ent_cart -->|"HOLDS (many-to-many)"| ent_product
    ent_order -->|"SETTLED_BY (one-to-many)"| ent_payment

    %% Domain Entities -> Standard Concepts (MAPPED_TO_STANDARD)
    ent_product -->|MAPPED_TO_STANDARD| std_product
    ent_order -->|MAPPED_TO_STANDARD| std_order
    ent_customer -->|MAPPED_TO_STANDARD| std_person
    ent_payment -->|MAPPED_TO_STANDARD| std_payment

    %% Standard Concept Hierarchy (SUBCLASS_OF)
    std_intangible -->|SUBCLASS_OF| std_thing
    std_product -->|SUBCLASS_OF| std_thing
    std_person -->|SUBCLASS_OF| std_thing
    std_offer -->|SUBCLASS_OF| std_intangible
    std_order -->|SUBCLASS_OF| std_intangible
    std_payment -->|SUBCLASS_OF| std_intangible

    classDef unmapped stroke-dasharray: 5 5
    classDef deprecated stroke-dasharray: 3 3
    class ui_promo_banner,ep_health,dto_health,ent_payment,std_offer unmapped
    class ep_cancel_legacy deprecated
```

## Detailed Graph Breakdown

### Domain & Semantic Plane

#### Entities, Attributes, and Standard Concepts (`domain_model.yaml` + `schema_org_ecommerce.jsonld`)

| DomainEntity | Bounded Context | Attributes (`HAS_ATTRIBUTE`) | Standard Concept (`MAPPED_TO_STANDARD`) |
| :--- | :--- | :--- | :--- |
| `Product` | `Catalog` | `product_id` (`uuid`), `sku` (`string`), `price_cents` (`integer`) | `schema:Product` (`SUBCLASS_OF` `schema:Thing`) |
| `Cart` | `Cart` | `cart_id` (`uuid`), `subtotal_cents` (`integer`) | — |
| `Order` | `Orders` | `order_id` (`uuid`), `status` (`enum`) | `schema:Order` (`SUBCLASS_OF` `schema:Intangible` -> `schema:Thing`) |
| `Customer` | `Identity` | `customer_id` (`uuid`), `email` (`string`) | `schema:Person` (`SUBCLASS_OF` `schema:Thing`) |
| `Payment` | `Payments` | `payment_id` (`uuid`) | `schema:PaymentMethod` (`SUBCLASS_OF` `schema:Intangible` -> `schema:Thing`) |

`schema_org_ecommerce.jsonld` also defines `schema:Offer` (`SUBCLASS_OF` `schema:Intangible`), which is not yet mapped to a domain entity.

#### Domain Relationships, Aliases, and Rules (`domain_model.yaml`)

- **Inter-entity relationships (`RELATES_TO`):**
  - `Order` —`CONTAINS` (`many-to-many`)→ `Product`
  - `Order` —`PLACED_BY` (`many-to-one`)→ `Customer`
  - `Cart` —`HOLDS` (`many-to-many`)→ `Product`
  - `Order` —`SETTLED_BY` (`one-to-many`)→ `Payment`
- **PRD term aliases (`REFERS_TO`, source `ecommerce-glossary-v1`):**
  - `"item"` → `Product` (`0.92`), `"SKU"` → `Product` (`0.98`), `"basket"` → `Cart` (`0.95`), `"buyer"` → `Customer` (`0.96`)
- **Business rules (`APPLIES_TO`):**
  - `BR-ORDER-001` (`error`) → `Order`: *"An order cannot be cancelled once shipped."*
  - `BR-CART-001` (`warning`) → `Cart`: *"Cart subtotal must be non-negative before checkout."*

### Technical Implementation Plane

#### Schema Properties to Domain Attributes (`MAPS_TO`)

In addition to DTO-level `IMPLEMENTS` links, `orders_catalog_api.yaml` declares field-level `x-domain-attribute` annotations that create verified `MAPS_TO` edges from `SchemaProperty` to `Attribute`:

| SchemaDTO (`HAS_PROPERTY`) | SchemaProperty | Type | Required | Maps To (`MAPS_TO`) |
| :--- | :--- | :--- | :--- | :--- |
| `ProductResponse` | `product_id` | `string` | Yes | `Product.product_id` |
| `ProductResponse` | `sku` | `string` | Yes | `Product.sku` |
| `ProductResponse` | `price_cents` | `integer` | Yes | `Product.price_cents` |
| `ProductResponse` | `subtitle` | `string\|null` | No | *(unmapped)* |
| `CreateOrderRequest` | `customer_id` | `string` | Yes | `Customer.customer_id` *(cross-entity)* |
| `OrderResponse` | `order_id` | `string` | Yes | `Order.order_id` |
| `OrderResponse` | `status` | `string` (`pending`, `paid`, `shipped`, `cancelled`) | Yes | `Order.status` |
| `getHealth_response_200` | `ok` | `boolean` | Yes | *(unmapped)* |

#### UI Components (`ui_catalog.json`)

| UIComponent | Library Path | Props | `RENDERS` | `CONSUMES` |
| :--- | :--- | :--- | :--- | :--- |
| `ProductCard` | `@acme/ui/catalog/ProductCard` | `productId` | `Product` | `Commerce Core API:getProductById` |
| `CartDrawer` | `@acme/ui/cart/CartDrawer` | `cartId` | `Cart` | — |
| `CheckoutForm` | `@acme/ui/checkout/CheckoutForm` | `customerId` | `Order`, `Customer` | `Commerce Core API:createOrder` |
| `PromoBanner` | `@acme/ui/marketing/PromoBanner` | `headline` | — *(unmapped)* | — |

### v1 Baseline Graph Counts

| Category | Breakdown | Total |
| :--- | :--- | :--- |
| **Nodes** | `Attribute` (10), `SchemaProperty` (8), `StandardConcept` (7), `DomainEntity` (5), `Endpoint` (4), `SchemaDTO` (4), `TermAlias` (4), `UIComponent` (4), `BusinessRule` (2), `Service` (1) | **49** |
| **Edges** | `HAS_ATTRIBUTE` (10), `HAS_PROPERTY` (8), `MAPS_TO` (6), `SUBCLASS_OF` (6), `EXPOSES` (4), `MAPPED_TO_STANDARD` (4), `REFERS_TO` (4), `RELATES_TO` (4), `RENDERS` (4), `RETURNS` (4), `IMPLEMENTS` (3), `APPLIES_TO` (2), `CONSUMES` (2), `WRITES` (2), `ACCEPTS` (1), `READS` (1) | **65** (18 verified cross-layer) |

## Intentional Coverage Gaps and v2 Evolution

The bundle includes deliberate gaps and lifecycle transitions to exercise unmapped-artifact reporting, Stage 2 LLM-assisted linking, and requirement assessment:

- **Unmapped domain entity:** `Payment` is defined in the domain model and linked to `Order` (`SETTLED_BY`) and `schema:PaymentMethod`, but has no API endpoint, DTO, or UI component implementing it.
- **UI-only entity:** `Cart` is rendered by `CartDrawer` and governed by `BR-CART-001`, but has no backend OpenAPI endpoints or DTOs in `Commerce Core API`.
- **Unmapped technical artifacts:** `getHealth` (`GET /health`), its inline `getHealth_response_200` DTO and `ok` property, the optional `ProductResponse.subtitle` property, and `PromoBanner` intentionally omit domain links.
- **Contract evolution (`orders_catalog_api_v2.yaml`):** Re-ingesting the v2 OpenAPI spec updates `Commerce Core API` to `version: 2.0.0` (`https://api.example-commerce.local/v2`), updates `getProductById`'s summary and description, and marks the removed `cancelOrderLegacy` endpoint as `status: "deprecated"` while preserving all verified edges on unchanged nodes.

## Usage

Run from the repository root to build the v1 knowledge graph:

```bash
uv run reality-check ingest \
  --db /tmp/reality-check-demo.lbdb \
  --standard-vocab examples/ecommerce/ingest/schema_org_ecommerce.jsonld \
  --domain examples/ecommerce/ingest/domain_model.yaml \
  --openapi examples/ecommerce/ingest/orders_catalog_api.yaml \
  --ui-catalog examples/ecommerce/ingest/ui_catalog.json
```

Apply the incremental v2 OpenAPI contract update to observe `cancelOrderLegacy` deprecation:

```bash
uv run reality-check ingest \
  --db /tmp/reality-check-demo.lbdb \
  --openapi examples/ecommerce/ingest/orders_catalog_api_v2.yaml
```

For full CLI options, Stage 2 linking, and query examples, see the [Knowledge Graph Ingestion User Guide](../../../docs/guides/knowledge-graph-ingestion.md) and the sample HTTP requests in [`../http/knowledge-graph.http`](../http/knowledge-graph.http) and [`../http/requirement-assessment.http`](../http/requirement-assessment.http).
