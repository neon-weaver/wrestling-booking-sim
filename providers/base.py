"""
providers/base.py
──────────────────
Shared shape every vendor adapter implements, ported from the Obsidian
plugin's LLMProvider interface (second-brain-tarot-plugin/src/providers/).
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass
class ChatMessage:
    role: str  # "user" | "assistant"
    content: str


@dataclass
class CompleteOptions:
    api_key: str
    model: str
    system: str
    messages: list[ChatMessage]
    max_tokens: int = 1024


class LLMProvider(Protocol):
    id: str
    label: str
    default_model: str

    def complete(self, opts: CompleteOptions) -> str: ...
