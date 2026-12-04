from django.test import SimpleTestCase, override_settings
from types import SimpleNamespace
from unittest.mock import patch
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda


@override_settings(
    OLLAMA_MODEL="qwen2.5:7b-instruct",
    OLLAMA_BASE_URL="http://host.docker.internal:11434/v1",
    OPENAI_API_KEY="test-cloud-key",
)
class ChatModelRoutingTests(SimpleTestCase):
    def build_model(self, **config):
        try:
            from ai_review.llm import create_chat_model
        except ImportError:
            self.fail("Shared local/cloud model routing has not been implemented")
        return create_chat_model(config)

    def test_local_model_uses_ollama_without_cloud_credentials(self):
        model = self.build_model(model_name="qwen2.5:7b-instruct", max_tokens=32)
        self.assertEqual(model.openai_api_base, "http://host.docker.internal:11434/v1")
        self.assertEqual(model.openai_api_key.get_secret_value(), "ollama")
        self.assertEqual(model.model_name, "qwen2.5:7b-instruct")
        self.assertEqual(model.max_tokens, 32)

    def test_cloud_model_keeps_original_provider(self):
        model = self.build_model(model_name="gpt-4o")
        self.assertEqual(model.openai_api_key.get_secret_value(), "test-cloud-key")
        self.assertNotEqual(model.openai_api_base, "http://host.docker.internal:11434/v1")

    def test_qwen35_9b_uses_local_provider_and_zero_cloud_cost(self):
        from review.views import LlmProcessView
        with override_settings(OPENAI_API_KEY=""):
            model = self.build_model(model_name="qwen3.5:9b", streaming=True)
        self.assertEqual(model.model_name, "qwen3.5:9b")
        self.assertEqual(model.openai_api_base, "http://host.docker.internal:11434/v1")
        self.assertEqual(model.openai_api_key.get_secret_value(), "ollama")
        self.assertTrue(model.streaming)
        self.assertEqual(LlmProcessView()._estimate_cost(1000, 1000, "qwen3.5:9b"), 0)

    def test_qwen35_requests_final_answers_within_the_output_budget(self):
        model = self.build_model(model_name="qwen3.5:9b", max_tokens=64)
        completion = {
            "model": "qwen3.5:9b",
            "choices": [{"message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}],
        }
        with patch.object(model.client, "create", return_value=completion) as request:
            self.assertEqual(model.invoke("Reply OK").content, "OK")
        self.assertEqual(request.call_args.kwargs.get("reasoning_effort"), "none")
        payload = request.call_args.kwargs
        self.assertEqual(payload.get("max_completion_tokens", payload.get("max_tokens")), 64)

    def test_3b_model_and_alias_use_ollama_without_cloud_credentials(self):
        with override_settings(OPENAI_API_KEY=""):
            for name in ("qwen2.5:3b-instruct", "qwen2.5:3b"):
                with self.subTest(model=name):
                    model = self.build_model(model_name=name, streaming=True)
                    self.assertEqual(model.openai_api_base, "http://host.docker.internal:11434/v1")
                    self.assertEqual(model.openai_api_key.get_secret_value(), "ollama")
                    self.assertEqual(model.model_name, name)
                    self.assertTrue(model.streaming)

    def test_3b_model_and_alias_have_no_cloud_api_cost(self):
        from review.views import LlmProcessView
        for name in ("qwen2.5:3b-instruct", "qwen2.5:3b"):
            with self.subTest(model=name):
                self.assertEqual(LlmProcessView()._estimate_cost(1000, 1000, name), 0)

    @override_settings(OLLAMA_MODEL="custom-local-model", OPENAI_API_KEY="")
    def test_existing_7b_remains_local_when_default_changes(self):
        model = self.build_model(model_name="qwen2.5:7b-instruct")
        self.assertEqual(model.openai_api_base, "http://host.docker.internal:11434/v1")

    def test_default_model_is_local_and_text_format_is_not_sent_as_string(self):
        model = self.build_model(response_format="text", streaming=True)
        self.assertEqual(model.model_name, "qwen2.5:7b-instruct")
        self.assertNotIn("response_format", model.model_kwargs)
        self.assertTrue(model.streaming)

    @override_settings(OLLAMA_MODEL="qwen2.5:3b-instruct", OPENAI_API_KEY="")
    def test_3b_default_is_local(self):
        model = self.build_model()
        self.assertEqual(model.model_name, "qwen2.5:3b-instruct")
        self.assertEqual(model.openai_api_base, "http://host.docker.internal:11434/v1")

    @override_settings(OLLAMA_MODEL="qwen3.5:4b", OPENAI_API_KEY="")
    def test_qwen35_default_uses_local_provider_without_thinking(self):
        model = self.build_model()
        self.assertEqual(model.model_name, "qwen3.5:4b")
        self.assertEqual(model.openai_api_base, "http://host.docker.internal:11434/v1")
        self.assertEqual(model.reasoning_effort, "none")

    @override_settings(OLLAMA_MODEL="custom-local-model", OPENAI_API_KEY="")
    def test_qwen35_4b_stays_local_when_default_changes(self):
        from review.views import LlmProcessView
        model = self.build_model(model_name="qwen3.5:4b", max_tokens=64)
        self.assertEqual(model.openai_api_base, "http://host.docker.internal:11434/v1")
        self.assertEqual(model.openai_api_key.get_secret_value(), "ollama")
        self.assertEqual(model.reasoning_effort, "none")
        self.assertEqual(LlmProcessView()._estimate_cost(1000, 1000, "qwen3.5:4b"), 0)

    def test_local_model_has_no_cloud_api_cost(self):
        from review.views import LlmProcessView
        self.assertEqual(LlmProcessView()._estimate_cost(1000, 1000, "qwen2.5:7b-instruct"), 0)


class ScreeningResponseTests(SimpleTestCase):
    def test_screening_task_is_a_user_request(self):
        from max.llm_screen_single_prompt import create_chat_prompt
        prompt = create_chat_prompt({"system": "Screen studies.", "assistant": "Extract PICO from {title}."})
        messages = prompt.format_messages(title="Example study")
        self.assertIsInstance(messages[-1], HumanMessage)
        self.assertEqual(messages[-1].content, "Extract PICO from Example study.")

    def test_empty_model_output_is_reported_instead_of_saved(self):
        from max.llm_screen_single_prompt import ScreeningAPI
        api = ScreeningAPI.__new__(ScreeningAPI)
        api.prompt_loader = SimpleNamespace(get_prompt=lambda _: {"system": "Screen studies.", "assistant": "Extract PICO from {title}."})
        api.model = RunnableLambda(lambda _: AIMessage(content="   "))
        with self.assertRaisesRegex(ValueError, "empty response"):
            api.screen_study({"title": "Example study", "abstract": "Example abstract"}, "co", "pico_extract")

    def test_blank_cached_pico_is_regenerated_but_valid_cache_is_preserved(self):
        from review.views import LlmProcessView
        view = LlmProcessView()
        review = SimpleNamespace(user=None, llm_parameters={"model_name": "qwen2.5:7b-instruct"}, structure_type="page_based")
        for cached in ("", "   ", "P: Adults"):
            with self.subTest(cached=cached):
                study = {"pico_extraction": cached, "pico_extract_llm_config_version": "_"}
                with patch("review.views.MasterPromptConfig.objects.get", return_value=SimpleNamespace(updated_at="")), \
                     patch.object(view, "_get_llm_response_with_tracking", return_value=({}, AIMessage(content="P: Adults"))) as generate, \
                     patch.object(view, "_update_page_based_study"):
                    _, result = view._process_study_with_tracking(review, study, "pico_extract", 0, 0)
                self.assertEqual(result.content, "P: Adults")
                self.assertEqual(generate.call_count, int(not cached.strip()))
