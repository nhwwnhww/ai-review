"""Create screening and chat clients with the same provider routing."""

from django.conf import settings
from langchain_openai import ChatOpenAI

DEFAULT_LLM_MODEL = "gemini-3.5-flash-lite"


def is_gemini_model(model_name):
    """Route Google Gemini models to the official google-genai SDK."""
    return isinstance(model_name, str) and model_name.strip().lower().startswith("gemini-")


def create_chat_model(config):
    model_name = config.get("model_name") or DEFAULT_LLM_MODEL
    if is_gemini_model(model_name):
        from ai_review.gemini import create_gemini_chat_model

        return create_gemini_chat_model(
            model_name=model_name.strip(),
            api_key=settings.GEMINI_API_KEY,
            temperature=config.get("temperature", 0),
            max_tokens=config.get("max_tokens", 2048),
            streaming=config.get("streaming", False),
            response_format=config.get("response_format"),
        )

    options = {
        "model": model_name,
        "temperature": config.get("temperature", 0),
        "max_tokens": config.get("max_tokens", 2048),
        "streaming": config.get("streaming", False),
        "api_key": settings.OPENAI_API_KEY,
    }

    response_format = config.get("response_format")
    if response_format and response_format not in ("text", {"type": "text"}):
        options["model_kwargs"] = {"response_format": response_format}
    return ChatOpenAI(**options)
