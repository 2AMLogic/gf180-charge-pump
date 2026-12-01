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


def leading_whitespace(line, column=0):
    """Column and index just past the leading spaces and tabs; a tab stops at the next multiple of four."""
    index = 0
    while index < len(line) and line[index] in " \t":
        column = column + 1 if line[index] == " " else (column // 4 + 1) * 4
        index += 1
    return column, index


def expand_leading_tabs(line):
    """Replace the leading whitespace with spaces so indents compare as plain counts."""
    column, index = leading_whitespace(line)
    return " " * column + line[index:]


def scan(text):
    """Yield (line, cells, expected) for each table row whose cell count differs from its delimiter row.

    Lines are 1-based. Fenced code and HTML comments are skipped, as GitHub does not
    render tables inside them. The line above a delimiter row is the header; a header
    that differs from the delimiter row means GitHub renders no table at all.

    Continuation lines of an open list item are dedented by the item's content column
    before those rules apply, so a table nested in a list item is linted like a
    top-level one. Header, delimiter and body rows must share one list nesting; a line
    indented less than the open item only continues its paragraph, so it may be a
    header but never a delimiter or body row.
    A block quote's paragraph takes the following lines lazily until a blank line or a
    new block starts, so none of them can head or hold a table. A lazy line indented
    under an open list item may not head a table either. Measured against GitHub's
    ``/markdown`` renderer.
    """
    findings = []
    lines = [expand_leading_tabs(line) for line in text.replace("\r\n", "\n").split("\n")]
    fence = None
    in_comment = False
    items = []
    ids = []
    next_id = 0
    empty_item = False
    paragraph = False
    quote = False

    def place(raw):
        """Advance the block context by one line; return (text, nesting, lazy, column), or None for a skipped line."""
        nonlocal fence, in_comment, empty_item, paragraph, next_id, quote

        def push(column):
            nonlocal next_id
            items.append(column)
            ids.append(next_id)
            next_id += 1

        def pop():
            items.pop()
            ids.pop()

        def nesting():
            return tuple(zip(items, ids))

        if fence is not None:
            quote = False
            if items and raw.strip() and len(raw) - len(raw.lstrip()) < items[-1]:
                fence = None
            else:
                if fence.match(raw[items[-1]:] if items else raw):
                    fence = None
                paragraph = False
                return None
        if in_comment:
            in_comment = "-->" not in raw
            paragraph = False
            quote = False
            return None
        if not raw.strip():
            paragraph = False
            quote = False
            if empty_item:
                pop()
                empty_item = False
            return None
        indent = len(raw) - len(raw.lstrip())
        parent = max((column for column in items if column <= indent), default=0)
        if quote:
            rel = raw[parent:]
            if not (FENCE.match(rel) or BLOCK_START.match(rel) or THEMATIC_BREAK.match(rel)):
                return None
        if items and indent < items[-1] and paragraph:
            rel = raw[parent:]
            if not (FENCE.match(rel) or BLOCK_START.match(rel) or THEMATIC_BREAK.match(rel)):
                return raw.lstrip(), nesting(), True, indent - parent
        while items and indent < items[-1]:
            pop()
        empty_item = False
        line = raw[items[-1]:] if items else raw
        if THEMATIC_BREAK.match(line):
            quote = False
            paragraph = False
            return None
        marker = LIST_MARKER.match(line)
        if marker:
            end = (items[-1] if items else 0) + marker.end(1)
            column, index = leading_whitespace(line[marker.end(1):], end)
            content = line[marker.end(1) + index:]
            if not content:
                push(end + 1)
                line = ""
            elif column - end > 4:
                push(end + 1)
                line = " " * (column - end - 1) + content
            else:
                push(column)
                line = content
            empty_item = not line
        if FENCE.match(line):
            fence = closing_fence(FENCE.match(line).group(1) or FENCE.match(line).group(2))
            quote = False
        elif HTML_COMMENT.match(line):
            in_comment = "-->" not in line
            quote = False
        elif BLOCK_QUOTE.match(line):
            content = line[BLOCK_QUOTE.match(line).end():]
            quote = bool(content.strip()) and not (
                HEADING_OR_HTML.match(content) or FENCE.match(content) or THEMATIC_BREAK.match(content)
            )
        else:
            quote = False
            paragraph = bool(ROW_ANCHOR.match(line)) and not BLOCK_START.match(line)
            return line, nesting(), False, 0
        paragraph = False
        return None

    header = None
    i = 0
    while i < len(lines):
        placed = place(lines[i])
        i += 1
        if placed is None:
            header = None
            continue
        line, nesting, lazy, column = placed
        if lazy or not is_delimiter(line) or header is None or header[1] != nesting:
            header = (line, nesting) if is_row(line) and not (lazy and column) else None
            continue
        table_nesting = nesting
        expected = len(split_cells(line))
        found = len(split_cells(header[0]))
        if found != expected:
            findings.append((i - 1, found, expected))
        paragraph = False
        header = None
        while i < len(lines):
            placed = place(lines[i])
            i += 1
            if placed is None:
                break
            line, nesting, lazy, column = placed
            if lazy or not is_row(line) or nesting != table_nesting:
                header = (line, nesting) if is_row(line) and not (lazy and column) else None
                break
            found = len(split_cells(line))
            if found != expected:
                findings.append((i, found, expected))
            paragraph = False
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
        ):
            self.assertEqual(scan(text), [(line, 3, 2)], text)

    def test_under_indented_body_row_is_a_paragraph_not_a_table_row(self):
        for text in (
            "- item\n| a | b |\n  | --- | --- |\n | c | d | e |\n",
            "- item\n  | a | b |\n  | --- | --- |\n | c | d | e |\n",
            "- item\n  | a | b |\n  | --- | --- |\n| c | d | e |\n",
        ):
            self.assertEqual(scan(text), [], text)

    def test_issue_158_table_rows_report_nothing(self):
        for text in (
            "> q\n| a | b |\n| --- | --- |\n| c | d | e |\n",
            "> q\n  | a | b |\n  | --- | --- |\n  | c | d | e |\n",
            "- item\n  > q\n    | a | b |\n    | --- | --- |\n    | c | d | e |\n",
            "- item\n    > q\n    | a | b |\n    | --- | --- |\n    | c | d | e |\n",
            "- item\n\n  > q\n    | a | b |\n    | --- | --- |\n    | c | d | e |\n",
            "- item\n | a | b |\n  | --- | --- |\n  | c | d | e |\n",
        ):
            self.assertEqual(scan(text), [], text)

    def test_lazy_delimiter_row_never_opens_a_table(self):
        for text in (
            "- item\n| a | b |\n| --- | --- |\n| c | d | e |\n",
            "- item\n | a | b |\n| --- | --- |\n| c | d | e |\n",
            "- item\n  | a | b |\n| --- | --- |\n| c | d | e |\n",
            "> q\n- item\n| a | b |\n| --- | --- |\n| c | d | e |\n",
        ):
            self.assertEqual(scan(text), [], text)

    def test_under_indented_line_after_the_item_paragraph_closes_the_item(self):
        for text in (
            "- item\n\n | a | b |\n | --- | --- |\n | c | d | e |\n",
            "- item\n  # h\n | a | b |\n  | --- | --- |\n  | c | d | e |\n",
        ):
            self.assertEqual(scan(text), [(5, 3, 2)], text)

    def test_lazy_header_flush_with_an_outer_item_content_column_heads_a_table(self):
        for text, line in (
            ("- outer\n  - inner\n  | a | b |\n    | --- | --- |\n    | c | d | e |\n", 5),
            ("- a\n  - b\n    - c\n  | a | b |\n      | --- | --- |\n      | c | d | e |\n", 6),
            ("- a\n  - b\n    - c\n    | a | b |\n      | --- | --- |\n      | c | d | e |\n", 6),
        ):
            self.assertEqual(scan(text), [(line, 3, 2)], text)

    def test_lazy_header_indented_past_the_outer_item_never_heads_a_table(self):
        for text in (
            "- outer\n  - inner\n   | a | b |\n    | --- | --- |\n    | c | d | e |\n",
            "  - item\n  | a | b |\n    | --- | --- |\n    | c | d | e |\n",
        ):
            self.assertEqual(scan(text), [], text)

    def test_deeply_indented_block_starts_do_not_close_a_block_quote(self):
        for line in ("    # not a heading", "    ---", "    ```", "    > r"):
            text = f"> q\n{line}\n| a | b |\n| --- | --- |\n| c | d | e |\n"
            self.assertEqual(scan(text), [], text)
        text = "1000. item\n      > q\n    # not heading\n| a | b |\n| --- | --- |\n| c | d | e |\n"
        self.assertEqual(scan(text), [], text)

    def test_thematic_break_is_neither_a_list_marker_nor_paragraph_text(self):
        for text in (
            "> q\n- - -\n    | a | b |\n    | --- | --- |\n    | c | d | e |\n",
            "- item\n- - -\n    | a | b |\n    | --- | --- |\n    | c | d | e |\n",
        ):
            self.assertEqual(scan(text), [], text)
        for text in (
            "- item\n  ---\n| a | b |\n| --- | --- |\n| c | d | e |\n",
            "- item\n  ---\n | a | b |\n | --- | --- |\n | c | d | e |\n",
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

    def test_table_indented_inside_a_list_item_is_linted(self):
        text = "- item\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [(5, 5, 2)])

    def test_list_marker_and_indent_variants_keep_the_item_open(self):
        for text in (
            "* item\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n",
            "+ item\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n",
            "1. item\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n",
            "1) item\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n",
            "10. item\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n",
            "- item\n\n  | a | b |\n  | --- | --- |\n  | `|x|` | y | z |\n",
            "- item\n\n\t| a | b |\n\t| --- | --- |\n\t| `|x|` | y | z |\n",
            "-\titem\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n",
            "  - item\n\n      | a | b |\n      | --- | --- |\n      | `|x|` | y | z |\n",
        ):
            self.assertEqual(scan(text), [(5, 5, 2)], text)
        text = "- item\n\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [(6, 5, 2)])

    def test_indent_below_the_content_column_ends_the_item_and_lints_at_top_level(self):
        text = "1. item\n\n  | a | b |\n  | --- | --- |\n  | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [(5, 5, 2)])

    def test_four_more_spaces_inside_a_list_item_are_still_a_code_block(self):
        for text in (
            "- item\n\n      | a | b |\n      | --- | --- |\n      | `|x|` | y | z |\n",
            "- item\n\n\t  | a | b |\n\t  | --- | --- |\n\t  | `|x|` | y | z |\n",
        ):
            self.assertEqual(scan(text), [], text)

    def test_indented_table_after_the_list_item_ended_is_a_code_block(self):
        text = "- item\n\nParagraph.\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [])
        text = "- item\n\nParagraph.\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [])

    def test_empty_list_item_ends_at_the_blank_line(self):
        text = "-\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [])
        text = "-\n  | a | b |\n  | --- | --- |\n  | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [(4, 5, 2)])

    def test_indented_code_after_the_marker_keeps_its_four_spaces(self):
        text = "-     | a | b |\n      | --- | --- |\n      | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [])
        text = "-    | a | b |\n      | --- | --- |\n      | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [(3, 5, 2)])

    def test_header_on_the_marker_line(self):
        text = "- | a | b |\n  | --- | --- |\n  | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [(3, 5, 2)])

    def test_table_right_after_the_item_text_is_linted(self):
        text = "- item\n  | a | b |\n  | --- | --- |\n  | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [(4, 5, 2)])

    def test_table_nested_in_a_nested_list_item(self):
        text = "- outer\n  - inner\n\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [(6, 5, 2)])
        text = "- outer\n    - inner\n\n  | a | b |\n  | --- | --- |\n  | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [(6, 5, 2)])

    def test_under_indented_line_continuing_a_paragraph_never_joins_the_table(self):
        for text in (
            "- item\n\n  | a | b |\n| --- | --- |\n| `|x|` | y | z |\n",
            "- | a | b |\n| --- | --- |\n| `|x|` | y | z |\n",
            "- item\n\n  | a | b |\n  | --- | --- |\n| `|x|` | y | z |\n",
            "- item\n\n  | a | b |\n  | --- | --- |\n | `|x|` | y | z |\n",
            "- outer\n    - inner\n    | a | b |\n    | --- | --- |\n    | `|x|` | y | z |\n",
        ):
            self.assertEqual(scan(text), [], text)

    def test_under_indented_header_above_a_delimiter_row_in_the_item_is_linted(self):
        text = "- item\n\n  para\n| a | b |\n  | --- | --- |\n  | `|x|` | y | z |\n"
        self.assertEqual(scan(text), [(6, 5, 2)])

    def test_top_level_table_after_a_table_inside_a_list_item(self):
        text = (
            "- item\n\n  | a | b |\n  | --- | --- |\n  | c | d |\n"
            "| e | f |\n| --- | --- |\n| `|g|` | h | i |\n"
        )
        self.assertEqual(scan(text), [(8, 5, 2)])

    def test_fences_and_comments_inside_a_list_item_are_skipped(self):
        for text in (
            "- item\n\n  ```\n  | a | b |\n  | - | - |\n  | c |\n  ```\n",
            "- item\n\n  <!--\n  | a | b |\n  | - | - |\n  | c |\n  -->\n",
        ):
            self.assertEqual(scan(text), [], text)

    def test_shallower_line_ends_a_fence_inside_a_list_item(self):
        text = "- item\n\n  ```\n| a | b |\n| --- | --- |\n| `|x|` | y | z |\n"
        self.assertEqual(scan(text), [(6, 5, 2)])

    def test_blocks_inside_the_item_end_the_table(self):
        for tail in (
            "  - | c | d | e |\n",
            "  > c | d | e |\n",
            "  # c | d | e |\n",
            "  <!-- c | d | e | -->\n",
        ):
            text = "- item\n\n  | a | b |\n  | --- | --- |\n" + tail
            self.assertEqual(scan(text), [], tail)


    def test_fence_after_a_list_item_opens_a_fence_not_a_lazy_line(self):
        table = "| a | b |\n| --- | --- |\n| `|x|` | y | z |\n"
        self.assertEqual(scan("- item\n```\n" + table + "```\n"), [])
        self.assertEqual(scan("- item\n```bash\necho hi\n\necho bye\n```\n\n" + table), [(10, 5, 2)])

    def test_thematic_break_after_a_list_item_leaves_the_item(self):
        self.assertEqual(scan("- item\n---\n    | a | b |\n    | --- | --- |\n    | c | d | e |\n"), [])

    def test_lazy_line_is_judged_against_the_surviving_container(self):
        text = "1000. item\n    # not a heading\n      | a | b |\n      | --- | --- |\n      | c | d | e |\n"
        self.assertEqual(scan(text), [(5, 3, 2)])

    def test_sibling_item_with_pipes_after_a_table_is_not_a_body_row(self):
        text = "- item 1\n\n  | a | b |\n  | --- | --- |\n  | c | d |\n- second item | with | pipes\n"
        self.assertEqual(scan(text), [])

    def test_sibling_items_do_not_pair_into_a_table(self):
        self.assertEqual(scan("- | a | b |\n- | --- | --- |\n- | `|x|` | y | z |\n"), [])
        self.assertEqual(scan("1. | a | b |\n2. | --- | --- |\n3. | `|x|` | y | z |\n"), [])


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
