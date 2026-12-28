"""LadybugDB Cypher DDL definitions for schema_version = 1."""

LADYBUG_SCHEMA_VERSION = "1"

SCHEMA_DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE NODE TABLE IF NOT EXISTS KgMeta (
        meta_key STRING PRIMARY KEY,
        meta_value STRING
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS DomainEntity (
        node_id STRING PRIMARY KEY,
        entity_id STRING,
        canonical_name STRING,
        description STRING,
        bounded_context STRING,
        embedding FLOAT[],
        embedding_model STRING
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS Attribute (
        node_id STRING PRIMARY KEY,
        attribute_id STRING,
        entity_canonical_name STRING,
        name STRING,
        data_type STRING,
        required BOOLEAN,
        description STRING
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS TermAlias (
        node_id STRING PRIMARY KEY,
        term STRING,
        context STRING,
        source STRING,
        embedding FLOAT[],
        embedding_model STRING
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS BusinessRule (
        node_id STRING PRIMARY KEY,
        rule_id STRING,
        description STRING,
        severity STRING
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS StandardConcept (
        node_id STRING PRIMARY KEY,
        concept_id STRING,
        vocabulary STRING,
        type_name STRING,
        version STRING,
        description STRING
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS Service (
        node_id STRING PRIMARY KEY,
        name STRING,
        version STRING,
        base_url STRING,
        owner_team STRING,
        status STRING
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS Endpoint (
        node_id STRING PRIMARY KEY,
        service_name STRING,
        operation_id STRING,
        method STRING,
        path STRING,
        summary STRING,
        description STRING,
        status STRING,
        embedding FLOAT[],
        embedding_model STRING
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS SchemaDTO (
        node_id STRING PRIMARY KEY,
        service_name STRING,
        name STRING,
        schema_type STRING,
        json_schema STRING
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS SchemaProperty (
        node_id STRING PRIMARY KEY,
        schema_dto_id STRING,
        name STRING,
        prop_type STRING,
        required BOOLEAN,
        enum_values STRING[]
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS UIComponent (
        node_id STRING PRIMARY KEY,
        component_name STRING,
        library_path STRING,
        description STRING,
        props_schema STRING,
        embedding FLOAT[],
        embedding_model STRING
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS REFERS_TO (
        FROM TermAlias TO DomainEntity,
        edge_id STRING,
        confidence DOUBLE
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS RELATES_TO (
        FROM DomainEntity TO DomainEntity,
        edge_id STRING,
        relation_type STRING,
        cardinality STRING
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS HAS_ATTRIBUTE (
        FROM DomainEntity TO Attribute,
        edge_id STRING
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS MAPPED_TO_STANDARD (
        FROM DomainEntity TO StandardConcept,
        edge_id STRING
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS APPLIES_TO (
        FROM BusinessRule TO DomainEntity,
        edge_id STRING
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS SUBCLASS_OF (
        FROM StandardConcept TO StandardConcept,
        edge_id STRING
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS EXPOSES (
        FROM Service TO Endpoint,
        edge_id STRING
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS ACCEPTS (
        FROM Endpoint TO SchemaDTO,
        edge_id STRING
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS RETURNS (
        FROM Endpoint TO SchemaDTO,
        edge_id STRING,
        status_code STRING
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS HAS_PROPERTY (
        FROM SchemaDTO TO SchemaProperty,
        edge_id STRING
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS IMPLEMENTS (
        FROM SchemaDTO TO DomainEntity,
        edge_id STRING,
        coverage STRING,
        verified BOOLEAN,
        confidence DOUBLE
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS MAPS_TO (
        FROM SchemaProperty TO Attribute,
        edge_id STRING,
        verified BOOLEAN,
        confidence DOUBLE
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS READS (
        FROM Endpoint TO DomainEntity,
        edge_id STRING,
        operation STRING,
        verified BOOLEAN,
        confidence DOUBLE
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS WRITES (
        FROM Endpoint TO DomainEntity,
        edge_id STRING,
        operation STRING,
        verified BOOLEAN,
        confidence DOUBLE
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS RENDERS (
        FROM UIComponent TO DomainEntity,
        edge_id STRING,
        verified BOOLEAN,
        confidence DOUBLE
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS CONSUMES (
        FROM UIComponent TO Endpoint,
        edge_id STRING,
        verified BOOLEAN,
        confidence DOUBLE
    )
    """,
)
