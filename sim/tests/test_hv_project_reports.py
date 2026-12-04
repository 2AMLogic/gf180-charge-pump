"""A retained HV verification directory must never supply a previous verdict."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from layout.hv import verify


class ProjectReports(unittest.TestCase):
    def test_reused_directory_requires_a_new_report_from_each_check(self):
        def run_tool(args, **kwargs):
            output = Path(args[-1])
            if current is not None:
                output.write_text(json.dumps(current))
            return subprocess.CompletedProcess(args, exit_code)

        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            for command, name, first, first_exit in (
                ("drc", "drc", {"violation_count": 0}, 0),
                ("lvs", "lvs", {"status": "match"}, 0),
                ("lvs", "vout-open", {"status": "mismatch"}, 1),
            ):
                with self.subTest(name=name), patch.object(verify.subprocess, "run", run_tool):
                    current, exit_code = first, first_exit
                    self.assertEqual(verify.klt(work, command, [], name=name), first)
                    saved = work / f"klt-{name}.json"
                    self.assertEqual(json.loads(saved.read_text()), first)
                    current, exit_code = None, 1
                    with self.assertRaises(subprocess.CalledProcessError):
                        verify.klt(work, command, [], name=name)
                    exit_code = 0
                    with self.assertRaisesRegex(RuntimeError, "produced no report"):
                        verify.klt(work, command, [], name=name)
