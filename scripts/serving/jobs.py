"""Eight small, independent coding jobs. The model sees only SPEC; the hidden unittest file decides pass or fail."""

JOBS = {
    "lru": """Write lru.py with class LRUCache(capacity: int).
- get(key) returns the stored value, or -1 if the key is missing; a successful get makes the key most recently used.
- put(key, value) inserts or updates the key and makes it most recently used. When inserting a new key would exceed
  capacity, first evict the least recently used key.
- capacity is at least 1. Keys are hashable, values any object. Use only the standard library.""",

    "intervals": """Write intervals.py with merge_intervals(intervals) -> list.
- intervals is a list of [start, end] pairs of ints with start <= end, in any order.
- Return a new list of [start, end] lists, sorted by start, where every overlapping or touching pair is merged
  ([1, 3] and [3, 5] touch and become [1, 5]; [1, 2] and [3, 4] do not touch).
- An empty input returns []. Do not modify the input list.""",

    "tokenizer": """Write tokenizer.py with tokenize(expr: str) -> list of str.
- Tokens are: numbers (digits with at most one decimal point, like 42, 3.14, .5), identifiers (a letter or underscore
  followed by letters, digits or underscores), and the single-character operators + - * / ^ ( ) and comma.
- Whitespace separates tokens and is dropped. A number directly followed by a letter is an error.
- Return the tokens as strings in order. Raise ValueError for any other character or a malformed number (like 1.2.3).""",

    "csvparse": """Write csvparse.py with parse_csv(text: str) -> list of lists of str, without the csv module.
- Fields are separated by commas, records by \\n or \\r\\n.
- A field may be wrapped in double quotes; inside quotes, commas and line breaks are literal and "" stands for one ".
- A final line break does not start an extra record. An empty string returns [].
- Unquoted fields are returned exactly as written (no trimming). Raise ValueError for an unterminated quoted field.""",

    "ratelimit": """Write ratelimit.py with class TokenBucket(rate: float, capacity: float, clock=time.monotonic).
- The bucket starts full (capacity tokens). Tokens refill continuously at `rate` per second, never above capacity.
- allow(n=1) -> bool: if at least n tokens are available now, remove n and return True; otherwise remove nothing and
  return False.
- Always read the time by calling clock() (tests pass a fake clock). n is a positive number.""",

    "trie": """Write trie.py with class Trie.
- insert(word: str) adds a word (inserting twice is harmless).
- search(word) -> bool: True only if that exact word was inserted.
- starts_with(prefix) -> bool: True if any inserted word starts with prefix (the empty prefix is True once any word
  exists, False for an empty trie).
- words_with_prefix(prefix) -> list of str: every inserted word starting with prefix, sorted, without duplicates.""",

    "matrix": """Write matrix.py with class Matrix(rows) where rows is a non-empty list of equal-length non-empty lists of
numbers (raise ValueError otherwise).
- shape: a property returning (row_count, column_count).
- a + b: element-wise sum, ValueError if shapes differ.
- a * b: matrix product when b is a Matrix (ValueError if inner sizes differ); when b is an int or float, scale every
  element.
- transpose() returns a new Matrix. a == b compares shapes and values. rows are copied, never shared with the caller.
- to_list() returns the rows as a new list of lists.""",

    "difflines": """Write difflines.py with diff_lines(a: list[str], b: list[str]) -> list[str].
- Produce a line diff that turns a into b, built from a longest common subsequence: each output line is "  " + line
  (in both), "- " + line (only in a) or "+ " + line (only in b).
- The kept lines ("  ") must be a longest common subsequence of a and b.
- Reading only "  " and "- " lines in order gives back a; reading only "  " and "+ " lines in order gives back b.
- Within each changed region, put the "- " lines before the "+ " lines.""",
}
