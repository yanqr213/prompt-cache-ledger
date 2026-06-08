import unittest

from prompt_cache_ledger.fingerprint import (
    common_prefix_tokens,
    estimate_tokens,
    normalize_prompt,
    prefix_fingerprint,
    prefix_text,
    prompt_fingerprint,
    stable_hash,
)


class FingerprintTests(unittest.TestCase):
    def test_normalize_trims_spaces(self):
        self.assertEqual(normalize_prompt("  a   b\nc  "), "a b c")

    def test_normalize_empty(self):
        self.assertEqual(normalize_prompt(" \n "), "")

    def test_prompt_fingerprint_stable(self):
        self.assertEqual(prompt_fingerprint("a b"), prompt_fingerprint(" a   b "))

    def test_prompt_fingerprint_changes(self):
        self.assertNotEqual(prompt_fingerprint("a b"), prompt_fingerprint("a c"))

    def test_prefix_text_limits_tokens(self):
        self.assertEqual(prefix_text("one two three", 2), "one two")

    def test_prefix_text_handles_punctuation(self):
        self.assertEqual(prefix_text("hello, world", 3), "hello , world")

    def test_prefix_fingerprint_stable_for_same_prefix(self):
        self.assertEqual(prefix_fingerprint("a b c", 2), prefix_fingerprint("a b d", 2))

    def test_prefix_fingerprint_changes_for_prefix_change(self):
        self.assertNotEqual(prefix_fingerprint("a b c", 2), prefix_fingerprint("a x c", 2))

    def test_common_prefix_tokens(self):
        self.assertEqual(common_prefix_tokens("a b c", "a b d"), 2)

    def test_common_prefix_tokens_zero(self):
        self.assertEqual(common_prefix_tokens("x b c", "a b d"), 0)

    def test_estimate_tokens_empty(self):
        self.assertEqual(estimate_tokens(""), 0)

    def test_estimate_tokens_words_and_punctuation(self):
        self.assertEqual(estimate_tokens("hello, world!"), 4)

    def test_stable_hash_length(self):
        self.assertEqual(len(stable_hash(["a"], length=10)), 10)

    def test_stable_hash_separates_parts(self):
        self.assertNotEqual(stable_hash(["ab", "c"]), stable_hash(["a", "bc"]))


if __name__ == "__main__":
    unittest.main()
