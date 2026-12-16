from contextlib import closing
import csv
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import requests

from experiments.pipeline_baselines import ExperimentPaused, SHARED_SUBSET_PATH, run_baselines
from src.pipeline import LLMClient, ModelConfig


class BaselineTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.dev_json = self.root / "dev.json"
        self.database_root = self.root / "dev_databases"
        database = self.database_root / "inventory" / "inventory.sqlite"
        database.parent.mkdir(parents=True)
        with closing(sqlite3.connect(database)) as conn:
            conn.executescript("CREATE TABLE items (id INTEGER); INSERT INTO items VALUES (1), (1), (2);")
        # Synthetic records with the full split's shape. No benchmark data or network.
        self.records = [{
            "question_id": index, "db_id": "inventory", "difficulty": "simple",
            "question": f"Show IDs for synthetic question {index}.", "evidence": "Use items.id.",
            "SQL": "SELECT id FROM items /* private gold marker */",
        } for index in reversed(range(1534))]
        self.dev_json.write_text(json.dumps(self.records), encoding="utf-8")
        self.shared_ids = json.loads(SHARED_SUBSET_PATH.read_text(encoding="utf-8-sig"))
        self.default_output = self.root / "results"
        self.req = []
        self.transport = Mock(side_effect=self.reply)

    def reply(self, request, _timeout):
        body = request.json
        model = body["model"]
        prompt = body["messages"][0]["content"]
        self.req.append((model, prompt))
        query = "SELECT DISTINCT id FROM items ORDER BY id DESC" if model == "strong" else "SELECT 3"
        return {
            "choices": [{"message": {"content": query}, "finish_reason": "stop"}],
            "model": model,
            "usage": {"prompt_tokens": 125, "completion_tokens": 25},
        }

    def run_experiment(self, **overrides):
        def client_factory(model, cache):
            return LLMClient(
                model, cache=cache, transport=self.transport,
                credential_lookup=lambda _: "mock-key",
            )

        settings = dict(
            dataset_path=self.dev_json, database_root=self.database_root, limit=2,
            output_dir=self.default_output, cache_dir=self.root / "cache",
            strong=ModelConfig("groq", "strong", 1.0, 2.0),
            cheap=ModelConfig("groq", "cheap", 0.50, 1.0), client_factory=client_factory,
        )
        return run_baselines(**{**settings, **overrides})

    def rows(self, condition, output=None):
        path = (output or self.default_output) / f"condition_{condition.lower()}.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def test_paired_results_use_identical_prompts_and_bird_scoring(self):
        summary = self.run_experiment()
        self.assertEqual(self.transport.call_count, 4)
        a, b = self.rows("A"), self.rows("B")
        self.assertEqual([row["question_id"] for row in a], self.shared_ids[:2])
        self.assertEqual([row["question_id"] for row in b], self.shared_ids[:2])
        self.assertEqual([row["prompt_sha256"] for row in a], [row["prompt_sha256"] for row in b])
        for index in range(0, 4, 2):
            first, second = self.req[index][1], self.req[index + 1][1]
            self.assertEqual(first, second)
            self.assertIn(f"synthetic question {self.shared_ids[index // 2]}.", first)
            self.assertIn('CREATE TABLE "items"', first)
            self.assertIn("Use items.id.", first)
            self.assertNotIn("private gold marker", first)
        self.assertTrue(all(row["correct"] for row in a))
        self.assertFalse(any(row["correct"] for row in b))
        self.assertEqual(summary[0]["execution_accuracy"], 1)
        self.assertEqual(summary[1]["execution_accuracy"], 0)
        self.assertEqual(summary[0]["total_observed_tokens"], 300)
        self.assertAlmostEqual(summary[0]["total_estimated_list_cost_usd"], 0.00035)
        self.assertIsNone(a[0]["actual_charge_usd"])
        self.assertEqual(summary[0]["failures"], 0)
        self.assertEqual(summary[1]["failure_rate"], 0)
        with (self.default_output / "baseline_summary.csv").open(encoding="utf-8", newline="") as stream:
            self.assertEqual([line["condition"] for line in csv.DictReader(stream)], ["A", "B"])

    def test_smoke_cache_is_reused_and_completed_rows_are_skipped(self):
        self.run_experiment(output_dir=self.root / "smoke", limit=1)
        self.assertEqual(self.transport.call_count, 2)
        result = self.run_experiment()
        self.assertEqual(self.transport.call_count, 4)
        self.assertTrue(self.rows("A")[0]["cache_hit"])
        self.assertEqual(self.rows("A")[0]["live_api_call_count"], 0)
        self.assertEqual(result[0]["api_call_count"], 2)
        self.assertEqual(result[0]["live_api_call_count"], 1)
        self.assertEqual(self.run_experiment(), result)
        self.assertEqual(self.transport.call_count, 4)

    def test_resumes_after_interruption_and_repairs_partial_tail(self):
        def interrupted(request, timeout):
            model = request.json["model"]
            if model == "cheap":
                raise KeyboardInterrupt
            return self.reply(request, timeout)

        self.transport.side_effect = interrupted
        with self.assertRaises(KeyboardInterrupt):
            self.run_experiment()
        self.assertEqual(len(self.rows("A")), 1)
        self.assertEqual(len(self.rows("B")), 0)
        with (self.default_output / "condition_b.jsonl").open("ab") as stream:
            stream.write(b'{"question_id":')
        self.transport.side_effect = self.reply
        self.transport.reset_mock()
        summary = self.run_experiment()
        self.assertEqual(self.transport.call_count, 3)
        self.assertEqual([row["question_id"] for row in self.rows("B")], self.shared_ids[:2])
        self.assertEqual(summary[0]["completed_questions"], 2)

    def test_rejects_mini_dev_before_any_requests(self):
        self.dev_json.write_text(json.dumps(self.records[:500]), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "full BIRD Dev"):
            self.run_experiment()
        self.transport.assert_not_called()

    def test_rejects_dataset_without_explicit_question_ids(self):
        for record in self.records:
            del record["question_id"]
        self.dev_json.write_text(json.dumps(self.records), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unique integer question_id"):
            self.run_experiment(limit=1)
        self.transport.assert_not_called()

    def test_validates_the_last_shared_id_before_making_smoke_requests(self):
        missing_id = self.shared_ids[-1]
        for record in self.records:
            if record["question_id"] == missing_id:
                record["question_id"] = 9999
        self.dev_json.write_text(json.dumps(self.records), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, rf"shared question IDs missing.*{missing_id}"):
            self.run_experiment(limit=1)
        self.transport.assert_not_called()

    def test_optional_subset_file_must_match_the_shared_ids_in_order(self):
        override = self.root / "subset_ids.json"
        for ids in (self.shared_ids[::-1], self.shared_ids[:-1] + [9999]):
            with self.subTest(ids=ids[:3]):
                override.write_text(json.dumps(ids), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "match the shared IDs and order"):
                    self.run_experiment(subset_path=override)
        for ids in (self.shared_ids[:-1], self.shared_ids[:-1] + [self.shared_ids[0]],
                    [str(self.shared_ids[0]), *self.shared_ids[1:]]):
            override.write_text(json.dumps(ids), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "500 unique integer question IDs"):
                self.run_experiment(subset_path=override)
        self.transport.assert_not_called()
        override.write_text(json.dumps(self.shared_ids, indent=2), encoding="utf-8")
        self.run_experiment(subset_path=override, limit=1)
        self.assertEqual([row["question_id"] for row in self.rows("A")], self.shared_ids[:1])

    def test_detects_resume_mismatch_for_a_different_smoke_limit(self):
        self.run_experiment(limit=1)
        self.assertEqual(self.rows("A")[0]["question_id"], self.shared_ids[0])
        with self.assertRaisesRegex(ValueError, "Run inputs changed"):
            self.run_experiment()
        self.assertEqual(self.transport.call_count, 2)

    def test_missing_credentials_pause_without_a_completed_result(self):
        def client_factory(model, cache):
            return LLMClient(
                model, cache=cache, transport=self.transport, credential_lookup=lambda _: None,
            )

        with self.assertRaisesRegex(ExperimentPaused, "Missing groq API key"):
            self.run_experiment(client_factory=client_factory)
        self.assertEqual(self.rows("A"), [])
        self.assertTrue((self.default_output / "baseline_summary.csv").exists())
        self.transport.assert_not_called()

    def test_rate_limited_question_resumes_and_keeps_real_call_count(self):
        response = requests.Response()
        response.status_code = 429
        response.headers["Retry-After"] = "3600"
        self.transport.side_effect = requests.HTTPError(response=response)
        with self.assertRaisesRegex(ExperimentPaused, "HTTP 429"):
            self.run_experiment(limit=None)
        self.assertEqual(self.rows("A"), [])
        self.assertEqual(self.transport.call_count, 1)
        with (self.default_output / "baseline_summary.csv").open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                self.assertEqual(row["run_mode"], "full")
                self.assertEqual(row["run_status"], "incomplete")
                self.assertEqual(row["expected_questions"], "500")
                self.assertEqual(row["pending_questions"], "500")
                self.assertEqual(row["execution_accuracy"], "")
                self.assertIn("HTTP 429", row["pause_reason"])

        self.transport.side_effect = self.reply
        summary = self.run_experiment(limit=None)
        self.assertEqual(self.rows("A")[0]["prior_paused_api_call_count"], 1)
        self.assertEqual(summary[0]["paused_api_call_count"], 1)
        self.assertEqual(summary[0]["live_api_call_count"], 501)
        for condition, row in zip(("A", "B"), summary):
            self.assertEqual(row["run_status"], "complete")
            self.assertEqual(row["completed_questions"], 500)
            self.assertEqual(row["pending_questions"], 0)
            self.assertEqual([item["question_id"] for item in self.rows(condition)], self.shared_ids)
