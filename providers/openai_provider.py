"""
providers/openai_provider.py
──────────────────────────────
OpenAI-compatible chat-completions endpoint via urllib.request (stdlib) --
no SDK dependency needed for this one. GPT-5-family models reject the
classic "max_tokens" field and require "max_completion_tokens" instead.
"""

import json
import urllib.request

from .base import CompleteOptions


class OpenAIProvider:
    id = "openai"
    label = "OpenAI (GPT)"
    default_model = "gpt-5"
    _url = "https://api.openai.com/v1/chat/completions"
    _token_field = "max_completion_tokens"

    def complete(self, opts: CompleteOptions) -> str:
        chat_messages = [{"role": "system", "content": opts.system}] + [
            {"role": m.role, "content": m.content} for m in opts.messages
        ]
        body = json.dumps({
            "model": opts.model,
            self._token_field: opts.max_tokens,
            "messages": chat_messages,
        }).encode()
        req = urllib.request.Request(
            self._url, data=body, method="POST",
            headers={"Authorization": f"Bearer {opts.api_key}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read())
        return data.get("choices", [{}])[0].get("message", {}).get("content", "")


openai_provider = OpenAIProvider()
