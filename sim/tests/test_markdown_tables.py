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
HTML_COMMENT = re.compile(r"^ {0,3}<!--")
ROW_ANCHOR = re.compile(r"^ {0,3}[^\s]")
BLOCK_START = re.compile(r"^ {0,3}(?:#{1,6}\s|>|[-*+]\s|\d{1,9}[.)]\s|<(?:/?[A-Za-z]|!|\?))")
BLOCK_QUOTE = re.compile(r"^ {0,3}> ?")
THEMATIC_BREAK = re.compile(r"^ {0,3}(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})$")
HEADING_OR_HTML = re.compile(r"^ {0,3}(?:#{1,6}\s|<(?:/?[A-Za-z]|!|\?))")
LIST_MARKER = re.compile(r"^ {0,3}([-*+]|\d{1,9}[.)])(?:[ \t]+|$)")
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

    A block quote's paragraph takes the following lines lazily until a blank line or a
    new block starts, so none of them can head or hold a table. A line indented less
    than the open list item's content column while that item's paragraph is open is a
    lazy continuation as well: it never starts a table, heads one only at column 0, and
    still counts as a body row. Measured against GitHub's ``/markdown`` renderer.
    """
    findings = []
    lines = text.replace("\r\n", "\n").split("\n")
    fence = None
    in_comment = False
    quote = False
    item = 0
    para = False
    header = None
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if fence is not None:
            if fence.match(line):
                fence = None
        elif in_comment:
            in_comment = "-->" not in line
        elif FENCE.match(line):
            fence = closing_fence(FENCE.match(line).group(1) or FENCE.match(line).group(2))
            quote = False
            para = False
        elif HTML_COMMENT.match(line):
            in_comment = "-->" not in line
            quote = False
            para = False
        elif not line.strip():
            quote = False
            para = False
        else:
            indent = len(line) - len(line.lstrip())
            quote_line = BLOCK_QUOTE.match(line)
            thematic = bool(THEMATIC_BREAK.match(line))
            block_start = thematic or bool(BLOCK_START.match(line))
            if quote_line:
                content = line[quote_line.end() :]
                quote = bool(content.strip()) and not (
                    HEADING_OR_HTML.match(content) or FENCE.match(content) or THEMATIC_BREAK.match(content)
                )
                para = False
            elif quote and not block_start:
                header = None
                continue
            else:
                if block_start:
                    quote = False
                marker = None if thematic else LIST_MARKER.match(line)
                if marker:
                    rest = line[marker.end(1) :]
                    spaces = len(rest) - len(rest.lstrip())
                    item = marker.end(1) + (spaces if rest.strip() and spaces <= 4 else 1)
                    para = bool(rest.strip()) and spaces <= 4
                else:
                    lazy = False
                    if item and indent < item:
                        if para and not block_start:
                            lazy = True
                        else:
                            item = 0
                    para = not block_start
                    if lazy or not is_delimiter(line) or header is None:
                        header = line if is_row(line) and not (lazy and indent) else None
                        continue
                    expected = len(split_cells(line))
                    found = len(split_cells(header))
                    if found != expected:
                        findings.append((i - 1, found, expected))
                    para = False
                    while i < len(lines) and is_row(lines[i]):
                        found = len(split_cells(lines[i]))
                        if found != expected:
                            findings.append((i + 1, found, expected))
                        i += 1
        header = None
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

    def test_block_quote_paragraph_takes_flush_table_lines_lazily(self):
        text = "> q\n| a | b |\n| --- | --- |\n| c | d | e |\n"
        self.assertEqual(scan(text), [])

    def test_block_quote_paragraph_takes_indented_table_lines_lazily(self):
        text = "> q\n  | a | b |\n  | --- | --- |\n  | c | d | e |\n"
        self.assertEqual(scan(text), [])

    def test_quote_content_that_is_a_list_keeps_the_paragraph_open(self):
        for text in (
            "> q\n> r\n| a | b |\n| --- | --- |\n| c | d | e |\n",
            "> - q\n| a | b |\n| --- | --- |\n| c | d | e |\n",
            "- item\n  > q\n  | a | b |\n  | --- | --- |\n  | c | d | e |\n",
        ):
            self.assertEqual(scan(text), [], text)

    def test_block_quote_ends_at_a_blank_line_and_the_table_is_checked(self):
        for text in (
            "> q\n\n| a | b |\n| --- | --- |\n| c | d | e |\n",
            "> q\n\n  | a | b |\n  | --- | --- |\n  | c | d | e |\n",
            "> q\n>\n| a | b |\n| --- | --- |\n| c | d | e |\n",
        ):
            self.assertEqual(scan(text), [(5, 3, 2)], text)

    def test_block_quote_ends_at_a_new_block_and_the_table_is_checked(self):
        for prefix, line in (
            ("> q\n# h\n", 5),
            ("> q\n- - -\n", 5),
            ("> # h\n", 4),
            ("> ---\n", 4),
            ("> <!-- c -->\n", 4),
        ):
            text = prefix + "| a | b |\n| --- | --- |\n| c | d | e |\n"
            self.assertEqual(scan(text), [(line, 3, 2)], prefix)

    def test_quote_fence_content_leaves_no_paragraph_and_the_table_is_checked(self):
        text = "> ```\n| a | b |\n| --- | --- |\n| c | d | e |\n```\n"
        self.assertEqual(scan(text), [(4, 3, 2)])

    def test_list_item_takes_an_indented_header_lazily(self):
        text = "- item\n | a | b |\n  | --- | --- |\n  | c | d | e |\n"
        self.assertEqual(scan(text), [])

    def test_list_item_takes_an_indented_header_lazily_in_other_items(self):
        for text in (
            "* item\n | a | b |\n  | --- | --- |\n  | c | d | e |\n",
            "1. item\n | a | b |\n   | --- | --- |\n   | c | d | e |\n",
            "- item\n  continued\n | a | b |\n  | --- | --- |\n  | c | d | e |\n",
            "- outer\n  - inner\n | a | b |\n   | --- | --- |\n   | c | d | e |\n",
            "- item\n   | a | b |\n | --- | --- |\n  | c | d | e |\n",
        ):
            self.assertEqual(scan(text), [], text)

    def test_lazy_header_at_column_zero_still_heads_a_table(self):
        for text, line in (
            ("- item\n| a | b |\n  | --- | --- |\n  | c | d | e |\n", 4),
            ("- item\n  continued\n| a | b |\n  | --- | --- |\n  | c | d | e |\n", 5),
            ("- item\n\n  para\n| a | b |\n  | --- | --- |\n  | c | d | e |\n", 6),
            ("- item\n| a | b |\n  | --- | --- |\n | c | d | e |\n", 4),
        ):
            self.assertEqual(scan(text), [(line, 3, 2)], text)

    def test_lazy_delimiter_row_never_opens_a_table(self):
        for text in (
            "- item\n| a | b |\n| --- | --- |\n| c | d | e |\n",
            "- item\n | a | b |\n| --- | --- |\n| c | d | e |\n",
            "- item\n  | a | b |\n| --- | --- |\n| c | d | e |\n",
            "> q\n- item\n| a | b |\n| --- | --- |\n| c | d | e |\n",
        ):
            self.assertEqual(scan(text), [], text)

    def test_lazy_body_rows_are_still_checked(self):
        for text in (
            "- item\n  | a | b |\n  | --- | --- |\n | c | d | e |\n",
            "- item\n  | a | b |\n  | --- | --- |\n| c | d | e |\n",
        ):
            self.assertEqual(scan(text), [(4, 3, 2)], text)

    def test_under_indented_line_after_the_item_paragraph_closes_closes_the_item(self):
        for text in (
            "- item\n\n | a | b |\n | --- | --- |\n | c | d | e |\n",
            "- item\n  # h\n | a | b |\n  | --- | --- |\n  | c | d | e |\n",
        ):
            self.assertEqual(scan(text), [(5, 3, 2)], text)

    def test_thematic_break_closes_the_list_item(self):
        for text in (
            "- item\n---\n| a | b |\n| --- | --- |\n| c | d | e |\n",
            "- item\n- - -\n| a | b |\n| --- | --- |\n| c | d | e |\n",
            "- item\n* * *\n| a | b |\n| --- | --- |\n| c | d | e |\n",
        ):
            self.assertEqual(scan(text), [(5, 3, 2)], text)

    def test_setext_underline_is_a_lazy_line_too(self):
        for text in (
            "- item\n===\n| a | b |\n| --- | --- |\n| c | d | e |\n",
            "> q\n===\n| a | b |\n| --- | --- |\n| c | d | e |\n",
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
