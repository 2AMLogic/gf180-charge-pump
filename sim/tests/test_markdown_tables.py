"""Lint markdown tables for rows GitHub renders with cells dropped or padded (issue #146).

GFM splits a table row on every unescaped ``|`` before inline parsing, so a pipe
inside a code span (`` `|Vds|` ``) still ends the cell and the surplus cells are
silently dropped. Every row of a table must therefore have the delimiter row's
cell count. Pure Python: no simulator or PDK install is needed, so nothing here
skips.
"""

from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Tracked copies of tool-managed docs; linted upstream, not here.
MANAGED = (".agents/", ".claude/", ".loom/", ".codex/")

UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")
FENCE = re.compile(r"^ {0,3}(?:(`{3,})[^`]*$|(~{3,}).*$)")
#: A fence opened on a list-item line (``- ```text``): its indented closing fence
#: must not be mistaken for a top-level opener.
LIST_FENCE = re.compile(r"^( {0,3}(?:[-*+]|\d{1,9}[.)]) {1,4})(?:(`{3,})[^`]*$|(~{3,}).*$)")
HTML_COMMENT = re.compile(r"^ {0,3}<!--")
ROW_ANCHOR = re.compile(r"^ {0,3}[^\s]")
BLOCK_START = re.compile(r"^ {0,3}(?:#{1,6}\s|>|[-*+]\s|\d{1,9}[.)]\s|<(?:/?[A-Za-z]|!|\?))")
DELIMITER_CELL = re.compile(r":?-+:?")


def split_cells(line):
    """Split a GFM table row on unescaped pipes; a leading or trailing pipe is optional."""
    parts = UNESCAPED_PIPE.split(line.strip())
    if parts[:1] == [""]:
        parts = parts[1:]
    if parts[-1:] == [""]:
        parts = parts[:-1]
    return [part.strip() for part in parts]


def is_delimiter(line):
    """True for a GFM delimiter row: at least one pipe and only ``-``/``:`` cells."""
    cells = split_cells(line)
    return bool(UNESCAPED_PIPE.search(line)) and all(DELIMITER_CELL.fullmatch(cell) for cell in cells)


def is_row(line):
    """True for a line GFM could take as a table row rather than the start of another block."""
    return (
        bool(UNESCAPED_PIPE.search(line))
        and bool(ROW_ANCHOR.match(line))
        and not FENCE.match(line)
        and not HTML_COMMENT.match(line)
        and not BLOCK_START.match(line)
    )


def closing_fence(marker):
    return re.compile(rf"^ {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}\s*$")


def scan(text):
    """Yield (line, cells, expected) for each table row whose cell count differs from its delimiter row.

    Lines are 1-based. Fenced code and HTML comments are skipped, as GitHub does not
    render tables inside them. The line above a delimiter row is the header; a header
    that differs from the delimiter row means GitHub renders no table at all.

    Only top-level tables are in scope: header, delimiter and body rows all start within
    the first three columns. Nested tables are not modelled (#163). A line that begins
    with a list marker or ``>`` is never a table row, and a line indented four spaces or
    more is a code block, so a table whose rows all carry a list-item or quote prefix, or
    four or more leading spaces, is skipped. An unmarked continuation line indented one
    to three spaces is not distinguished from a top-level row and can still be linted,
    even when GitHub renders it inside a list item. A fence opened on a list-item line is
    skipped through its matching closing fence (or until a non-blank line dedents out of
    the list item), and a fence inside a block quote stays confined to its ``>`` lines,
    so neither hides later top-level tables.
    """
    findings = []
    lines = text.replace("\r\n", "\n").split("\n")
    fence = None
    fence_indent = 0
    in_comment = False
    header = None
    i = 0
    while i < len(lines):
        line = lines[i]
        if fence is not None:
            if fence_indent:
                expanded = line.expandtabs(4)
                if line.strip() and not expanded.startswith(" " * fence_indent):
                    fence = None
                    fence_indent = 0
                    header = None
                    continue
                candidate = expanded[fence_indent:]
            else:
                candidate = line
            if fence.match(candidate):
                fence = None
                fence_indent = 0
            header = None
        elif in_comment:
            in_comment = "-->" not in line
            header = None
        elif listed := LIST_FENCE.match(line):
            fence = closing_fence(listed.group(2) or listed.group(3))
            fence_indent = len(listed.group(1))
            header = None
        elif opened := FENCE.match(line):
            fence = closing_fence(opened.group(1) or opened.group(2))
            fence_indent = 0
            header = None
        elif HTML_COMMENT.match(line):
            in_comment = "-->" not in line
            header = None
        elif header is not None and is_row(line) and is_delimiter(line):
            expected = len(split_cells(line))
            found = len(split_cells(header))
            if found != expected:
                findings.append((i, found, expected))
            j = i + 1
            while j < len(lines) and is_row(lines[j]):
                found = len(split_cells(lines[j]))
                if found != expected:
                    findings.append((j + 1, found, expected))
                j += 1
            i = j
            header = None
            continue
        else:
            header = line if is_row(line) else None
        i += 1
    return findings


def tracked_markdown_paths():
    """Tracked ``.md`` paths outside the tool-managed copies, relative to the repo root."""
    listing = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.md"], cwd=REPO_ROOT, check=True, capture_output=True, text=True
    ).stdout
    return [path for path in listing.split("\0") if path and not path.startswith(MANAGED)]


def lint(paths, root=REPO_ROOT):
    """Report ``path:line: cells=N expected=M`` for every table row that will not render whole."""
    return [
        f"{path}:{line}: cells={found} expected={expected}"
        for path in paths
        for line, found, expected in scan((root / path).read_text(encoding="utf-8"))
    ]


class Scan(unittest.TestCase):
    def test_row_with_a_pipe_inside_a_code_span_is_reported(self):
        text = "| Bound | Value | Stretch |\n| --- | --- | --- |\n| Stress | `|Vgs|` ≤ 3.63 V | — |\n"
        self.assertEqual(scan(text), [(3, 5, 3)])

    def test_row_missing_a_cell_is_reported(self):
        text = "| Bound | Value |\n| --- | --- |\n| Stress |\n"
        self.assertEqual(scan(text), [(3, 1, 2)])

    def test_escaped_pipe_is_not_a_cell_boundary(self):
        text = "| Bound | Value | Stretch |\n| --- | --- | --- |\n| Stress | `\\|Vgs\\|` ≤ 3.63 V | — |\n"
        self.assertEqual(scan(text), [])

    def test_leading_and_trailing_pipes_are_optional(self):
        text = "| Bound | Value |\n| --- | --- |\nStress | `\\|Vgs\\|` ≤ 3.63 V\n"
        self.assertEqual(scan(text), [])

    def test_every_body_row_is_checked(self):
        text = "| a | b |\n| --- | --- |\n| 1 | 2 |\n| 3 |\n| 5 | 6 |\n| 7 | 8 | 9 |\n"
        self.assertEqual(scan(text), [(4, 1, 2), (6, 3, 2)])

    def test_header_must_match_the_delimiter_row(self):
        text = "| a | b | c |\n| --- | --- |\n"
        self.assertEqual(scan(text), [(1, 3, 2)])

    def test_alignment_colons_in_the_delimiter_row(self):
        text = "| a | b |\n| :--- | ---: |\n| c | d |\n"
        self.assertEqual(scan(text), [])
        text = "| a | b |\n| :--- | ---: |\n| c | d | e |\n"
        self.assertEqual(scan(text), [(3, 3, 2)])

    def test_leading_spaces_up_to_three_keep_the_table(self):
        text = " | a | b |\n   | --- | --- |\n  | c |\n"
        self.assertEqual(scan(text), [(3, 1, 2)])

    def test_four_leading_spaces_are_a_code_block_not_a_table(self):
        text = "    | a | b |\n    | --- | --- |\n    | c |\n"
        self.assertEqual(scan(text), [])

    def test_table_at_end_of_file_without_a_newline(self):
        text = "| a | b |\n| --- | --- |\n| c | d | e |"
        self.assertEqual(scan(text), [(3, 3, 2)])

    def test_carriage_returns_do_not_hide_a_bad_row(self):
        text = "| a | b |\r\n| --- | --- |\r\n| c | d | e |\r\n"
        self.assertEqual(scan(text), [(3, 3, 2)])

    def test_fenced_code_block_is_ignored(self):
        for fence in ("```", "```md", "~~~", "~~~~~"):
            text = f"{fence}\n| a | b |\n| --- | --- |\n| `|x|` | y | z |\n{fence}\n"
            self.assertEqual(scan(text), [], fence)

    def test_only_a_matching_closing_fence_ends_the_block(self):
        text = (
            "````\n| a | b |\n| --- | --- |\n| c | d | e |\n```\n| f | g | h | i |\n"
            "````\n| j | k |\n| - | - |\n| l |\n"
        )
        self.assertEqual(scan(text), [(10, 1, 2)])

    def test_unterminated_fence_hides_the_rest_of_the_file(self):
        text = "```\n| a | b |\n| --- | --- |\n| c | d | e |\n"
        self.assertEqual(scan(text), [])

    def test_html_comment_is_ignored(self):
        text = "<!--\n| a | b |\n| --- | --- |\n| c |\n-->\n| d | e |\n| - | - |\n| f | g | h |\n"
        self.assertEqual(scan(text), [(8, 3, 2)])

    def test_single_line_html_comment_is_ignored(self):
        text = "<!-- | a | b | -->\n| d | e |\n| - | - |\n| f | g | h |\n"
        self.assertEqual(scan(text), [(4, 3, 2)])

    def test_another_block_structure_ends_the_table(self):
        for tail in (
            "## `x | y` z | w\n",
            "> `x | y` z | w\n",
            "- `x | y` z | w\n",
            "1. `x | y` z | w\n",
            "<div>`x | y` z | w\n",
        ):
            text = "| a | b |\n| --- | --- |\n" + tail
            self.assertEqual(scan(text), [], tail)

    def test_a_paragraph_line_without_pipes_ends_the_table(self):
        text = "| a | b |\n| --- | --- |\n| c | d |\nAcross the traces the device reaches 3.6 V.\n"
        self.assertEqual(scan(text), [])

    def test_a_paragraph_with_pipes_right_after_the_table_is_a_swallowed_row(self):
        text = "| a | b |\n| --- | --- |\n| c | d |\nAcross the traces |GD| reaches 3.6 V.\n"
        self.assertEqual(scan(text), [(4, 3, 2)])

    def test_pipes_in_prose_are_not_a_table(self):
        text = "Across these traces thin-device |GD| reaches 3.61669 V.\n\nUse `a | b` or `c`.\n"
        self.assertEqual(scan(text), [])

    def test_consecutive_tables_without_a_blank_line_are_one_table(self):
        text = "| a | b |\n| - | - |\n| c | d | e |\n| - | - | - |\n| f | g |\n"
        self.assertEqual(scan(text), [(3, 3, 2), (4, 3, 2)])

    def test_tables_nested_in_lists_or_quotes_are_out_of_scope(self):
        for text in (
            "- | a | b |\n  | --- | --- |\n  | `|x|` | y | z |\n",
            "1. | a | b |\n   | --- | --- |\n   | `|x|` | y | z |\n",
            "> | a | b |\n> | --- | --- |\n> | `|x|` | y | z |\n",
            "- item\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n",
            "    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n",
        ):
            self.assertEqual(scan(text), [], text)

    def test_a_fence_opened_in_a_list_item_does_not_hide_later_top_level_tables(self):
        for opener, body, closer in (
            ("- ```text", "  sample", "  ```"),
            ("1. ~~~", "   sample", "   ~~~"),
            ("> ```", "> sample", "> ```"),
        ):
            text = f"{opener}\n{body}\n{closer}\n\n| a | b |\n|--|--|\n|x|\n"
            self.assertEqual(scan(text), [(7, 1, 2)], text)

    def test_an_unclosed_quoted_fence_ends_with_the_quote(self):
        text = "> ~~~text\n> sample\n\n| a | b |\n| --- | --- |\n| x |\n"
        self.assertEqual(scan(text), [(6, 1, 2)])
        for case, expected in (
            ("> ```md\n| a | b |\n| --- | --- |\n| x |\n", [(4, 1, 2)]),
            ("> - ```text\n>   sample\n>   ```\n\n| a | b |\n| --- | --- |\n| x |\n", [(7, 1, 2)]),
            ("- > ```text\n  > sample\n  > ```\n\n| a | b |\n| --- | --- |\n| x |\n", [(7, 1, 2)]),
            ("> ~~~text\n> sample\n~~~\n\n| a | b |\n| --- | --- |\n| x |\n", []),
        ):
            self.assertEqual(scan(case), expected, case)

    def test_literal_markers_inside_a_list_item_fence_do_not_close_it(self):
        text = "- ~~~md\n  > ~~~\n  ~~~\n\n| a | b |\n| --- | --- |\n| x |\n"
        self.assertEqual(scan(text), [(7, 1, 2)])
        for case in (
            "- ```md\n      ```\n  ```\n\n| a | b |\n| --- | --- |\n| x |\n",
            "- ```text\n\tsample\n  ```\n\n| a | b |\n| --- | --- |\n| x |\n",
        ):
            self.assertEqual(scan(case), [(7, 1, 2)], case)

    def test_an_unclosed_list_item_fence_ends_when_the_list_item_dedents(self):
        for case, expected in (
            ("- ~~~text\n  sample\n\n| a | b |\n| --- | --- |\n| x |\n", [(6, 1, 2)]),
            ("1. ```text\n   sample\n  | a | b |\n  | --- | --- |\n  | x |\n", [(5, 1, 2)]),
            ("- ~~~text\n  sample\n~~~\n\n| a | b |\n| --- | --- |\n| x |\n", []),
        ):
            self.assertEqual(scan(case), expected, case)

    def test_a_table_inside_a_list_item_fence_is_ignored(self):
        text = "- ```md\n  | a | b |\n  | - | - |\n  | c |\n  ```\n"
        self.assertEqual(scan(text), [])

    def test_an_unmarked_indented_continuation_table_is_still_linted(self):
        text = "- item\n\n  | a | b |\n  | - | - |\n  | c |\n"
        self.assertEqual(scan(text), [(5, 1, 2)])

    def test_a_line_inside_a_fence_or_comment_is_never_a_header(self):
        for text in (
            "```\n| a | b |\n```\n| --- | --- |\n| c | d | e |\n",
            "<!--\n| a | b |\n-->\n| --- | --- |\n| c | d | e |\n",
            "<!--\n| a | b | -->\n| --- | --- |\n| c |\n",
        ):
            self.assertEqual(scan(text), [], text)


class TrackedMarkdown(unittest.TestCase):
    def test_only_unmanaged_paths_are_linted(self):
        listing = (
            ".loom/x.md\0.claude/commands/y.md\0.agents/skills/z.md\0.codex/w.md\0"
            "README.md\0spec/0001-target-spec.md\0"
        )
        with mock.patch.object(subprocess, "run", return_value=mock.Mock(stdout=listing)) as run:
            self.assertEqual(tracked_markdown_paths(), ["README.md", "spec/0001-target-spec.md"])
        run.assert_called_once_with(
            ["git", "ls-files", "-z", "--", "*.md"], cwd=REPO_ROOT, check=True, capture_output=True, text=True
        )

    def test_report_names_the_path_line_and_counts(self):
        text = "| a | b |\n| --- | --- |\n| `|c|` | d | e |\n"
        with mock.patch.object(Path, "read_text", return_value=text):
            self.assertEqual(
                lint([Path("README.md"), Path("spec/x.md")]),
                ["README.md:3: cells=5 expected=2", "spec/x.md:3: cells=5 expected=2"],
            )

    def test_every_tracked_table_row_renders_whole(self):
        paths = tracked_markdown_paths()
        self.assertIn("README.md", paths)
        self.assertEqual(lint(paths), [])


if __name__ == "__main__":
    unittest.main()
