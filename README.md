# rexen

A regular expression engine in pure Python with two matchers behind one API: a backtracking
engine that follows Python's `re` exactly, and a linear-time engine (Thompson NFA plus a lazy
DFA) that is picked automatically when a pattern allows it, so patterns like `(a*)*b` can no
longer hang a program.

## Status

Early scaffold. Done so far:

- A parser for `re` syntax: literals and escapes, `.`, character classes, `\d \w \s` and
  negations, anchors `^ $ \A \Z \b \B`, capturing, non-capturing and named groups,
  backreferences, alternation, and greedy and lazy quantifiers including `{m,n}` forms.
  Errors match `re`'s (nothing to repeat, bad escapes, bad ranges); features not supported
  yet raise instead of being read differently.
- The backtracking matcher with sre's exact rules for empty loop iterations and for captures
  in repeated groups, plus a `re`-like `Match` API and `findall`.
- Differential tests: fixed cases and random patterns are run through both rexen and `re`,
  and spans and groups must be identical.

## Planned milestones

1. Compile the AST to a bytecode program; the backtracker runs it with an explicit stack
   (no recursion limit, no Python stack overflow on long inputs).
2. The Pike VM: linear-time matching with submatch extraction and leftmost-first priority,
   so it returns the same groups as the backtracker.
3. A lazy DFA with a state cache for the "does it match, and where" fast path, and a
   literal prefilter (memchr-style) for patterns that start with a fixed string.
4. Flags (`IGNORECASE` with Unicode case folding, `MULTILINE`, `DOTALL`, `VERBOSE`),
   lookahead/lookbehind, possessive quantifiers and atomic groups (backtracker only).
5. A localhost page that shows a pattern's AST, NFA and DFA states, and steps through a match.

## Success bar

On 1,000,000 random pattern/input pairs, rexen returns the same spans and groups as `re`;
the linear engine matches `(a*)*b` against 100,000 `a`s in under a second, where `re`
never finishes (its time doubles with every extra `a`); and the DFA path scans a 10 MB log file for common patterns in under 5 seconds.

## Development

```bash
pip install -e .[dev]
pytest
```
