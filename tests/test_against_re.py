"""Every test compares rexen with Python's own `re` on the same pattern and input."""

import random
import re

import pytest

import rexen


def same(pattern, string, method="search"):
    want = getattr(re.compile(pattern), method)(string)
    got = getattr(rexen.compile(pattern), method)(string)
    if want is None:
        assert got is None, (pattern, string, method, got)
        return
    assert got is not None, (pattern, string, method, want)
    spans = [want.span(i) for i in range(len(want.groups()) + 1)]
    assert [got.span(i) for i in range(len(spans))] == spans, (pattern, string, method)
    assert got.groups() == want.groups()


CASES = [
    ("abc", ["xxabcxx", "ab", ""]),
    ("a.c", ["abc", "a\nc", "ac"]),
    ("a*", ["", "aaa", "baaa"]),
    ("a+?b", ["aaab", "b"]),
    ("a{2,3}", ["a", "aa", "aaaa"]),
    ("a{,2}b", ["aaab", "b"]),
    ("a{2}", ["aaa"]),
    ("x{", ["x{"]),
    ("x{a}", ["x{a}"]),
    ("x{}", ["x{}"]),
    ("[a-c]+", ["xxabcabd"]),
    ("[^a-c\\d]+", ["abc12def"]),
    ("[]a]+", ["]a]b"]),
    ("[a-]+", ["a-a-b"]),
    ("\\d+\\s\\w+", ["year 2024 is"]),
    ("\\bfoo\\b", ["a foo b", "afoo", "foo"]),
    ("\\Bfoo", ["afoo", "foo"]),
    ("^ab$", ["ab", "ab\n", "ab\n\n"]),
    ("ab\\Z", ["ab\n", "ab"]),
    ("(a)(b)?", ["a", "ab"]),
    ("(a|ab)(c|bcd)(d*)", ["abcd"]),
    ("(?:a|b)+", ["abab"]),
    ("(?P<x>a+)(?P=x)", ["aaaa", "aaa"]),
    ("(a+)b\\1", ["aabaa", "aaba"]),
    ("(a*)*", ["b", "aa"]),
    ("(a?)*", ["b"]),
    ("(a|)*", ["aa"]),
    ("(?:(a)|b)+", ["ab", "ba"]),
    ("(a*)+b", ["aab"]),
    ("(a*?)+?b", ["aab"]),
    ("(|a)+", ["aa"]),
    ("((a)|b)*?c", ["abac"]),
    ("\\x41\\n\\t", ["A\n\t"]),
    ("é+", ["café"]),
    ("\\w+", ["naïve_über"]),
]


@pytest.mark.parametrize("pattern,strings", CASES, ids=[c[0] for c in CASES])
def test_cases(pattern, strings):
    for s in strings:
        for method in ("search", "match", "fullmatch"):
            same(pattern, s, method)


def test_match_object_api():
    m = rexen.compile(r"(?P<key>\w+)=(?P<val>\d*)").search("  k=  x=12")
    assert m.group() == "k="
    assert m.group("key", "val") == ("k", "")
    assert m.groupdict() == {"key": "k", "val": ""}
    assert m.span(2) == (4, 4)
    assert rexen.compile(r"(a)|(b)").match("b").groups("-") == ("-", "b")


def test_findall_matches_re():
    for pat, s in [(r"\d+", "a1b22c333"), (r"(a)(b)?", "abaab"), (r"a*", "baaab"),
                   (r"(x)", "xxx")]:
        assert rexen.compile(pat).findall(s) == re.findall(pat, s), pat


@pytest.mark.parametrize("pattern", [
    "a**", "*a", "(a", "a)", "[a", "a{3,2}", "\\", "\\q", "^*", "(?P<1>a)",
    "\\2(a)(b)", "(a\\1)", "[z-a]", "{2}", "a{1}{2}", "(?P=nope)",
])
def test_errors_where_re_errors(pattern):
    with pytest.raises(re.error):
        re.compile(pattern)
    with pytest.raises(rexen.RegexError):
        rexen.compile(pattern)


@pytest.mark.parametrize("pattern", ["(?<=a)b", "(?=a)", "a*+", "(?>a)", "(?i)a"])
def test_unsupported_features_raise_instead_of_misreading(pattern):
    re.compile(pattern)  # valid for re...
    with pytest.raises(rexen.RegexError):  # ...but rexen must not read it differently
        rexen.compile(pattern)


# random differential testing

def random_pattern(rng, depth=0):
    r = rng.random()
    if depth > 3 or r < 0.3:
        return rng.choice(["a", "b", ".", "[ab]", "[^a]", "\\w", "^", "$", "\\b"])
    if r < 0.5:
        return random_pattern(rng, depth + 1) + random_pattern(rng, depth + 1)
    if r < 0.6:
        return random_pattern(rng, depth + 1) + "|" + random_pattern(rng, depth + 1)
    if r < 0.75:
        return "(" + random_pattern(rng, depth + 1) + ")"
    if r < 0.85:
        return "(?:" + random_pattern(rng, depth + 1) + ")"
    q = rng.choice(["*", "+", "?", "{1,2}", "{0,1}", "{2}", "*?", "+?", "??"])
    body = random_pattern(rng, depth + 1)
    if body in ("^", "$", "\\b") or body[-1:] in "*+?}":
        body = "(?:" + body + ")"
    return body + q


@pytest.mark.parametrize("seed", range(40))
def test_random_patterns_agree_with_re(seed):
    rng = random.Random(seed)
    for _ in range(25):
        pattern = random_pattern(rng)
        try:
            re.compile(pattern)
        except re.error:
            continue
        for _ in range(8):
            s = "".join(rng.choice("ab \n") for _ in range(rng.randint(0, 7)))
            for method in ("search", "match", "fullmatch"):
                same(pattern, s, method)
