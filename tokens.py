"""Token counting and truncation using the cl100k_base tokenizer."""

from __future__ import annotations

from functools import lru_cache

import tiktoken


@lru_cache(maxsize=1)
def _encoding() -> tiktoken.Encoding:
    return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(_encoding().encode(text))


def truncate_to_budget(text: str, budget: int) -> str:
    if budget < 1:
        raise ValueError("Token budget must be at least 1")
    encoding = _encoding()
    tokens = encoding.encode(text)
    if len(tokens) <= budget:
        return text

    marker = "…[truncated]"
    marker_tokens = encoding.encode(marker)
    if len(marker_tokens) >= budget:
        return encoding.decode(tokens[:budget])
    prefix = encoding.decode(tokens[: budget - len(marker_tokens)])
    result = prefix + marker
    while count_tokens(result) > budget and prefix:
        prefix = encoding.decode(encoding.encode(prefix)[:-1])
        result = prefix + marker
    return result
