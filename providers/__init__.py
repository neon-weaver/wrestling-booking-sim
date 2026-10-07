from .anthropic_provider import anthropic_provider
from .openai_provider import openai_provider
from .gemini_provider import gemini_provider
from .grok_provider import grok_provider

PROVIDERS = {
    "anthropic": anthropic_provider,
    "openai": openai_provider,
    "gemini": gemini_provider,
    "grok": grok_provider,
}

PROVIDER_LIST = [anthropic_provider, openai_provider, gemini_provider, grok_provider]
