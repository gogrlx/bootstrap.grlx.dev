"""Exercise unattended sprout configuration without touching the host."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SproutConfigTests(unittest.TestCase):
    def run_installer(self, version, variables, existing=None):
        with tempfile.TemporaryDirectory() as directory:
            sandbox = Path(directory)
            binary_dir = sandbox / "usr/local/bin"
            binary_dir.mkdir(parents=True)
            config = sandbox / "etc/grlx/sprout"
            if existing is not None:
                config.parent.mkdir(parents=True)
                config.write_text(existing)
                config.chmod(0o644)
            mocks = sandbox / "mocks"
            mocks.mkdir()
            for name, body in {
                "uname": "echo x86_64",
                "curl": 'echo download >> "$CALL_LOG"\nexit 22',
                "systemctl": 'echo service >> "$CALL_LOG"\nexit 1',
            }.items():
                executable = mocks / name
                executable.write_text(f"#!/bin/bash\n{body}\n")
                executable.chmod(0o755)
            script = (ROOT / version / "sprout").read_text()
            for prefix in ("/usr/local/bin", "/etc/grlx"):
                script = script.replace(prefix, str(sandbox) + prefix)
            call_log = sandbox / "calls"
            result = subprocess.run(
                ["bash"],
                input=script,
                text=True,
                capture_output=True,
                check=False,
                timeout=10,
                env={
                    **os.environ,
                    "PATH": f"{mocks}:{os.environ['PATH']}",
                    "UNINSTALL": "",
                    "FARMERINTERFACE": "",
                    "FARMERAPIPORT": "",
                    "FARMERBUSPORT": "",
                    "CALL_LOG": str(call_log),
                    **variables,
                },
            )
            self.assertEqual(list(binary_dir.iterdir()), [])
            return (
                result,
                config.read_text() if config.exists() else None,
                config.stat().st_mode & 0o777 if config.exists() else None,
                call_log.read_text() if call_log.exists() else "",
            )

    def test_missing_interface_fails_before_download_or_config(self):
        for version in ("latest", "v1.0.5"):
            with self.subTest(version=version):
                result, config, mode, calls = self.run_installer(version, {})
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("FARMERINTERFACE is not set", result.stdout)
                self.assertIsNone(config)
                self.assertIsNone(mode)
                self.assertEqual(calls, "")

    def test_unattended_configuration(self):
        cases = (
            ({}, "5405", "5406"),
            ({"FARMERAPIPORT": "15405"}, "15405", "5406"),
            ({"FARMERBUSPORT": "15406"}, "5405", "15406"),
            (
                {"FARMERAPIPORT": "15405", "FARMERBUSPORT": "15406"},
                "15405",
                "15406",
            ),
        )
        for version in ("latest", "v1.0.5"):
            for interface in ("farmer.example.com", "192.0.2.10", "2001:db8::10"):
                for variables, api_port, bus_port in cases:
                    with self.subTest(
                        version=version, interface=interface, variables=variables
                    ):
                        result, config, mode, calls = self.run_installer(
                            version, {"FARMERINTERFACE": interface, **variables}
                        )
                        self.assertEqual(result.returncode, 22, result.stderr)
                        self.assertEqual(
                            config,
                            f"farmerinterface: {interface}\n"
                            f"farmerbusport: {bus_port}\n"
                            f"farmerapiport: {api_port}\n",
                        )
                        self.assertEqual(mode, 0o600)
                        self.assertEqual(calls, "download\n")

    def test_existing_config_is_preserved_and_permissions_restricted(self):
        existing = "# customized\nfarmerinterface: original.example.com\n"
        for version in ("latest", "v1.0.5"):
            for variables in (
                {},
                {
                    "FARMERINTERFACE": "replacement.example.com",
                    "FARMERAPIPORT": "15405",
                    "FARMERBUSPORT": "15406",
                },
            ):
                with self.subTest(version=version, variables=variables):
                    result, config, mode, calls = self.run_installer(
                        version, variables, existing
                    )
                    self.assertEqual(result.returncode, 22, result.stderr)
                    self.assertEqual(config, existing)
                    self.assertEqual(mode, 0o600)
                    self.assertEqual(calls, "download\n")


if __name__ == "__main__":
    unittest.main()
