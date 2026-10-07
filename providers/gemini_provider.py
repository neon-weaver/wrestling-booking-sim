"""
providers/gemini_provider.py
───────────────────────────────
Google's generateContent REST API. Unlike the OpenAI-shaped providers:
API key goes in the URL query string, system prompt is a top-level
systemInstruction (not a message), and the model's own turns use role
"model" rather than "assistant" -- mirrors the plugin's gemini.ts exactly.
"""

import json
import urllib.request

from .base import CompleteOptions


class GeminiProvider:
    id = "gemini"
    label = "Google (Gemini)"
    default_model = "gemini-3.5-flash"

    def complete(self, opts: CompleteOptions) -> str:
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in opts.messages
        ]
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{opts.model}:generateContent?key={opts.api_key}"
        )
        body = json.dumps({
            "systemInstruction": {"parts": [{"text": opts.system}]},
            "contents": contents,
            "generationConfig": {"maxOutputTokens": opts.max_tokens},
        }).encode()
        req = urllib.request.Request(
            url, data=body, method="POST", headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read())
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts)


gemini_provider = GeminiProvider()
