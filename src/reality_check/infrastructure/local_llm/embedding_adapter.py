"""Opt-in OpenAI-compatible embedding adapter (/v1/embeddings) for llama.cpp and Ollama."""

from collections.abc import Sequence

from reality_check.infrastructure.local_llm.client import LocalLlmClient, LocalLlmClientError


class OpenAICompatibleEmbeddingAdapter:
    """Generates vector embeddings via OpenAI-compatible POST /v1/embeddings."""

    def __init__(self, client: LocalLlmClient, model_name: str = "default") -> None:
        if not model_name.strip():
            msg = "model_name must not be empty"
            raise ValueError(msg)
        self._client = client
        self._model_name = model_name.strip()

    @property
    def model_name(self) -> str:
        return self._model_name

    def embed_texts(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        if not texts:
            return ()
        response = self._client.post_json(
            "/v1/embeddings",
            {"model": self._model_name, "input": list(texts)},
        )
        raw_data = response.get("data")
        if not isinstance(raw_data, list):
            msg = "Local /v1/embeddings response missing 'data' list."
            raise LocalLlmClientError(msg)

        indexed_vectors: list[tuple[int, tuple[float, ...]]] = []
        for pos, raw_entry in enumerate(raw_data):
            if not isinstance(raw_entry, dict):
                msg = f"Embedding entry at position {pos} must be a JSON object."
                raise LocalLlmClientError(msg)
            raw_idx = raw_entry.get("index", pos)
            idx = raw_idx if isinstance(raw_idx, int) and not isinstance(raw_idx, bool) else pos
            raw_vec = raw_entry.get("embedding")
            if not isinstance(raw_vec, list) or not raw_vec:
                msg = f"Embedding at index {idx} must be a non-empty list of numbers."
                raise LocalLlmClientError(msg)
            parsed_vec: list[float] = []
            for val in raw_vec:
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    msg = f"Embedding at index {idx} contains non-numeric value."
                    raise LocalLlmClientError(msg)
                parsed_vec.append(float(val))
            indexed_vectors.append((idx, tuple(parsed_vec)))

        indexed_vectors.sort(key=lambda item: item[0])
        return tuple(vec for _, vec in indexed_vectors)
