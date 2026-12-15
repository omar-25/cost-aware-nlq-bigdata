import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

import requests

from src.pipeline import LLMClient, ModelConfig, ResponseCache, extract_sql, get_api_key


def groq_reply(sql="SELECT 1", finish="stop"):
    return {
        "choices": [{"message": {"content": sql}, "finish_reason": finish}],
        "model": "mock-reported-model",
        "usage": {"prompt_tokens": 100, "completion_tokens": 25},
    }


def http_error(code, headers=None):
    response = requests.Response()
    response.status_code = code
    response.headers.update(headers or {})
    return requests.HTTPError("secret", response=response)


class LLMClientTests(unittest.TestCase):
    def setUp(self):
        self.cache_path = Path(self.enterContext(TemporaryDirectory()))
        self.cache = ResponseCache(self.cache_path)
        self.config = ModelConfig("groq", "mock-model", 0.40, 0.60)

    def client(self, transport, **kwargs):
        return LLMClient(
            self.config, cache=self.cache, transport=transport,
            credential_lookup=lambda _: "synthetic-key", **kwargs,
        )

    def test_groq_sends_prompt_reads_usage_and_calculates_list_price(self):
        transport = Mock(return_value=groq_reply("```sql\nSELECT 1;\n```"))
        result = self.client(transport).generate_sql("prompt")
        request, timeout = transport.call_args.args
        self.assertEqual(request.headers["Authorization"], "Bearer synthetic-key")
        self.assertEqual(request.json["messages"], [{"role": "user", "content": "prompt"}])
        self.assertEqual(timeout, 60)
        self.assertEqual(result.sql, "SELECT 1;")
        self.assertEqual((result.input_tokens, result.output_tokens), (100, 25))
        self.assertEqual(result.reported_model, "mock-reported-model")
        self.assertEqual(result.api_calls, 1)
        self.assertGreaterEqual(result.latency_ms, 0)
        self.assertAlmostEqual(self.config.estimate_cost(result.input_tokens, result.output_tokens), 0.000055)

    def test_gemini_separates_thought_text_and_counts_thought_tokens(self):
        transport = Mock(return_value={
            "candidates": [{"finishReason": "STOP", "content": {"parts": [
                {"text": "Reasoning", "thought": True}, {"text": "SELECT 1"},
            ]}}],
            "modelVersion": "gemini-mock-version",
            "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 4, "thoughtsTokenCount": 11},
        })
        model = ModelConfig("gemini", "mock", temperature=0.2, max_output_tokens=128)
        client = LLMClient(model, transport=transport, credential_lookup=lambda _: "gem-key")
        result = client.generate_sql("prompt")
        request, _ = transport.call_args.args
        self.assertTrue(request.url.endswith("/models/mock:generateContent"))
        self.assertEqual(request.headers["x-goog-api-key"], "gem-key")
        self.assertEqual(request.json["generationConfig"], {"temperature": 0.2, "maxOutputTokens": 128})
        self.assertEqual((result.sql, result.reported_model), ("SELECT 1", "gemini-mock-version"))
        self.assertEqual((result.input_tokens, result.output_tokens), (50, 15))

    @patch("src.pipeline.llm_client.requests.post")
    def test_default_transport_posts_json_and_returns_usage(self, post):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status_code = 200
        response.json.return_value = groq_reply()
        post.return_value = response
        result = LLMClient(self.config, credential_lookup=lambda _: "synthetic-key").generate_sql("prompt")

        post.assert_called_once_with(
            "https://api.groq.com/openai/v1/chat/completions",
            json={
                "model": "mock-model", "messages": [{"role": "user", "content": "prompt"}],
                "temperature": 0.0, "max_completion_tokens": 8192,
            },
            headers={"Authorization": "Bearer synthetic-key"}, timeout=60.0, allow_redirects=False,
        )
        response.raise_for_status.assert_called_once()
        response.__exit__.assert_called_once()
        self.assertEqual((result.sql, result.input_tokens, result.output_tokens), ("SELECT 1", 100, 25))

    @patch("src.pipeline.llm_client.requests.post")
    def test_default_transport_keeps_403_as_a_non_retryable_configuration_error(self, post):
        response = MagicMock()
        response.__enter__.return_value = response
        response.raise_for_status.side_effect = http_error(403)
        post.return_value = response
        result = LLMClient(self.config, cache=self.cache, credential_lookup=lambda _: "test").generate_sql("prompt")

        self.assertEqual((result.status, result.api_calls, result.error), ("configuration_error", 1, "groq returned HTTP 403"))
        post.assert_called_once()
        self.assertEqual(list(self.cache_path.iterdir()), [])

    @patch("src.pipeline.llm_client.requests.post")
    def test_malformed_json_is_not_retried_as_a_network_failure(self, post):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status_code = 200
        response.json.side_effect = requests.exceptions.JSONDecodeError("invalid JSON", "<body>", 0)
        post.return_value = response
        result = LLMClient(self.config, credential_lookup=lambda _: "test").generate_sql("prompt")

        self.assertEqual((result.status, result.api_calls), ("invalid_response", 1))
        post.assert_called_once()

    def test_cache_is_persistent_and_preserves_original_telemetry(self):
        transport = Mock(return_value=groq_reply())
        original = self.client(transport).generate_sql("unique prompt")
        replay = LLMClient(
            self.config, cache=ResponseCache(self.cache_path), transport=transport,
            credential_lookup=lambda _: None,
        ).generate_sql("unique prompt")
        self.assertTrue(replay.cache_hit)
        self.assertEqual(replay.api_calls, original.api_calls)
        self.assertEqual(replay.input_tokens, original.input_tokens)
        self.assertEqual(replay.latency_ms, original.latency_ms)
        transport.assert_called_once()
        serialized = next(self.cache_path.glob("*.json")).read_text()
        self.assertNotIn("unique prompt", serialized)
        self.assertNotIn("synthetic-key", serialized)

    def test_cache_key_varies_with_prompt_model_provider_and_settings(self):
        from src.pipeline.response_cache import response_key

        settings = {"temperature": 0, "max_output_tokens": 100}
        keys = {
            response_key("groq", "model", "prompt", settings),
            response_key("gemini", "model", "prompt", settings),
            response_key("groq", "other", "prompt", settings),
            response_key("groq", "model", "other", settings),
            response_key("groq", "model", "prompt", {**settings, "temperature": 1}),
        }
        self.assertEqual(len(keys), 5)

    @patch("src.pipeline.llm_client.sleep")
    def test_retries_rate_limits_and_network_errors_with_bounded_backoff(self, wait):
        transport = Mock(side_effect=[http_error(429, {"Retry-After": "3"}), requests.ConnectionError("offline"), groq_reply()])
        result = self.client(transport).generate_sql("prompt")
        self.assertEqual(result.status, "success")
        self.assertEqual(result.api_calls, 3)
        self.assertEqual([call.args[0] for call in wait.call_args_list], [3.0, 2])

    @patch("src.pipeline.llm_client.sleep")
    def test_stops_at_retry_budget_and_never_caches_http_errors(self, wait):
        transport = Mock(side_effect=[http_error(503), http_error(503), groq_reply()])
        client = self.client(transport, max_attempts=2)
        failed = client.generate_sql("prompt")
        self.assertEqual((failed.status, failed.api_calls, failed.input_tokens), ("service_unavailable", 2, None))
        self.assertNotIn("secret", failed.error)
        self.assertEqual(list(self.cache_path.glob("*.json")), [])
        wait.assert_called_once()
        self.assertEqual(client.generate_sql("prompt").status, "success")

    @patch("src.pipeline.llm_client.sleep")
    def test_does_not_retry_early_if_provider_wait_exceeds_budget(self, wait):
        transport = Mock(side_effect=http_error(429, {"Retry-After": "120"}))
        result = self.client(transport, max_retry_delay=5).generate_sql("prompt")
        self.assertEqual((result.status, result.api_calls), ("rate_limited", 1))
        wait.assert_not_called()

    def test_auth_errors_and_truncated_responses_are_not_cached(self):
        transport = Mock(side_effect=[http_error(401), groq_reply(finish="length")])
        client = self.client(transport)
        self.assertEqual(client.generate_sql("prompt").status, "configuration_error")
        truncated = client.generate_sql("prompt")
        self.assertEqual((truncated.status, truncated.input_tokens, truncated.output_tokens), ("invalid_response", 100, 25))
        self.assertEqual(list(self.cache_path.glob("*.json")), [])
        self.assertEqual(transport.call_count, 2)

    def test_missing_usage_stays_unknown(self):
        body = groq_reply()
        del body["usage"]
        reply = self.client(Mock(return_value=body)).generate_sql("prompt")
        self.assertEqual(reply.status, "success")
        self.assertIsNone(reply.input_tokens)
        self.assertIsNone(reply.output_tokens)
        self.assertIsNone(self.config.estimate_cost(reply.input_tokens, reply.output_tokens))

    def test_explicit_credentials_fall_back_to_colab_and_missing_key_makes_no_request(self):
        google = ModuleType("google")
        colab = ModuleType("google.colab")
        lookup = Mock(return_value="colab-key")
        colab.userdata = SimpleNamespace(
            get=lookup, SecretNotFoundError=KeyError, NotebookAccessError=PermissionError,
            TimeoutException=TimeoutError,
        )
        google.colab = colab
        with patch.dict(sys.modules, {"google": google, "google.colab": colab}):
            with patch.dict(os.environ, {"GROQ_API_KEY": "env-key"}, clear=True):
                self.assertEqual(get_api_key("groq"), "env-key")
                self.assertEqual(get_api_key("gemini"), "colab-key")
                lookup.assert_called_once_with("GEMINI_API_KEY")
        transport = Mock()
        result = LLMClient(self.config, transport=transport, credential_lookup=lambda _: None).generate_sql("p")
        self.assertEqual((result.status, result.api_calls), ("configuration_error", 0))
        transport.assert_not_called()

    def test_sql_extraction_preserves_literal_semicolons_and_rejects_ambiguous_blocks(self):
        self.assertEqual(extract_sql("Here it is:\n```sqlite\nSELECT ';';\n```"), "SELECT ';';")
        self.assertEqual(extract_sql("/* SQL */ -- test\nSELECT 1"), "/* SQL */ -- test\nSELECT 1")
        with self.assertRaises(ValueError):
            extract_sql("```sql\nSELECT 1\n```\n```sql\nSELECT 2\n```")
        with self.assertRaises(ValueError):
            extract_sql("I could not answer.")
