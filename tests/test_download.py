"""Run installers against fake host paths; never modify host services or files."""

import itertools
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DownloadTests(unittest.TestCase):
    def test_failed_download_preserves_installation(self):
        scenarios = itertools.product(
            ("latest", "v1.0.5"),
            ("farmer", "sprout"),
            (6, 22, 28, 56),  # DNS, HTTP, timeout, interrupted transfer
            (False, True),
        )
        for version, component, exit_code, installed in scenarios:
            with self.subTest(
                version=version,
                component=component,
                exit_code=exit_code,
                installed=installed,
            ), tempfile.TemporaryDirectory() as directory:
                sandbox = Path(directory)
                binary_dir = sandbox / "usr/local/bin"
                binary_dir.mkdir(parents=True)
                config = sandbox / "etc/grlx"
                config.mkdir(parents=True)
                (config / component).write_text("existing config\n")
                binary = binary_dir / f"grlx-{component}"
                if installed:
                    binary.write_text("existing executable\n")
                    binary.chmod(0o755)
                mocks = sandbox / "mocks"
                mocks.mkdir()
                # Simulate a server that fails after sending a partial body.
                curl = mocks / "curl"
                curl.write_text(f"#!/bin/bash\nprintf partial\nexit {exit_code}\n")
                curl.chmod(0o755)
                systemctl = mocks / "systemctl"
                systemctl.write_text(
                    '#!/bin/bash\nprintf "%s\\n" "$*" >> "$SERVICE_LOG"\n'
                )
                systemctl.chmod(0o755)
                script = (ROOT / version / component).read_text()
                for prefix in ("/usr/local/bin", "/etc/grlx"):
                    script = script.replace(prefix, str(sandbox) + prefix)
                result = subprocess.run(
                    ["bash"],
                    check=False,
                    input=script,
                    text=True,
                    capture_output=True,
                    timeout=10,
                    env={
                        **os.environ,
                        "PATH": f"{mocks}:{os.environ['PATH']}",
                        "UNINSTALL": "",
                        "SERVICE_LOG": str(sandbox / "services"),
                    },
                )
                self.assertEqual(result.returncode, exit_code, result.stderr)
                if installed:
                    self.assertEqual(binary.read_text(), "existing executable\n")
                    self.assertEqual(binary.stat().st_mode & 0o777, 0o755)
                else:
                    self.assertFalse(binary.exists())
                self.assertEqual((config / component).read_text(), "existing config\n")
                self.assertFalse((sandbox / "services").exists())
                self.assertEqual(
                    list(binary_dir.iterdir()), [binary] if installed else []
                )


if __name__ == "__main__":
    unittest.main()
