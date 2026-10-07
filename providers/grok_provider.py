"""
providers/grok_provider.py
─────────────────────────────
xAI's OpenAI-compatible chat-completions endpoint. Unlike OpenAI's newer
models, Grok's endpoint still accepts the classic "max_tokens" field.
"""

import json
import urllib.request

from .base import CompleteOptions


class GrokProvider:
    id = "grok"
    label = "xAI (Grok)"
    default_model = "grok-4"
    _url = "https://api.x.ai/v1/chat/completions"

    def complete(self, opts: CompleteOptions) -> str:
        chat_messages = [{"role": "system", "content": opts.system}] + [
            {"role": m.role, "content": m.content} for m in opts.messages
        ]
        body = json.dumps({
            "model": opts.model,
            "max_tokens": opts.max_tokens,
            "messages": chat_messages,
        }).encode()
        req = urllib.request.Request(
            self._url, data=body, method="POST",
            headers={"Authorization": f"Bearer {opts.api_key}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read())
        return data.get("choices", [{}])[0].get("message", {}).get("content", "")


grok_provider = GrokProvider()
