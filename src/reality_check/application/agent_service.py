"""Bounded streaming ReAct agentic chat service over MCP tools."""

import json
import logging
import re
import time
from collections.abc import Callable, Sequence

from reality_check.application.mcp_graph_service import (
    TOOL_GET_NODE,
    TOOL_RESOLVE_ALIAS,
    TOOL_SEARCH_NODES,
    TOOL_TRAVERSE_NEIGHBORHOOD,
)
from reality_check.application.ports import (
    AgentChatError,
    AgentChatLlmProvider,
    ChatModelTurnResult,
    McpServerClient,
    SkillRepository,
)
from reality_check.domain.assessment import GraphEvidence
from reality_check.domain.chat import (
    AgentTurnBounds,
    AgentTurnOutcome,
    ChatErrorCode,
    ChatMessage,
    ChatRole,
    ChatToolCall,
    UserChatPrompt,
    merge_graph_evidence,
    trim_conversation_history,
    truncate_tool_output,
)
from reality_check.domain.mcp import (
    McpToolCallResult,
    McpToolDefinition,
    resolve_qualified_tool_names,
)
from reality_check.domain.skills import format_skills_catalog_prompt

_LOGGER = logging.getLogger("reality_check")

SKILL_SERVER_ID = "agent_skills"
TOOL_ACTIVATE_SKILL = "activate_skill"
TOOL_READ_SKILL_RESOURCE = "read_skill_resource"
_RESERVED_SKILL_TOOLS: frozenset[str] = frozenset({TOOL_ACTIVATE_SKILL, TOOL_READ_SKILL_RESOURCE})
_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)
_OPEN_THINK_TAG = "<think>"
_CLOSE_THINK_TAG = "</think>"
_EMPTY_RETRY_PROMPT = (
    "Your previous reply had no visible answer or tool call. "
    "Issue the next required tool call or provide the grounded final answer now."
)
_MAX_TRUNCATED_CONTINUATIONS = 2
_MIN_MULTI_ALIAS_ENTITIES = 2
_MIN_TRAVERSALS_TO_DEDUPE = 2
_SUPERSEDED_TRAVERSAL_JSON = (
    '{"superseded":true,'
    '"note":"Superseded by a later kg_traverse_neighborhood call covering the same seeds."}'
)
_TRUNCATED_CONTINUE_PROMPT = (
    "Your previous reply reached the output length limit and stopped early. "
    "Continue from the exact stopping point. Do not repeat earlier text."
)
_WITHHELD_REPLY_PLACEHOLDER = "Incomplete answer withheld pending additional graph lookup."
_UNFINISHED_SEARCH_RETRY_PROMPT = (
    "Your search returned node summaries without graph edges. "
    "Search any remaining named targets from the user prompt first. "
    "After all searches finish, call kg_traverse_neighborhood with all matching node IDs "
    "in start_node_ids before you answer."
)

_BASE_SYSTEM_PROMPT = (
    "You are the Reality Check assistant. "
    "Answer questions about the organization's knowledge graph only. "
    "If a request is off-topic, mutates the graph, or targets scripts/, "
    "refuse it with zero tool calls. "
    'If the user omits the target concept or writes "it", '
    "ask one clarifying question with zero tool calls. "
    "Before any knowledge graph lookup, call activate_skill for domain-explorer "
    "and follow its workflow. "
    "Ground every answer in Knowledge Graph MCP tool outputs. "
    "Flag deprecated endpoints clearly. "
    "Separate verified links from inferred links (verified=false) "
    "with exact confidence decimals. "
    "Report absent concepts verbatim and never fabricate endpoints, schemas, "
    "rules, or UI components. "
    "When a filter excludes artifacts, omit them from your answer."
)


class _TurnTracker:
    """Mutable per-turn accumulator kept strictly local to one run_turn invocation."""

    def __init__(self, started_at: float) -> None:
        self.started_at = started_at
        self.evidence_parts: list[GraphEvidence] = []
        self.invoked_tools: list[str] = []
        self.activated_skills: set[str] = set()
        self.read_resources: set[tuple[str, str]] = set()
        self.resolved_alias_entities: set[str] = set()
        self.traversed_seed_ids: set[str] = set()
        self.has_untraversed_search_hits: bool = False
        self.completeness_retry_used: bool = False
        self.streamed_parts: list[str] = []
        self.final_response: str | None = None
        self.partial_response: str = ""
        self.continuation_count: int = 0
        self.turn_messages: list[ChatMessage] = []


def _strip_reasoning_text(text: str) -> str:
    """Remove leaked model thinking tags so chain-of-thought never pollutes answers or history."""
    folded = text.casefold()
    if _OPEN_THINK_TAG not in folded and _CLOSE_THINK_TAG not in folded:
        return text
    cleaned = _THINK_BLOCK_RE.sub("", text)
    close_idx = cleaned.casefold().rfind(_CLOSE_THINK_TAG)
    if close_idx != -1:
        cleaned = cleaned[close_idx + len(_CLOSE_THINK_TAG) :]
    open_idx = cleaned.casefold().find(_OPEN_THINK_TAG)
    if open_idx != -1:
        cleaned = cleaned[:open_idx]
    return cleaned.lstrip()


def _join_continued_response(prefix: str, suffix: str) -> str:
    if not prefix:
        return suffix
    if not suffix:
        return prefix
    if prefix[-1].isspace() or suffix[0].isspace():
        return f"{prefix}{suffix}"
    if suffix.startswith(("-", "*", "#", "|")):
        return f"{prefix}\n{suffix}"
    if suffix[0] in ".,;:)]}":
        return f"{prefix}{suffix}"
    return f"{prefix} {suffix}"


def _try_decode_json_dict(raw: str) -> dict[str, object] | None:
    try:
        decoded: object = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(decoded, dict):
        return None
    return {str(k): v for k, v in decoded.items()}


_REDUNDANT_NODE_PROPERTY_KEYS: frozenset[str] = frozenset(
    {
        "attribute_id",
        "canonical_name",
        "component_id",
        "component_name",
        "concept_id",
        "embedding_model",
        "endpoint_id",
        "entity_canonical_name",
        "entity_id",
        "json_schema",
        "library_path",
        "property_id",
        "props_schema",
        "rule_id",
        "schema_dto_id",
        "schema_id",
        "schema_type",
        "service_id",
        "service_name",
        "type_name",
        "version",
        "vocabulary",
    }
)
_COMPACT_EDGE_LIST_KEYS: frozenset[str] = frozenset({"edges", "incident_edges", "inferred_edges"})
_COMPACT_NODE_LIST_KEYS: frozenset[str] = frozenset({"nodes", "neighbor_nodes"})


def _is_empty_json_value(value: object) -> bool:
    if value is None:
        return True
    return isinstance(value, (str, list, dict)) and not value


def _compact_edge_dict(raw: object) -> object:
    if not isinstance(raw, dict) or not {"edge_type", "source", "target"}.issubset(raw):
        return raw
    edge: dict[str, object] = {
        "edge_type": raw["edge_type"],
        "source": raw["source"],
        "target": raw["target"],
    }
    for key in ("verified", "confidence"):
        value = raw.get(key)
        if value is not None:
            edge[key] = value
    props = raw.get("properties")
    if isinstance(props, dict) and props:
        edge["properties"] = props
    return edge


def _compact_node_dict(raw: object) -> object:
    if not isinstance(raw, dict) or not {"id", "node_type", "label"}.issubset(raw):
        return raw
    node: dict[str, object] = {
        "id": raw["id"],
        "node_type": raw["node_type"],
        "label": raw["label"],
    }
    status = raw.get("status")
    if status is not None:
        node["status"] = status
    props = raw.get("properties")
    if isinstance(props, dict):
        has_description = not _is_empty_json_value(props.get("description"))
        compacted_props = {
            str(key): val
            for key, val in props.items()
            if str(key) not in _REDUNDANT_NODE_PROPERTY_KEYS
            and not _is_empty_json_value(val)
            and not (str(key) == "summary" and has_description)
        }
        if compacted_props:
            node["properties"] = compacted_props
    return node


def _compact_wrapped_nodes(items: Sequence[object], keys: tuple[str, ...]) -> list[object]:
    compacted: list[object] = []
    for item in items:
        if not isinstance(item, dict):
            compacted.append(item)
            continue
        entry = dict(item)
        for key in keys:
            if key in entry:
                entry[key] = _compact_node_dict(entry[key])
        compacted.append(entry)
    return compacted


def _compact_payload_field(key: str, value: object) -> object:
    if key in _COMPACT_EDGE_LIST_KEYS and isinstance(value, list):
        return [_compact_edge_dict(item) for item in value]
    if key in _COMPACT_NODE_LIST_KEYS and isinstance(value, list):
        return [_compact_node_dict(item) for item in value]
    if key == "node" and isinstance(value, dict):
        return _compact_node_dict(value)
    if key == "hits" and isinstance(value, list):
        return _compact_wrapped_nodes(value, ("node",))
    if key == "matches" and isinstance(value, list):
        return _compact_wrapped_nodes(value, ("alias", "entity"))
    return value


def _compact_decoded_tool_payload(decoded: dict[str, object]) -> dict[str, object]:
    return {
        key: _compact_payload_field(key, value)
        for key, value in decoded.items()
        if key != "evidence"
    }


def _compact_tool_output_for_llm(raw_text: str) -> str:
    """Compact JSON tool output for the model and preserve the tool contract."""
    decoded = _try_decode_json_dict(raw_text)
    if decoded is None:
        return raw_text
    return json.dumps(
        _compact_decoded_tool_payload(decoded),
        separators=(",", ":"),
        sort_keys=False,
    )


def _string_set(raw: object) -> set[str]:
    if not isinstance(raw, list):
        return set()
    return {item for item in raw if isinstance(item, str) and item}


def _extract_resolved_alias_ids(decoded: dict[str, object]) -> set[str]:
    matches = decoded.get("matches")
    if not isinstance(matches, list):
        return set()
    entity_ids: set[str] = set()
    for match in matches:
        if not isinstance(match, dict):
            continue
        entity = match.get("entity")
        if isinstance(entity, dict):
            entity_id = entity.get("id")
            if isinstance(entity_id, str) and entity_id:
                entity_ids.add(entity_id)
    return entity_ids


def _has_untraversed_search_hits(decoded: dict[str, object]) -> bool:
    hits = decoded.get("hits")
    return decoded.get("edges_included") is False and isinstance(hits, list) and bool(hits)


def _inject_untraversed_resolved_entities(
    compacted: dict[str, object],
    missing: list[str],
    all_resolved: list[str],
) -> None:
    compacted["untraversed_resolved_entities"] = missing
    reminder = (
        f"This call omitted resolved entities {missing}. "
        f"Before you answer, call {TOOL_TRAVERSE_NEIGHBORHOOD} with "
        f"{all_resolved} in start_node_ids."
    )
    existing_next = compacted.get("next_step")
    if isinstance(existing_next, str) and existing_next:
        compacted["next_step"] = f"{existing_next} {reminder}"
    else:
        compacted["next_step"] = reminder


def _extract_traversal_seeds(msg: ChatMessage) -> set[str] | None:
    if msg.role is not ChatRole.TOOL or msg.tool_name != TOOL_TRAVERSE_NEIGHBORHOOD:
        return None
    decoded = _try_decode_json_dict(msg.content)
    if decoded is None:
        return None
    seeds = _string_set(decoded.get("seed_node_ids"))
    return seeds or None


def _compact_superseded_traversals_for_llm(
    turn_messages: list[ChatMessage],
) -> tuple[ChatMessage, ...]:
    """Replace superseded earlier traversal payloads in model inputs to save context tokens."""
    seeds_by_index = [
        (idx, seeds)
        for idx, msg in enumerate(turn_messages)
        if (seeds := _extract_traversal_seeds(msg)) is not None
    ]
    if len(seeds_by_index) < _MIN_TRAVERSALS_TO_DEDUPE:
        return tuple(turn_messages)

    superseded_indices: set[int] = set()
    covered_later: set[str] = set()
    for idx, seeds in reversed(seeds_by_index):
        if seeds <= covered_later:
            superseded_indices.add(idx)
        covered_later.update(seeds)

    if not superseded_indices:
        return tuple(turn_messages)
    return tuple(
        ChatMessage(
            role=msg.role,
            content=_SUPERSEDED_TRAVERSAL_JSON,
            tool_call_id=msg.tool_call_id,
            tool_name=msg.tool_name,
        )
        if idx in superseded_indices
        else msg
        for idx, msg in enumerate(turn_messages)
    )


def _record_kg_tool_state(
    raw_name: str,
    decoded: dict[str, object],
    compacted: dict[str, object],
    tracker: _TurnTracker,
) -> None:
    if raw_name == TOOL_RESOLVE_ALIAS:
        tracker.resolved_alias_entities.update(_extract_resolved_alias_ids(decoded))
        return
    if raw_name == TOOL_SEARCH_NODES:
        if _has_untraversed_search_hits(decoded):
            tracker.has_untraversed_search_hits = True
        return
    if raw_name == TOOL_GET_NODE:
        tracker.has_untraversed_search_hits = False
        return
    if raw_name == TOOL_TRAVERSE_NEIGHBORHOOD:
        tracker.has_untraversed_search_hits = False
        traversed = _string_set(decoded.get("seed_node_ids")) - _string_set(
            decoded.get("missing_seed_node_ids")
        )
        tracker.traversed_seed_ids.update(traversed)
        missing = sorted(tracker.resolved_alias_entities - tracker.traversed_seed_ids)
        if missing:
            _inject_untraversed_resolved_entities(
                compacted,
                missing,
                sorted(tracker.resolved_alias_entities),
            )


def _build_skill_tool_definitions() -> tuple[McpToolDefinition, ...]:
    activate_schema = json.dumps(
        {
            "type": "object",
            "properties": {"name": {"type": "string", "minLength": 1, "maxLength": 64}},
            "required": ["name"],
            "additionalProperties": False,
        },
        sort_keys=True,
    )
    read_schema = json.dumps(
        {
            "type": "object",
            "properties": {
                "skill_name": {"type": "string", "minLength": 1, "maxLength": 64},
                "relative_path": {"type": "string", "minLength": 1, "maxLength": 256},
            },
            "required": ["skill_name", "relative_path"],
            "additionalProperties": False,
        },
        sort_keys=True,
    )
    return (
        McpToolDefinition(
            server_id=SKILL_SERVER_ID,
            raw_name=TOOL_ACTIVATE_SKILL,
            qualified_name=TOOL_ACTIVATE_SKILL,
            description=(
                "Load the full Markdown instructions, tools, and read-only bundled resources "
                "for an available Agent Skill."
            ),
            input_schema_json=activate_schema,
        ),
        McpToolDefinition(
            server_id=SKILL_SERVER_ID,
            raw_name=TOOL_READ_SKILL_RESOURCE,
            qualified_name=TOOL_READ_SKILL_RESOURCE,
            description=(
                "Read a bundled text file under a skill's references/ or assets/ directory. "
                "Read required references/ files first to unlock the skill's "
                "knowledge graph tools."
            ),
            input_schema_json=read_schema,
        ),
    )


class AgentChatService:
    """Bounded streaming agent loop routing tool calls across MCP servers and Agent Skills."""

    def __init__(
        self,
        llm_provider: AgentChatLlmProvider,
        mcp_clients: tuple[McpServerClient, ...],
        skill_repository: SkillRepository | None = None,
        bounds: AgentTurnBounds | None = None,
    ) -> None:
        self._llm = llm_provider
        self._mcp_clients = mcp_clients
        self._skills = skill_repository
        self._bounds = bounds or AgentTurnBounds()
        self._tools, self._tool_routes = self._build_tool_registry()
        (
            self._all_skill_names,
            self._skill_allowed_tools,
            self._skill_required_refs,
            self._skill_resources,
        ) = self._load_skill_gate_maps()
        self._gated_tool_names: frozenset[str] = frozenset(
            name for allowed in self._skill_allowed_tools.values() for name in allowed
        )

    @property
    def bounds(self) -> AgentTurnBounds:
        return self._bounds

    @property
    def registered_tools(self) -> tuple[McpToolDefinition, ...]:
        return self._tools

    def _build_tool_registry(
        self,
    ) -> tuple[tuple[McpToolDefinition, ...], dict[str, tuple[McpServerClient, str]]]:
        raw_tools: list[McpToolDefinition] = []
        clients_by_id: dict[str, McpServerClient] = {}
        for client in self._mcp_clients:
            clients_by_id[client.server_id] = client
            try:
                raw_tools.extend(client.list_tools())
            except Exception as exc:  # noqa: BLE001 - isolate failing external MCP server
                _LOGGER.warning(
                    "event=mcp_server_error server_id=%s stage=list_tools error=%s",
                    client.server_id,
                    exc,
                )

        has_skills = self._skills is not None and bool(self._skills.list_skills())
        reserved = _RESERVED_SKILL_TOOLS if has_skills else frozenset()
        resolved = resolve_qualified_tool_names(tuple(raw_tools), reserved_names=reserved)
        routes = {
            tool.qualified_name: (clients_by_id[tool.server_id], tool.raw_name) for tool in resolved
        }
        all_tools = (*_build_skill_tool_definitions(), *resolved) if has_skills else resolved
        return all_tools, routes

    def _load_skill_gate_maps(
        self,
    ) -> tuple[
        frozenset[str],
        dict[str, frozenset[str]],
        dict[str, frozenset[str]],
        dict[str, frozenset[str]],
    ]:
        if self._skills is None:
            return frozenset(), {}, {}, {}
        all_names: set[str] = set()
        allowed_map: dict[str, frozenset[str]] = {}
        required_refs: dict[str, frozenset[str]] = {}
        all_resources: dict[str, frozenset[str]] = {}
        for skill in self._skills.list_skills():
            all_names.add(skill.name)
            if not skill.allowed_tools:
                continue
            allowed_map[skill.name] = frozenset(skill.allowed_tools)
            doc = self._skills.load_skill(skill.name)
            resources = doc.available_resources if doc is not None else ()
            all_resources[skill.name] = frozenset(resources)
            required_refs[skill.name] = frozenset(
                path for path in resources if path.startswith("references/")
            )
        return frozenset(all_names), allowed_map, required_refs, all_resources

    def _prior_skill_state(
        self,
        history: tuple[ChatMessage, ...],
    ) -> tuple[set[str], set[tuple[str, str]]]:
        activated: set[str] = set()
        read_resources: set[tuple[str, str]] = set()
        for msg in history:
            if msg.role is not ChatRole.TOOL or msg.tool_name not in _RESERVED_SKILL_TOOLS:
                continue
            decoded = _try_decode_json_dict(msg.content)
            if decoded is None:
                continue
            self._record_prior_skill_payload(msg.tool_name, decoded, activated, read_resources)
        return activated, read_resources

    def _record_prior_skill_payload(
        self,
        tool_name: str,
        decoded: dict[str, object],
        activated: set[str],
        read_resources: set[tuple[str, str]],
    ) -> None:
        if tool_name == TOOL_ACTIVATE_SKILL:
            name = decoded.get("name")
            if isinstance(name, str) and name in self._all_skill_names:
                activated.add(name)
            return
        skill_name = decoded.get("skill_name")
        rel_path = decoded.get("relative_path")
        if isinstance(skill_name, str) and isinstance(rel_path, str):
            read_resources.add((skill_name, rel_path))

    def _unlocked_skill_tools(
        self,
        activated_skills: set[str],
        read_resources: set[tuple[str, str]],
    ) -> set[str]:
        unlocked: set[str] = set()
        for skill_name, allowed in self._skill_allowed_tools.items():
            if skill_name not in activated_skills:
                continue
            required = self._skill_required_refs.get(skill_name, frozenset())
            if all((skill_name, ref) in read_resources for ref in required):
                unlocked.update(allowed)
        return unlocked

    def _has_unread_skill_resources(
        self,
        activated_skills: set[str],
        read_resources: set[tuple[str, str]],
    ) -> bool:
        return any(
            (skill_name, rel_path) not in read_resources
            for skill_name in activated_skills
            for rel_path in self._skill_resources.get(skill_name, frozenset())
        )

    def _visible_tools(
        self,
        activated_skills: set[str],
        read_resources: set[tuple[str, str]],
    ) -> tuple[McpToolDefinition, ...]:
        if not self._gated_tool_names:
            return self._tools
        unlocked = self._unlocked_skill_tools(activated_skills, read_resources)
        show_activate = bool(self._all_skill_names - activated_skills)
        show_read = self._has_unread_skill_resources(activated_skills, read_resources)
        visible: list[McpToolDefinition] = []
        for tool in self._tools:
            name = tool.qualified_name
            if name == TOOL_ACTIVATE_SKILL:
                include = show_activate
            elif name == TOOL_READ_SKILL_RESOURCE:
                include = show_read
            elif name in self._gated_tool_names:
                include = name in unlocked
            else:
                include = True
            if include:
                visible.append(tool)
        return tuple(visible)

    def _build_system_message(self) -> ChatMessage:
        prompt = _BASE_SYSTEM_PROMPT
        if self._skills is not None:
            catalog = format_skills_catalog_prompt(self._skills.list_skills())
            if catalog:
                prompt = f"{prompt}\n\n{catalog}"
        return ChatMessage(role=ChatRole.SYSTEM, content=prompt)

    def _dispatch_skill_payload(
        self,
        call: ChatToolCall,
        decoded: dict[str, object],
        tracker: _TurnTracker,
    ) -> dict[str, object]:
        assert self._skills is not None  # noqa: S101 - verified by caller
        if call.tool_name == TOOL_ACTIVATE_SKILL:
            raw_name = decoded.get("name")
            if not isinstance(raw_name, str) or not raw_name.strip():
                msg = "Field 'name' must be a non-empty string."
                raise TypeError(msg)
            doc = self._skills.load_skill(raw_name.strip())
            if doc is None:
                msg = f"Unknown skill '{raw_name.strip()}'."
                raise ValueError(msg)
            activated_name = doc.metadata.name
            tracker.activated_skills.add(activated_name)
            payload: dict[str, object] = {
                "name": activated_name,
                "description": doc.metadata.description,
                "instructions": doc.instructions,
                "available_resources": list(doc.available_resources),
            }
            required_refs = sorted(self._skill_required_refs.get(activated_name, frozenset()))
            if required_refs:
                gated_tools = sorted(self._skill_allowed_tools.get(activated_name, frozenset()))
                payload["required_resources"] = required_refs
                payload["unlocks_tools"] = gated_tools
                payload["next_step"] = (
                    "Do not answer yet. "
                    "Call read_skill_resource now for each path in required_resources "
                    "to unlock the skill tools."
                )
            return payload
        skill_name = decoded.get("skill_name")
        rel_path = decoded.get("relative_path")
        if not isinstance(skill_name, str) or not isinstance(rel_path, str):
            msg = "Fields 'skill_name' and 'relative_path' must be strings."
            raise TypeError(msg)
        res = self._skills.read_resource(skill_name.strip(), rel_path.strip())
        tracker.read_resources.add((res.skill_name, res.relative_path))
        return {
            "skill_name": res.skill_name,
            "relative_path": res.relative_path,
            "content": res.content,
        }

    @staticmethod
    def _decode_json_object(arguments_json: str) -> dict[str, object]:
        decoded: object = json.loads(arguments_json) if arguments_json.strip() else {}
        if not isinstance(decoded, dict):
            msg = "Tool arguments must be a JSON object."
            raise TypeError(msg)
        return {str(k): v for k, v in decoded.items()}

    def _execute_skill_tool(
        self,
        call: ChatToolCall,
        tracker: _TurnTracker,
    ) -> McpToolCallResult:
        try:
            args = self._decode_json_object(call.arguments_json)
            payload = self._dispatch_skill_payload(call, args, tracker)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            return McpToolCallResult(
                call_id=call.call_id,
                tool_name=call.tool_name,
                content_text=str(exc),
                is_error=True,
            )

        bounded_text, was_truncated = truncate_tool_output(
            json.dumps(payload, sort_keys=False),
            self._bounds.max_tool_output_chars,
        )
        return McpToolCallResult(
            call_id=call.call_id,
            tool_name=call.tool_name,
            content_text=bounded_text,
            is_error=False,
            truncated=was_truncated,
        )

    def _execute_tool_call(
        self,
        call: ChatToolCall,
        tracker: _TurnTracker,
    ) -> McpToolCallResult:
        if call.tool_name in _RESERVED_SKILL_TOOLS and self._skills is not None:
            return self._execute_skill_tool(call, tracker)
        route = self._tool_routes.get(call.tool_name)
        if route is None:
            return McpToolCallResult(
                call_id=call.call_id,
                tool_name=call.tool_name,
                content_text=f"Unknown tool '{call.tool_name}'.",
                is_error=True,
            )
        client, raw_name = route
        try:
            result = client.call_tool(
                raw_name,
                call.arguments_json,
                call_id=call.call_id,
                timeout_seconds=self._bounds.per_tool_timeout_seconds,
            )
        except Exception as exc:  # noqa: BLE001 - isolate tool execution errors
            _LOGGER.warning(
                "event=mcp_server_error server_id=%s stage=call_tool tool=%s error=%s",
                client.server_id,
                raw_name,
                exc,
            )
            return McpToolCallResult(
                call_id=call.call_id,
                tool_name=call.tool_name,
                content_text=f"Tool '{call.tool_name}' failed: {exc}",
                is_error=True,
            )

        compacted_text = self._prepare_tool_output_for_llm(raw_name, result, tracker)
        bounded_text, was_truncated = truncate_tool_output(
            compacted_text,
            self._bounds.max_tool_output_chars,
        )
        return McpToolCallResult(
            call_id=result.call_id,
            tool_name=call.tool_name,
            content_text=bounded_text,
            is_error=result.is_error,
            evidence=result.evidence,
            truncated=result.truncated or was_truncated,
        )

    @staticmethod
    def _prepare_tool_output_for_llm(
        raw_name: str,
        result: McpToolCallResult,
        tracker: _TurnTracker,
    ) -> str:
        if result.is_error:
            return _compact_tool_output_for_llm(result.content_text)
        decoded = _try_decode_json_dict(result.content_text)
        if decoded is None:
            return result.content_text
        compacted = _compact_decoded_tool_payload(decoded)
        _record_kg_tool_state(raw_name, decoded, compacted, tracker)
        return json.dumps(compacted, separators=(",", ":"), sort_keys=False)

    def _finalize_turn(
        self,
        prompt: UserChatPrompt,
        history: tuple[ChatMessage, ...],
        tracker: _TurnTracker,
        steps_used: int,
    ) -> AgentTurnOutcome:
        evidence = merge_graph_evidence(tuple(tracker.evidence_parts))
        response_text = (
            tracker.final_response
            if tracker.final_response is not None
            else _strip_reasoning_text("".join(tracker.streamed_parts))
        )
        updated_history = trim_conversation_history(
            (*history, *tracker.turn_messages),
            self._bounds.max_history_messages,
        )
        duration_ms = int((time.monotonic() - tracker.started_at) * 1000)
        activated = tuple(sorted(tracker.activated_skills))
        _LOGGER.info(
            "event=chat_turn_completed turn_id=%s model=%s steps=%d tools=%d "
            "skills=%d evidence_nodes=%d evidence_edges=%d duration_ms=%d",
            prompt.turn_id,
            self._llm.model_name,
            steps_used,
            len(tracker.invoked_tools),
            len(activated),
            len(evidence.node_ids),
            len(evidence.edge_ids),
            duration_ms,
        )
        return AgentTurnOutcome(
            turn_id=prompt.turn_id,
            response_text=response_text,
            graph_evidence=evidence,
            invoked_tools=tuple(tracker.invoked_tools),
            activated_skills=activated,
            steps_used=steps_used,
            updated_history=updated_history,
        )

    def _completeness_retry_prompt(self, step: int, tracker: _TurnTracker) -> str | None:
        if tracker.completeness_retry_used or step + 1 >= self._bounds.max_steps:
            return None
        if TOOL_TRAVERSE_NEIGHBORHOOD not in self._tool_routes:
            return None
        if tracker.has_untraversed_search_hits and self._all_skill_names:
            return _UNFINISHED_SEARCH_RETRY_PROMPT
        if (
            len(tracker.resolved_alias_entities) >= _MIN_MULTI_ALIAS_ENTITIES
            and tracker.traversed_seed_ids
        ):
            missing = sorted(tracker.resolved_alias_entities - tracker.traversed_seed_ids)
            if missing:
                all_resolved = sorted(tracker.resolved_alias_entities)
                return (
                    f"You resolved {missing} in this turn, and you did not traverse them yet. "
                    f"Before you answer, call {TOOL_TRAVERSE_NEIGHBORHOOD} with "
                    f"{all_resolved} in start_node_ids."
                )
        return None

    def _handle_empty_text_step(
        self,
        step: int,
        tracker: _TurnTracker,
        retry_messages: list[ChatMessage],
    ) -> bool:
        if tracker.partial_response:
            tracker.final_response = tracker.partial_response
            tracker.turn_messages.append(
                ChatMessage(role=ChatRole.ASSISTANT, content=tracker.partial_response)
            )
            return True
        if not retry_messages and step < self._bounds.max_steps:
            retry_messages.append(ChatMessage(role=ChatRole.USER, content=_EMPTY_RETRY_PROMPT))
            return False
        tracker.final_response = ""
        return True

    def _handle_text_step(
        self,
        step_result: ChatModelTurnResult,
        step: int,
        tracker: _TurnTracker,
        retry_messages: list[ChatMessage],
    ) -> bool:
        """Finalize or schedule a continuation when a non-tool reply ends early."""
        step_text = _strip_reasoning_text(step_result.text or "".join(tracker.streamed_parts))
        if not step_text.strip():
            return self._handle_empty_text_step(step, tracker, retry_messages)

        completeness_prompt = self._completeness_retry_prompt(step, tracker)
        if completeness_prompt is not None:
            tracker.completeness_retry_used = True
            tracker.streamed_parts = []
            retry_messages[:] = [
                ChatMessage(role=ChatRole.ASSISTANT, content=_WITHHELD_REPLY_PLACEHOLDER),
                ChatMessage(role=ChatRole.USER, content=completeness_prompt),
            ]
            return False

        combined = _join_continued_response(tracker.partial_response, step_text)
        if (
            step_result.finish_reason == "length"
            and tracker.continuation_count < _MAX_TRUNCATED_CONTINUATIONS
            and step < self._bounds.max_steps
        ):
            tracker.partial_response = combined
            tracker.continuation_count += 1
            retry_messages[:] = [
                ChatMessage(role=ChatRole.ASSISTANT, content=combined),
                ChatMessage(role=ChatRole.USER, content=_TRUNCATED_CONTINUE_PROMPT),
            ]
            return False

        tracker.final_response = combined
        tracker.turn_messages.append(ChatMessage(role=ChatRole.ASSISTANT, content=combined))
        return True

    def run_turn(
        self,
        prompt: UserChatPrompt,
        history: tuple[ChatMessage, ...],
        on_text_delta: Callable[[str], None],
        is_cancelled: Callable[[], bool],
    ) -> AgentTurnOutcome:
        """Run one bounded streaming ReAct turn and return updated history + provenance."""
        started = time.monotonic()
        deadline = started + self._bounds.turn_timeout_seconds
        tracker = _TurnTracker(started_at=started)
        user_msg = ChatMessage(role=ChatRole.USER, content=prompt.message.strip())
        tracker.turn_messages.append(user_msg)
        system_msg = self._build_system_message()
        prior_skills, prior_resources = self._prior_skill_state(history)

        retry_messages: list[ChatMessage] = []

        for step in range(1, self._bounds.max_steps + 1):
            if is_cancelled():
                return self._finalize_turn(prompt, history, tracker, steps_used=step - 1)
            if time.monotonic() >= deadline:
                msg = f"Chat turn exceeded timeout of {self._bounds.turn_timeout_seconds}s."
                raise AgentChatError(ChatErrorCode.TURN_TIMEOUT, msg)

            model_messages = (
                system_msg,
                *history,
                *_compact_superseded_traversals_for_llm(tracker.turn_messages),
                *retry_messages,
            )
            visible_tools = self._visible_tools(
                prior_skills | tracker.activated_skills,
                prior_resources | tracker.read_resources,
            )
            step_parts: list[str] = []
            defer_deltas = self._completeness_retry_prompt(step, tracker) is not None

            def _emit(
                chunk: str,
                buf: list[str] = step_parts,
                defer: bool = defer_deltas,
            ) -> None:
                if not chunk or is_cancelled():
                    return
                buf.append(chunk)
                if not defer:
                    on_text_delta(chunk)

            step_result = self._llm.stream_completion(
                model_messages,
                visible_tools,
                _emit,
                is_cancelled,
            )
            tracker.streamed_parts = step_parts
            if is_cancelled():
                return self._finalize_turn(prompt, history, tracker, steps_used=step)

            if not step_result.tool_calls:
                if self._handle_text_step(step_result, step, tracker, retry_messages):
                    self._flush_deferred_deltas(defer_deltas, step_parts, on_text_delta)
                    return self._finalize_turn(prompt, history, tracker, steps_used=step)
                continue

            retry_messages.clear()
            tracker.partial_response = ""
            tracker.continuation_count = 0
            tracker.turn_messages.append(
                ChatMessage(
                    role=ChatRole.ASSISTANT,
                    content=_strip_reasoning_text(step_result.text),
                    tool_calls=step_result.tool_calls,
                )
            )
            self._run_tool_calls(step_result.tool_calls, tracker, deadline, is_cancelled)

        msg = f"Agent exceeded maximum step limit of {self._bounds.max_steps} without final answer."
        raise AgentChatError(ChatErrorCode.MAX_STEPS_EXCEEDED, msg)

    @staticmethod
    def _flush_deferred_deltas(
        defer_deltas: bool,
        step_parts: list[str],
        on_text_delta: Callable[[str], None],
    ) -> None:
        if defer_deltas:
            for part in step_parts:
                on_text_delta(part)

    def _run_tool_calls(
        self,
        calls: tuple[ChatToolCall, ...],
        tracker: _TurnTracker,
        deadline: float,
        is_cancelled: Callable[[], bool],
    ) -> None:
        for call in calls:
            if is_cancelled():
                return
            if time.monotonic() >= deadline:
                msg = f"Chat turn exceeded timeout of {self._bounds.turn_timeout_seconds}s."
                raise AgentChatError(ChatErrorCode.TURN_TIMEOUT, msg)
            result = self._execute_tool_call(call, tracker)
            tracker.invoked_tools.append(call.tool_name)
            if result.evidence.node_ids or result.evidence.edge_ids:
                tracker.evidence_parts.append(result.evidence)
            tracker.turn_messages.append(
                ChatMessage(
                    role=ChatRole.TOOL,
                    content=result.content_text,
                    tool_call_id=call.call_id,
                    tool_name=call.tool_name,
                )
            )
