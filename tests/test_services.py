"""Exercise successful upgrades in a sandbox without touching host services."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ServiceTests(unittest.TestCase):
    def test_upgrade_writes_unit_before_activation(self):
        for version in ("latest", "v1.0.5"):
            for component in ("farmer", "sprout"):
                for stop_status in (0, 5):
                    with self.subTest(
                        version=version, component=component, stop_status=stop_status
                    ), tempfile.TemporaryDirectory() as directory:
                        sandbox = Path(directory)
                        binary_dir = sandbox / "usr/local/bin"
                        binary_dir.mkdir(parents=True)
                        binary = binary_dir / f"grlx-{component}"
                        binary.write_text("old executable\n")
                        binary.chmod(0o755)
                        config = sandbox / "etc/grlx" / component
                        config.parent.mkdir(parents=True)
                        config.write_text("existing configuration\n")
                        units = sandbox / "etc/systemd/system"
                        units.mkdir(parents=True)
                        unit = units / f"grlx-{component}.service"
                        unit.write_text("old unit\n")
                        mocks = sandbox / "mocks"
                        mocks.mkdir()
                        for name, body in {
                            "uname": "printf 'x86_64\\n'",
                            "curl": "printf 'new executable\\n'",
                            "useradd": "exit 0",
                            "chown": "exit 0",
                            "systemctl": """set -e
trap 'touch "$VIOLATION"' ERR
printf '%s\\n' "$*" >> "$SERVICE_LOG"
case "$1" in
stop)
    test "$(cat "$BINARY")" = 'old executable'
    test "$(cat "$UNIT")" = 'old unit'
    exit "$STOP_STATUS"
    ;;
daemon-reload|enable)
    test "$(cat "$BINARY")" = 'new executable'
    test -x "$BINARY"
    test "$(cat "$UNIT")" != 'old unit'
    ;;
*) exit 99 ;;
esac""",
                        }.items():
                            executable = mocks / name
                            executable.write_text(f"#!/bin/bash\n{body}\n")
                            executable.chmod(0o755)
                        script = (ROOT / version / component).read_text()
                        for prefix in (
                            "/usr/local/bin",
                            "/etc/grlx",
                            "/etc/systemd/system",
                            "/var/cache/grlx",
                            "/srv/grlx",
                        ):
                            script = script.replace(prefix, str(sandbox) + prefix)
                        service_log = sandbox / "services"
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
                                "BINARY": str(binary),
                                "UNIT": str(unit),
                                "SERVICE_LOG": str(service_log),
                                "STOP_STATUS": str(stop_status),
                                "VIOLATION": str(sandbox / "violation"),
                            },
                        )
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertFalse((sandbox / "violation").exists())
                        self.assertEqual(
                            service_log.read_text().splitlines(),
                            [
                                f"stop grlx-{component}",
                                "daemon-reload",
                                f"enable --now grlx-{component}",
                            ],
                        )
                        user = "farmer" if component == "farmer" else "root"
                        self.assertEqual(
                            unit.read_text(),
                            f"""[Unit]
Description=grlx {component}
Documentation=https://docs.grlx.dev
After=network-online.target

[Service]
Type=simple
ExecStart={binary}
Restart=always
RestartSec=30
User={user}
Group={user}

[Install]
WantedBy=multi-user.target
""",
                        )
                        self.assertEqual(binary.read_text(), "new executable\n")
                        self.assertEqual(binary.stat().st_mode & 0o777, 0o755)
                        self.assertEqual(list(binary_dir.iterdir()), [binary])
                        self.assertEqual(config.read_text(), "existing configuration\n")


if __name__ == "__main__":
    unittest.main()
