import tempfile
import unittest
from pathlib import Path

from prompt_cache_ledger.errors import InputError
from prompt_cache_ledger.io import normalize_record, read_records


class IoTests(unittest.TestCase):
    def test_normalize_basic_record(self):
        record = normalize_record({"prompt": "p", "response": "r"}, 1)
        self.assertEqual(record.request_id, "line-1")
        self.assertEqual(record.model, "unknown")

    def test_normalize_uses_id_alias(self):
        record = normalize_record({"id": "abc", "input": "p"}, 1)
        self.assertEqual(record.request_id, "abc")

    def test_normalize_messages_as_json(self):
        record = normalize_record({"messages": [{"role": "user", "content": "hi"}]}, 1)
        self.assertIn("content", record.prompt)

    def test_normalize_token_aliases(self):
        record = normalize_record({"prompt": "p", "prompt_tokens": "3", "completion_tokens": "4"}, 1)
        self.assertEqual(record.input_tokens, 3)
        self.assertEqual(record.output_tokens, 4)

    def test_normalize_cached_alias(self):
        record = normalize_record({"prompt": "p", "cache_read_input_tokens": "2"}, 1)
        self.assertEqual(record.cached_input_tokens, 2)

    def test_normalize_latency_alias(self):
        record = normalize_record({"prompt": "p", "duration_ms": "12.5"}, 1)
        self.assertEqual(record.latency_ms, 12.5)

    def test_metadata_preserved(self):
        record = normalize_record({"prompt": "p", "team": "ops"}, 1)
        self.assertEqual(record.metadata["team"], "ops")

    def test_missing_prompt_raises(self):
        with self.assertRaises(InputError):
            normalize_record({"response": "r"}, 1)

    def test_non_mapping_raises(self):
        with self.assertRaises(InputError):
            normalize_record([], 1)  # type: ignore[arg-type]

    def test_read_jsonl(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "logs.jsonl"
            path.write_text('{"request_id":"a","prompt":"p"}\n\n', encoding="utf-8")
            records = list(read_records(str(path)))
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0].request_id, "a")

    def test_read_invalid_jsonl_raises(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "logs.jsonl"
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(InputError):
                list(read_records(str(path)))

    def test_read_csv(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "logs.csv"
            path.write_text("request_id,prompt\nc,p\n", encoding="utf-8")
            records = list(read_records(str(path)))
            self.assertEqual(records[0].request_id, "c")

    def test_unsupported_suffix(self):
        with self.assertRaises(InputError):
            list(read_records("logs.txt"))

    def test_missing_input_file(self):
        with self.assertRaises(InputError):
            list(read_records("missing.jsonl"))

    def test_bad_number_falls_back(self):
        record = normalize_record({"prompt": "one two", "input_tokens": "bad"}, 1)
        self.assertEqual(record.input_tokens, 2)


if __name__ == "__main__":
    unittest.main()
