"""Official Google GenAI SDK adapter for AiReview."""

import inspect
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Sequence, Tuple

from google import genai
from google.genai import types
from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    SystemMessage,
)
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import PrivateAttr, SecretStr


def _extract_text(response: Any) -> str:
    """Extract visible text from a Google GenAI response or stream chunk, skipping thought parts."""
    candidates = getattr(response, "candidates", None)
    if candidates:
        content = getattr(candidates[0], "content", None)
        parts = getattr(content, "parts", None)
        if parts is not None:
            return "".join(
                part.text
                for part in parts
                if getattr(part, "text", None) and not getattr(part, "thought", False)
            )
    return getattr(response, "text", None) or ""


def _extract_usage_metadata(response: Any) -> Optional[Dict[str, int]]:
    """Convert Google GenAI usage metadata to LangChain UsageMetadata format."""
    usage = getattr(response, "usage_metadata", None)
    if not usage:
        return None
    prompt_tokens = getattr(usage, "prompt_token_count", None)
    output_tokens = getattr(usage, "candidates_token_count", None)
    total_tokens = getattr(usage, "total_token_count", None)
    if prompt_tokens is None and output_tokens is None and total_tokens is None:
        return None
    input_count = int(prompt_tokens or 0)
    output_count = int(output_tokens or 0)
    total_count = int(total_tokens) if total_tokens is not None else input_count + output_count
    return {
        "input_tokens": input_count,
        "output_tokens": output_count,
        "total_tokens": total_count,
    }


def _message_content_to_text(content: Any) -> str:
    """Normalize LangChain message content into a plain string."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if text:
                    parts.append(str(text))
            elif item is not None:
                parts.append(str(item))
        return "".join(parts)
    return str(content)


def _is_json_response_format(response_format: Any) -> bool:
    """Return True when the caller requested JSON output."""
    if response_format in ("json", "json_object"):
        return True
    if isinstance(response_format, dict):
        return response_format.get("type") in ("json", "json_object")
    return False


def _build_contents_and_config(
    messages: List[BaseMessage],
    temperature: float,
    max_tokens: int,
    response_format: Any = None,
    stop: Optional[Sequence[str]] = None,
) -> Tuple[List[types.Content], types.GenerateContentConfig]:
    """Convert LangChain messages and options into Google GenAI contents and config."""
    system_parts: List[str] = []
    contents: List[types.Content] = []

    for message in messages:
        text = _message_content_to_text(message.content)
        if isinstance(message, SystemMessage):
            if text:
                system_parts.append(text)
            continue

        role = "model" if isinstance(message, AIMessage) else "user"
        part = types.Part.from_text(text=text)
        if contents and contents[-1].role == role:
            contents[-1].parts.append(part)
        else:
            contents.append(types.Content(role=role, parts=[part]))

    config_kwargs: Dict[str, Any] = {
        "temperature": temperature,
        "max_output_tokens": max_tokens,
    }
    if system_parts:
        config_kwargs["system_instruction"] = "\n\n".join(system_parts)
    if stop:
        config_kwargs["stop_sequences"] = list(stop)
    if _is_json_response_format(response_format):
        config_kwargs["response_mime_type"] = "application/json"

    return contents, types.GenerateContentConfig(**config_kwargs)


class GoogleGenAIChatModel(BaseChatModel):
    """LangChain chat model wrapper backed by the official google-genai SDK."""

    model_name: str
    api_key: SecretStr
    temperature: float = 0.0
    max_tokens: int = 2048
    streaming: bool = False
    response_format: Optional[Any] = None

    _client: Optional[Any] = PrivateAttr(default=None)

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = genai.Client(api_key=self.api_key.get_secret_value())
        return self._client

    @property
    def _llm_type(self) -> str:
        return "google-genai"

    @property
    def _identifying_params(self) -> Dict[str, Any]:
        return {
            "model_name": self.model_name,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        contents, config = _build_contents_and_config(
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            response_format=self.response_format,
            stop=stop,
        )
        response = self._get_client().models.generate_content(
            model=self.model_name,
            contents=contents,
            config=config,
        )
        text = _extract_text(response)
        usage_metadata = _extract_usage_metadata(response)
        ai_message = AIMessage(content=text, usage_metadata=usage_metadata)
        return ChatResult(generations=[ChatGeneration(message=ai_message)])

    def _stream(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        contents, config = _build_contents_and_config(
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            response_format=self.response_format,
            stop=stop,
        )
        stream = self._get_client().models.generate_content_stream(
            model=self.model_name,
            contents=contents,
            config=config,
        )
        for chunk in stream:
            text = _extract_text(chunk)
            if not text:
                continue
            gen_chunk = ChatGenerationChunk(message=AIMessageChunk(content=text))
            if run_manager:
                run_manager.on_llm_new_token(text, chunk=gen_chunk)
            yield gen_chunk

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        contents, config = _build_contents_and_config(
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            response_format=self.response_format,
            stop=stop,
        )
        response = await self._get_client().aio.models.generate_content(
            model=self.model_name,
            contents=contents,
            config=config,
        )
        text = _extract_text(response)
        usage_metadata = _extract_usage_metadata(response)
        ai_message = AIMessage(content=text, usage_metadata=usage_metadata)
        return ChatResult(generations=[ChatGeneration(message=ai_message)])

    async def _astream(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        contents, config = _build_contents_and_config(
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            response_format=self.response_format,
            stop=stop,
        )
        stream = self._get_client().aio.models.generate_content_stream(
            model=self.model_name,
            contents=contents,
            config=config,
        )
        if inspect.isawaitable(stream):
            stream = await stream
        async for chunk in stream:
            text = _extract_text(chunk)
            if not text:
                continue
            gen_chunk = ChatGenerationChunk(message=AIMessageChunk(content=text))
            if run_manager:
                await run_manager.on_llm_new_token(text, chunk=gen_chunk)
            yield gen_chunk


def create_gemini_chat_model(
    model_name: str,
    api_key: str,
    temperature: float = 0,
    max_tokens: int = 2048,
    streaming: bool = False,
    response_format: Optional[Any] = None,
) -> GoogleGenAIChatModel:
    """Validate GEMINI_API_KEY and instantiate the official Gemini SDK chat model."""
    cleaned_key = (api_key or "").strip()
    if not cleaned_key:
        raise ValueError(
            "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in backend/src/.env."
        )
    return GoogleGenAIChatModel(
        model_name=model_name,
        api_key=SecretStr(cleaned_key),
        temperature=temperature,
        max_tokens=max_tokens,
        streaming=streaming,
        response_format=response_format,
    )
