"""Create screening and chat clients with the same provider routing."""

from django.conf import settings
from langchain_openai import ChatOpenAI


def is_ollama_model(model_name):
    """Keep supported local models local, independently of the default model."""
    return model_name in {
        settings.OLLAMA_MODEL,
        "qwen3.5:4b",
        "qwen3.5:9b",
        "qwen2.5:7b-instruct",
        "qwen2.5:3b-instruct",
        "qwen2.5:3b",
    }


def create_chat_model(config):
    model_name = config.get("model_name") or settings.OLLAMA_MODEL
    options = {
        "model": model_name,
        "temperature": config.get("temperature", 0),
        "max_tokens": config.get("max_tokens", 2048),
        "streaming": config.get("streaming", False),
    }
    if is_ollama_model(model_name):
        # Docker Desktop reaches Ollama on the host through this address.
        options.update(base_url=settings.OLLAMA_BASE_URL, api_key="ollama")
        if model_name in {"qwen3.5:4b", "qwen3.5:9b"}:
            # The UI consumes final text, not Ollama's separate thinking stream.
            options["reasoning_effort"] = "none"
    else:
        options["api_key"] = settings.OPENAI_API_KEY

    response_format = config.get("response_format")
    if response_format and response_format not in ("text", {"type": "text"}):
        options["model_kwargs"] = {"response_format": response_format}
    return ChatOpenAI(**options)
