"""
providers/anthropic_provider.py
────────────────────────────────
Uses the anthropic SDK directly, same as tarot_reading.py already does.
"""

import anthropic

from .base import CompleteOptions


class AnthropicProvider:
    id = "anthropic"
    label = "Anthropic (Claude)"
    default_model = "claude-sonnet-5"

    def complete(self, opts: CompleteOptions) -> str:
        client = anthropic.Anthropic(api_key=opts.api_key)
        response = client.messages.create(
            model=opts.model,
            max_tokens=opts.max_tokens,
            system=opts.system,
            messages=[{"role": m.role, "content": m.content} for m in opts.messages],
        )
        text_block = next((b for b in response.content if b.type == "text"), None)
        return text_block.text if text_block else ""


anthropic_provider = AnthropicProvider()
