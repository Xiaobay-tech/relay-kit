"""Offline build identification cases. Never inspect a real service or binary."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def module(filename):
    spec = importlib.util.spec_from_file_location(filename.stem, filename)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


build = module(ROOT / "bin/xray_build.py")
plan = module(ROOT / "plan.py")


class BuildTest(unittest.TestCase):
    def test_same_version_different_commits(self):
        for revision, variant in [(build.DISCONNECT, "disconnect"), ("676eaf6", "stable"),
                                  (build.DISCONNECT[:7], None), ("676eaf6-dirty", None),
                                  ("Custom", None)]:
            line = f"Xray 26.11.9 (Xray, Penetrates Everything.) {revision} (go1.27 linux/amd64)"
            self.assertEqual(build.parse_version(line)[2], variant)
            self.assertIsNone(build.parse_version(line.replace("26.11.9", "26.11.8"))[2])
        with self.assertRaises(ValueError):
            build.parse_version("")

    def test_runtime_mismatch_fails_closed(self):
        with patch.object(build, "main_pid", return_value=42), \
                patch.object(Path, "stat"), patch.object(Path, "lstat"), \
                patch.object(build.os.path, "samestat", return_value=False), \
                patch.object(build, "installed") as installed:
            self.assertIsNone(build.describe())
            installed.assert_not_called()

    def test_runtime_splice_and_restart(self):
        with patch.object(build, "main_pid", return_value=42) as pid, \
                patch.object(Path, "stat"), patch.object(Path, "lstat"), \
                patch.object(build.os.path, "samestat", return_value=True), \
                patch.object(build, "installed", return_value=(build.VERSION, build.DISCONNECT, "disconnect")), \
                patch.object(Path, "read_bytes", return_value=b"XRAY_BUF_SPLICE=disable\0") as env:
            self.assertEqual(build.describe(), ("disconnect", True))
            env.return_value = b"XRAY_BUF_SPLICE=disable\0xray.buf.splice=enable\0"
            self.assertEqual(build.describe(), ("disconnect", False))
            pid.side_effect = [42, 43]
            self.assertIsNone(build.describe())

    def test_legacy_and_explicit_plan(self):
        data = json.loads((ROOT / "plan.example.json").read_text(encoding="utf8"))
        data.update(domain="example.test", sub_host="sub.example.test", vps_ip="1.1.1.1")
        self.assertEqual(data.pop("xray_variant"), "disconnect")
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "plan.json"
            file.write_text(json.dumps(data))
            self.assertEqual(plan.load(file)["xray_variant"], "disconnect")
            file.write_text(json.dumps(dict(data, xray_variant="stable")))
            self.assertEqual(plan.load(file)["xray_variant"], "stable")
            file.write_text(json.dumps(dict(data, xray_variant="other")))
            with self.assertRaises(SystemExit):
                plan.load(file)


if __name__ == "__main__":
    unittest.main()
