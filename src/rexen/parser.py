"""Regex syntax -> AST, following Python's `re` syntax for the supported subset.

Supported: literals and escapes, `.`, classes `[...]` with ranges, negation and `\\d\\w\\s`
(and their negations), anchors `^ $ \\A \\Z \\b \\B`, groups `( )`, `(?: )`, `(?P<name> )`,
backreferences `\\1` and `(?P=name)`, alternation, and the quantifiers `* + ? {m} {m,}
{,n} {m,n}` with lazy `?` forms. Anything else raises RegexError rather than being read
differently from `re`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MAXREPEAT = 4294967295  # same "unbounded" marker value as sre


class RegexError(ValueError):
    def __init__(self, msg: str, pos: int):
        super().__init__(f"{msg} at position {pos}")
        self.pos = pos


# AST

@dataclass(frozen=True)
class Literal:
    ch: str


@dataclass(frozen=True)
class Any:  # "." (no newline, as without re.DOTALL)
    pass


@dataclass(frozen=True)
class CharClass:
    items: tuple  # each: ("char", c) | ("range", lo, hi) | ("cat", "d"/"w"/"s"/"D"/"W"/"S")
    negated: bool = False


@dataclass(frozen=True)
class Seq:
    parts: tuple


@dataclass(frozen=True)
class Alt:
    options: tuple


@dataclass(frozen=True)
class Repeat:
    body: object
    min: int
    max: int
    greedy: bool = True


@dataclass(frozen=True)
class Group:
    index: int
    body: object


@dataclass(frozen=True)
class Backref:
    index: int


@dataclass(frozen=True)
class Assert:
    kind: str  # "^", "$", "A", "Z", "b", "B"


@dataclass
class Parsed:
    ast: object
    groups: int
    names: dict[str, int] = field(default_factory=dict)


SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "f": "\f", "v": "\v", "a": "\a",
                  "0": "\0"}
CATEGORIES = set("dwsDWS")


class _Parser:
    def __init__(self, pattern: str):
        self.p = pattern
        self.i = 0
        self.groups = 0
        self.names: dict[str, int] = {}
        self.open_groups: set[int] = set()

    def peek(self, k: int = 0) -> str | None:
        j = self.i + k
        return self.p[j] if j < len(self.p) else None

    def eat(self, s: str) -> bool:
        if self.p.startswith(s, self.i):
            self.i += len(s)
            return True
        return False

    def parse(self) -> Parsed:
        ast = self.alternation()
        if self.i < len(self.p):
            raise RegexError("unbalanced parenthesis", self.i)
        return Parsed(ast, self.groups, self.names)

    def alternation(self):
        options = [self.sequence()]
        while self.eat("|"):
            options.append(self.sequence())
        return options[0] if len(options) == 1 else Alt(tuple(options))

    def sequence(self):
        parts = []
        while self.peek() is not None and self.peek() not in "|)":
            start = self.i
            from_group = self.peek() == "("
            atom = self.atom()
            parts.append(self.quantifiers(atom, start, from_group))
        return parts[0] if len(parts) == 1 else Seq(tuple(parts))

    def quantifiers(self, atom, start, from_group=False):
        q = self._quantifier()
        if q is None:
            return atom
        # A bare anchor cannot be repeated, but a group around one can: (?:^)* is valid.
        if isinstance(atom, Assert) and not from_group:
            raise RegexError("nothing to repeat", start)
        lo, hi = q
        greedy = not self.eat("?")
        if self.peek() == "+":
            raise RegexError("possessive quantifiers are not supported yet", self.i)
        if self.peek() is not None and self.peek() in "*+?" or self._looks_like_brace():
            raise RegexError("multiple repeat", self.i)
        return Repeat(atom, lo, hi, greedy)

    def _looks_like_brace(self) -> bool:
        save = self.i
        try:
            return self.peek() == "{" and self._brace() is not None
        finally:
            self.i = save

    def _quantifier(self):
        c = self.peek()
        if c == "*":
            self.i += 1
            return 0, MAXREPEAT
        if c == "+":
            self.i += 1
            return 1, MAXREPEAT
        if c == "?":
            self.i += 1
            return 0, 1
        if c == "{":
            save = self.i
            q = self._brace()
            if q is None:
                self.i = save  # not a valid repeat: "{" is a literal, like in re
            return q
        return None

    def _brace(self):
        start = self.i
        self.i += 1
        lo_s = self._digits()
        hi_s = lo_s
        if self.eat(","):
            hi_s = self._digits()
        if not self.eat("}"):
            return None
        if lo_s == "" and hi_s == lo_s and self.p[self.i - 2] == "{":
            return None  # "{}" is literal
        lo = int(lo_s) if lo_s else 0
        hi = int(hi_s) if hi_s else MAXREPEAT
        if hi < lo:
            raise RegexError("min repeat greater than max repeat", start + 1)
        return lo, hi

    def _digits(self) -> str:
        j = self.i
        while self.peek() is not None and self.peek().isdigit() and self.peek().isascii():
            self.i += 1
        return self.p[j:self.i]

    def atom(self):
        c = self.peek()
        start = self.i
        if c in "*+?" or (c == "{" and self._looks_like_brace()):
            raise RegexError("nothing to repeat", start)
        if c == "(":
            return self.group()
        if c == "[":
            return self.char_class()
        self.i += 1
        if c == ".":
            return Any()
        if c == "^":
            return Assert("^")
        if c == "$":
            return Assert("$")
        if c == "\\":
            return self.escape(in_class=False)
        return Literal(c)

    def group(self):
        start = self.i
        self.i += 1
        index = None
        if self.eat("?:"):
            pass
        elif self.eat("?P<"):
            end = self.p.find(">", self.i)
            name = self.p[self.i:end] if end >= 0 else ""
            if end < 0 or not name.isidentifier():
                raise RegexError(f"bad character in group name {name!r}", self.i)
            if name in self.names:
                raise RegexError(f"redefinition of group name {name!r}", self.i)
            self.i = end + 1
            self.groups += 1
            index = self.groups
            self.names[name] = index
        elif self.eat("?P="):
            end = self.p.find(")", self.i)
            name = self.p[self.i:end] if end >= 0 else ""
            if name not in self.names:
                raise RegexError(f"unknown group name {name!r}", self.i)
            if self.names[name] in self.open_groups:
                raise RegexError("cannot refer to an open group", start)
            self.i = end + 1
            return Backref(self.names[name])
        elif self.peek() == "?":
            raise RegexError("unsupported group extension", self.i)
        else:
            self.groups += 1
            index = self.groups
        if index is not None:
            self.open_groups.add(index)
        body = self.alternation()
        if not self.eat(")"):
            raise RegexError("missing ), unterminated subpattern", start)
        if index is None:
            return body if body is not None else Seq(())
        self.open_groups.discard(index)
        return Group(index, body if body is not None else Seq(()))

    def escape(self, in_class: bool):
        start = self.i - 1
        c = self.peek()
        if c is None:
            raise RegexError("bad escape (end of pattern)", start)
        self.i += 1
        if c in CATEGORIES:
            return ("cat", c) if in_class else CharClass((("cat", c),))
        if c in SIMPLE_ESCAPES:
            if c == "0":
                digits = "0"
                while len(digits) < 3 and self.peek() is not None and self.peek() in "01234567":
                    digits += self.p[self.i]
                    self.i += 1
                ch = chr(int(digits, 8))
            else:
                ch = SIMPLE_ESCAPES[c]
            return ("char", ch) if in_class else Literal(ch)
        if c == "x":
            hexd = self.p[self.i:self.i + 2]
            if len(hexd) < 2 or any(h not in "0123456789abcdefABCDEF" for h in hexd):
                raise RegexError(f"incomplete escape \\x{hexd}", start)
            self.i += 2
            ch = chr(int(hexd, 16))
            return ("char", ch) if in_class else Literal(ch)
        if c.isdigit():
            if in_class:
                raise RegexError(f"bad escape \\{c}", start)
            digits = c
            while len(digits) < 2 and self.peek() is not None and self.peek().isdigit():
                digits += self.p[self.i]
                self.i += 1
            n = int(digits)
            if n > self.groups:
                raise RegexError(f"invalid group reference {n}", start + 1)
            if n in self.open_groups:
                raise RegexError("cannot refer to an open group", start)
            return Backref(n)
        if not in_class and c in "AZbB":
            return Assert(c)
        if in_class and c == "b":
            return ("char", "\b")
        if c.isascii() and c.isalpha():
            raise RegexError(f"bad escape \\{c}", start)
        return ("char", c) if in_class else Literal(c)

    def char_class(self):
        start = self.i
        self.i += 1
        negated = self.eat("^")
        items = []
        first = True
        while True:
            c = self.peek()
            if c is None:
                raise RegexError("unterminated character set", start)
            if c == "]" and not first:
                self.i += 1
                break
            first = False
            item = self._class_atom()
            if self.peek() == "-" and self.peek(1) not in (None, "]"):
                self.i += 1
                hi = self._class_atom()
                if item[0] != "char" or hi[0] != "char":
                    raise RegexError("bad character range", start)
                if ord(hi[1]) < ord(item[1]):
                    raise RegexError(f"bad character range {item[1]}-{hi[1]}", start)
                items.append(("range", item[1], hi[1]))
            else:
                items.append(item)
        return CharClass(tuple(items), negated)

    def _class_atom(self):
        c = self.p[self.i]
        self.i += 1
        if c == "\\":
            return self.escape(in_class=True)
        return ("char", c)


def parse(pattern: str) -> Parsed:
    return _Parser(pattern).parse()
