from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import perf_counter
import unittest

from src.pipeline import (
    BirdExample,
    BirdRecord,
    ColumnSchema,
    EvaluationStatus,
    ExecutionStatus,
    ForeignKey,
    build_prompt,
    evaluate_prediction,
    execute_sql,
    load_schema,
)


class PipelineIntegrationTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.database = Path(directory) / "bird sample #1.sqlite"
        with closing(sqlite3.connect(self.database)) as conn:
            conn.executescript(
                """
                CREATE TABLE authors (id INTEGER PRIMARY KEY, name TEXT);
                CREATE TABLE books (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    author_id INTEGER REFERENCES authors(id),
                    price REAL,
                    note TEXT
                );
                CREATE TABLE editions (
                    edition INTEGER, book_id INTEGER,
                    PRIMARY KEY (book_id, edition)
                );
                CREATE TABLE reviews (
                    book_id INTEGER, edition INTEGER,
                    FOREIGN KEY (book_id, edition) REFERENCES editions(book_id, edition)
                );
                CREATE TABLE "import "" notes" ("text; value" TEXT);
                CREATE TABLE edition_details (
                    book_id INTEGER, edition INTEGER,
                    FOREIGN KEY (book_id, edition) REFERENCES editions
                );
                CREATE VIEW book_prices AS SELECT price FROM books;
                INSERT INTO authors VALUES (1, 'Ada'), (2, 'Grace');
                INSERT INTO books (author_id, price, note) VALUES
                    (1, 10, NULL), (1, 10, NULL), (2, 25.5, 'reserved');
                """
            )

        record: BirdRecord = {
            "question_id": 17,
            "db_id": "library",
            "question": "What is the total price for each author?",
            "evidence": "Total price means the sum of the listed prices.",
            "SQL": (
                "SELECT a.name, SUM(b.price) FROM authors AS a "
                "JOIN books AS b ON a.id = b.author_id "
                "GROUP BY a.id ORDER BY a.name /* reference_only */"
            ),
        }
        self.example = BirdExample.from_bird(record, self.database)

    def test_schema_excludes_internal_tables_and_views(self):
        schema = load_schema(self.database)
        self.assertEqual(
            set(schema),
            {"authors", "books", "editions", "reviews", 'import " notes', "edition_details"},
        )
        self.assertEqual(
            schema["books"].columns,
            (
                ColumnSchema("id", "INTEGER", 1),
                ColumnSchema("author_id", "INTEGER", 0),
                ColumnSchema("price", "REAL", 0),
                ColumnSchema("note", "TEXT", 0),
            ),
        )
        self.assertEqual(schema['import " notes'].columns[0].name, "text; value")

    def test_schema_loads_primary_foreign_and_composite_keys(self):
        schema = load_schema(str(self.database))
        self.assertEqual(schema["authors"].primary_key, ("id",))
        self.assertEqual(schema["editions"].primary_key, ("book_id", "edition"))
        self.assertEqual(
            schema["books"].foreign_keys, (ForeignKey(("author_id",), "authors", ("id",)),)
        )
        self.assertEqual(
            schema["reviews"].foreign_keys,
            (ForeignKey(("book_id", "edition"), "editions", ("book_id", "edition")),),
        )
        self.assertEqual(
            schema["edition_details"].foreign_keys,
            (ForeignKey(("book_id", "edition"), "editions", (None, None)),),
        )

    def test_schema_subset_preserves_references_to_excluded_tables(self):
        schema = load_schema(self.database, table_names=["books"])
        self.assertEqual(list(schema), ["books"])
        self.assertEqual(schema["books"].foreign_keys[0].referenced_table, "authors")
        self.assertEqual(load_schema(self.database, table_names=[]), {})
        with self.assertRaisesRegex(ValueError, "Unknown tables: missing"):
            load_schema(self.database, table_names=["books", "missing"])

    def test_prompt_uses_question_evidence_and_keys_without_leaking_gold_sql(self):
        schema = load_schema(self.example.database_path)
        prompt = build_prompt(self.example.generation, schema)
        self.assertEqual(self.example.generation.question_id, 17)
        self.assertEqual(self.example.generation.db_id, "library")
        self.assertIn(self.example.generation.question, prompt)
        self.assertIn("Total price means the sum of the listed prices.", prompt)
        self.assertIn('"price" REAL', prompt)
        self.assertIn('PRIMARY KEY ("book_id", "edition")', prompt)
        self.assertIn('FOREIGN KEY ("author_id") REFERENCES "authors" ("id")', prompt)
        self.assertIn('CREATE TABLE "import "" notes"', prompt)
        self.assertIn("SQLite SELECT", prompt)
        self.assertNotIn(self.example.gold_sql, prompt)
        self.assertNotIn("reference_only", prompt)
        self.assertFalse(hasattr(self.example.generation, "gold_sql"))
        self.assertNotIn("reference_only", repr(self.example))
        changed_reference = replace(self.example, gold_sql="SELECT 'other reference'")
        self.assertEqual(build_prompt(changed_reference.generation, schema), prompt)

    def test_prompt_supports_absent_evidence_and_a_schema_subset(self):
        record: BirdRecord = {
            "question_id": "18",
            "db_id": "library",
            "question": "Count books",
            "SQL": "SELECT 3",
        }
        example = BirdExample.from_bird(record, str(self.database))
        schema = load_schema(example.database_path, table_names=["books"])
        prompt = build_prompt(example.generation, schema)
        self.assertIsNone(example.generation.evidence)
        self.assertIn("BIRD evidence: (none provided)", prompt)
        self.assertIn('CREATE TABLE "books"', prompt)
        self.assertNotIn('CREATE TABLE "authors"', prompt)

    def test_executor_returns_join_aggregation_and_latency(self):
        result = execute_sql(self.database, self.example.gold_sql)
        self.assertEqual(result.status, ExecutionStatus.SUCCESS)
        self.assertEqual(result.columns, ("name", "SUM(b.price)"))
        self.assertEqual(result.rows, (("Ada", 20.0), ("Grace", 25.5)))
        self.assertGreaterEqual(result.latency_ms, 0)
        self.assertIsNone(result.error)

    def test_executor_returns_duplicate_null_and_empty_results(self):
        duplicates = execute_sql(self.database, "SELECT note FROM books WHERE author_id = 1")
        self.assertEqual(duplicates.status, ExecutionStatus.SUCCESS)
        self.assertEqual(duplicates.rows, ((None,), (None,)))
        empty = execute_sql(self.database, "SELECT note FROM books WHERE id < 0")
        self.assertEqual(empty.status, ExecutionStatus.SUCCESS)
        self.assertEqual(empty.rows, ())
        self.assertEqual(empty.columns, ("note",))

    def test_executor_reports_invalid_sql(self):
        for sql in ("SELECT FROM books", "SELECT missing FROM books", "-- comment only"):
            with self.subTest(sql=sql):
                result = execute_sql(self.database, sql)
                self.assertEqual(result.status, ExecutionStatus.ERROR)
                self.assertTrue(result.error)
                self.assertEqual(result.rows, ())

    def test_read_only_connection_does_not_create_a_missing_database(self):
        missing = self.database.with_name("missing.sqlite")
        result = execute_sql(missing, "SELECT 1")
        self.assertEqual(result.status, ExecutionStatus.ERROR)
        with self.assertRaises(sqlite3.OperationalError):
            load_schema(missing)
        self.assertFalse(missing.exists())

    def test_executor_interrupts_long_running_queries_and_discards_partial_rows(self):
        started = perf_counter()
        result = execute_sql(
            self.database,
            "WITH RECURSIVE n(x) AS (VALUES(1) UNION ALL SELECT x + 1 FROM n) SELECT x FROM n",
            timeout_seconds=0.02,
        )
        self.assertEqual(result.status, ExecutionStatus.TIMEOUT)
        self.assertTrue(result.error)
        self.assertEqual(result.rows, ())
        self.assertLess(perf_counter() - started, 5)
        self.assertEqual(execute_sql(self.database, "SELECT 1").rows, ((1,),))

    def test_executor_rejects_invalid_timeout_configuration(self):
        for timeout in (0, -1, float("inf"), float("nan")):
            with self.subTest(timeout=timeout):
                with self.assertRaises(ValueError):
                    execute_sql(self.database, "SELECT 1", timeout_seconds=timeout)

    def test_executor_prevents_database_and_connection_modifications(self):
        original = self.database.read_bytes()
        copy_path = self.database.with_name("copy.sqlite")
        statements = [
            "DELETE FROM books",
            "INSERT INTO books (price) VALUES (100) RETURNING id",
            "WITH chosen AS (SELECT 1) UPDATE books SET price = 0 WHERE id IN chosen",
            "DROP TABLE books",
            "CREATE TEMP TABLE temporary (value INTEGER)",
            "ATTACH DATABASE ':memory:' AS other",
            "VACUUM INTO '" + str(copy_path).replace("'", "''") + "'",
            "PRAGMA user_version = 2",
            "SELECT load_extension('unavailable')",
        ]
        for sql in statements:
            with self.subTest(sql=sql):
                result = execute_sql(self.database, sql)
                self.assertEqual(result.status, ExecutionStatus.ERROR)
                self.assertTrue(result.error)
        self.assertEqual(self.database.read_bytes(), original)
        self.assertFalse(copy_path.exists())

    def test_executor_rejects_multiple_statements_and_accepts_literal_semicolons(self):
        for sql in ("SELECT 1; SELECT 2", "SELECT 1; DELETE FROM books"):
            with self.subTest(sql=sql):
                self.assertEqual(execute_sql(self.database, sql).status, ExecutionStatus.ERROR)
        result = execute_sql(self.database, "SELECT ';' AS divider; -- comment")
        self.assertEqual(result.status, ExecutionStatus.SUCCESS)
        self.assertEqual(result.rows, ((";",),))
        self.assertEqual(execute_sql(self.database, "SELECT COUNT(*) FROM books").rows, ((3,),))

    def test_evaluator_reports_correct_and_incorrect_predictions(self):
        correct = evaluate_prediction(
            self.example,
            "SELECT authors.name, total(books.price) FROM authors "
            "JOIN books ON authors.id = books.author_id GROUP BY authors.id",
        )
        self.assertEqual(correct.status, EvaluationStatus.CORRECT)
        self.assertTrue(correct.is_correct)
        self.assertEqual((correct.question_id, correct.db_id), (17, "library"))

        incorrect = evaluate_prediction(self.example, "SELECT 'Ada', 20")
        self.assertEqual(incorrect.status, EvaluationStatus.INCORRECT)
        self.assertFalse(incorrect.is_correct)

    def test_evaluator_passes_through_the_comparison_mode(self):
        prediction = self.example.gold_sql.replace("ORDER BY a.name", "ORDER BY a.name DESC")
        self.assertTrue(evaluate_prediction(self.example, prediction).is_correct)
        result = evaluate_prediction(self.example, prediction, order_sensitive=True)
        self.assertEqual(result.status, EvaluationStatus.INCORRECT)

    def test_evaluator_distinguishes_prediction_and_reference_failures(self):
        prediction_failure = evaluate_prediction(self.example, "invalid SQL")
        self.assertEqual(prediction_failure.status, EvaluationStatus.PREDICTION_FAILED)
        self.assertEqual(prediction_failure.prediction.status, ExecutionStatus.ERROR)
        self.assertEqual(prediction_failure.reference.status, ExecutionStatus.SUCCESS)
        self.assertFalse(prediction_failure.is_correct)

        invalid_reference = replace(self.example, gold_sql="SELECT unknown FROM books")
        for prediction in ("SELECT 1", "invalid SQL"):
            with self.subTest(prediction=prediction):
                result = evaluate_prediction(invalid_reference, prediction)
                self.assertEqual(result.status, EvaluationStatus.REFERENCE_FAILED)
                self.assertEqual(result.reference.status, ExecutionStatus.ERROR)
                self.assertFalse(result.is_correct)

    def test_evaluator_can_match_two_successful_empty_results(self):
        example = replace(self.example, gold_sql="SELECT name FROM authors WHERE id < 0")
        result = evaluate_prediction(example, "SELECT note FROM books WHERE id < 0")
        self.assertEqual(result.status, EvaluationStatus.CORRECT)
