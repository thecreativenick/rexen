"""Backtracking matcher with Python `re` semantics.

This is the reference engine: it supports everything the parser does, including
backreferences, and it follows sre's rules exactly where they are subtle (a loop iteration
that matches the empty string ends the loop; captures from earlier iterations stay set).
It can take exponential time on patterns like (a*)*b; the linear-time engine is planned.
"""

from __future__ import annotations

import sys

from .parser import (MAXREPEAT, Alt, Any, Assert, Backref, CharClass, Group, Literal, Parsed,
                     Repeat, Seq, parse)


def _is_word(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _cat(kind: str, ch: str) -> bool:
    if kind == "d":
        return ch.isdecimal()
    if kind == "w":
        return _is_word(ch)
    if kind == "s":
        return ch.isspace()
    return not _cat(kind.lower(), ch)


def class_matches(cc: CharClass, ch: str) -> bool:
    hit = False
    for item in cc.items:
        if item[0] == "char":
            hit = item[1] == ch
        elif item[0] == "range":
            hit = item[1] <= ch <= item[2]
        else:
            hit = _cat(item[1], ch)
        if hit:
            break
    return hit != cc.negated


class Match:
    def __init__(self, pattern: "Pattern", string: str, caps: list):
        self.re = pattern
        self.string = string
        self._caps = caps  # index 0 is the whole match

    def span(self, g: int | str = 0) -> tuple[int, int]:
        c = self._caps[self._index(g)]
        return c if c is not None else (-1, -1)

    def start(self, g=0) -> int:
        return self.span(g)[0]

    def end(self, g=0) -> int:
        return self.span(g)[1]

    def group(self, *gs):
        if not gs:
            gs = (0,)
        vals = []
        for g in gs:
            c = self._caps[self._index(g)]
            vals.append(None if c is None else self.string[c[0]:c[1]])
        return vals[0] if len(vals) == 1 else tuple(vals)

    def groups(self, default=None) -> tuple:
        return tuple(default if c is None else self.string[c[0]:c[1]] for c in self._caps[1:])

    def groupdict(self, default=None) -> dict:
        return {name: (self.group(i) if self._caps[i] is not None else default)
                for name, i in self.re.groupindex.items()}

    def _index(self, g) -> int:
        if isinstance(g, str):
            if g not in self.re.groupindex:
                raise IndexError("no such group")
            return self.re.groupindex[g]
        if not 0 <= g < len(self._caps):
            raise IndexError("no such group")
        return g

    def __repr__(self):
        return f"<rexen.Match object; span={self.span()}, match={self.group()!r}>"


class Pattern:
    def __init__(self, pattern: str):
        self.pattern = pattern
        parsed: Parsed = parse(pattern)
        self.ast = parsed.ast
        self.groups = parsed.groups
        self.groupindex = dict(parsed.names)

    def match(self, string: str, pos: int = 0) -> Match | None:
        return self._at(string, pos, full=False)

    def fullmatch(self, string: str, pos: int = 0) -> Match | None:
        return self._at(string, pos, full=True)

    def search(self, string: str, pos: int = 0) -> Match | None:
        for start in range(pos, len(string) + 1):
            m = self._at(string, start, full=False)
            if m is not None:
                return m
        return None

    def findall(self, string: str) -> list:
        out, pos = [], 0
        while pos <= len(string):
            m = self.search(string, pos)
            if m is None:
                break
            if self.groups == 0:
                out.append(m.group())
            elif self.groups == 1:
                out.append(m.group(1) or "")
            else:
                out.append(m.groups(""))
            pos = m.end() + 1 if m.end() == m.start() else m.end()
        return out

    def _at(self, s: str, start: int, full: bool) -> Match | None:
        caps: list = [None] * (self.groups + 1)
        n = len(s)
        final = (lambda i: i if i == n else None) if full else (lambda i: i)
        old = sys.getrecursionlimit()
        sys.setrecursionlimit(max(old, 20000 + 40 * n))
        try:
            end = _Matcher(s, caps).m(self.ast, start, final)
        finally:
            sys.setrecursionlimit(old)
        if end is None:
            return None
        caps[0] = (start, end)
        return Match(self, s, caps)


class _Matcher:
    def __init__(self, s: str, caps: list):
        self.s = s
        self.n = len(s)
        self.caps = caps

    def m(self, node, i: int, k):
        """Match node at i, then call k(end). Returns the final end position or None."""
        s, n = self.s, self.n
        if node is None:
            return k(i)
        t = type(node)
        if t is Literal:
            return k(i + 1) if i < n and s[i] == node.ch else None
        if t is Any:
            return k(i + 1) if i < n and s[i] != "\n" else None
        if t is CharClass:
            return k(i + 1) if i < n and class_matches(node, s[i]) else None
        if t is Seq:
            parts = node.parts

            def go(idx, j):
                if idx == len(parts):
                    return k(j)
                return self.m(parts[idx], j, lambda e: go(idx + 1, e))
            return go(0, i)
        if t is Alt:
            for opt in node.options:
                r = self.m(opt, i, k)
                if r is not None:
                    return r
            return None
        if t is Group:
            g = node.index

            def close(j):
                saved = self.caps[g]
                self.caps[g] = (i, j)
                r = k(j)
                if r is None:
                    self.caps[g] = saved
                return r
            return self.m(node.body, i, close)
        if t is Repeat:
            return self.repeat(node, 0, i, -1, k)
        if t is Backref:
            c = self.caps[node.index]
            if c is None:
                return None
            text = s[c[0]:c[1]]
            return k(i + len(text)) if s.startswith(text, i) else None
        if t is Assert:
            kind = node.kind
            if kind in ("^", "A"):
                ok = i == 0
            elif kind == "$":
                ok = i == n or (i == n - 1 and s[i] == "\n")
            elif kind == "Z":
                ok = i == n
            else:
                before = i > 0 and _is_word(s[i - 1])
                after = i < n and _is_word(s[i])
                ok = (before != after) if kind == "b" else (before == after)
            return k(i) if ok else None
        raise TypeError(f"unknown node {node!r}")

    def repeat(self, node: Repeat, count: int, i: int, last: int, k):
        """sre's MAX_UNTIL / MIN_UNTIL: `last` is where the previous iteration started.

        Below the minimum, the body must match again. Above it, another iteration is only
        tried if the previous one consumed input (i != last), which stops empty loops.
        """
        def again(j):
            return self.repeat(node, count + 1, j, i, k)

        if count < node.min:
            return self.m(node.body, i, again)
        can_iterate = (count < node.max or node.max == MAXREPEAT) and i != last
        if node.greedy:
            if can_iterate:
                r = self.m(node.body, i, again)
                if r is not None:
                    return r
            return k(i)
        r = k(i)
        if r is None and can_iterate:
            r = self.m(node.body, i, again)
        return r


def compile(pattern: str) -> Pattern:  # noqa: A001 - mirrors re.compile
    return Pattern(pattern)
