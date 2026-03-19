from __future__ import annotations

import shutil
import unittest
from pathlib import Path
from uuid import uuid4

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fpga_mcp.session.bootstrap import write_bootstrap_script


class VivadoBootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).resolve().parents[1] / ".tmp_tests" / f"bootstrap_{uuid4().hex[:8]}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.script_path = self.root / "bootstrap_session.tcl"

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def test_bootstrap_does_not_open_project_implicitly(self) -> None:
        write_bootstrap_script(self.script_path, self.root, "D:/repo/demo/top.xpr")
        script = self.script_path.read_text(encoding="utf-8")

        self.assertIn('puts $fpga_mcp_meta "project=$fpga_mcp_initial_project"', script)
        self.assertNotIn("catch {open_project $fpga_mcp_initial_project}", script)


if __name__ == "__main__":
    unittest.main()
