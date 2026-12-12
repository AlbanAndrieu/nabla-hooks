"""Contract tests for the explicit TLS bypass gate."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "pre_commit_hooks/crypto_tls_verify.py"
_spec = importlib.util.spec_from_file_location("crypto_tls_verify", HOOK)
assert _spec is not None and _spec.loader is not None  # nosec B101
crypto_tls_verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(crypto_tls_verify)


class TestCryptoTLSVerify(unittest.TestCase):
    """Test rejection and acceptance with synthetic Python source."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cwd = Path.cwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.root)

    def test_bypass_and_safe(self):
        """Detect explicit bypass without echoing the affected statement."""
        source = self.root / "example.py"
        source.write_text(
            "requests.get(url, verify=False)\nctx.check_hostname = False\n",
            encoding="utf-8",
        )
        cmd = [sys.executable, str(HOOK), "example.py"]
        blocked = subprocess.run(
            cmd,
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(blocked.returncode, 1)
        self.assertEqual(blocked.stdout.count("TLS_VERIFICATION_BYPASS_REVIEW"), 2)
        self.assertNotIn("requests.get", blocked.stdout)
        source.write_text("requests.get(url, verify=True)\n", encoding="utf-8")
        accepted = subprocess.run(
            cmd,
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(accepted.returncode, 0)

    def test_main_in_process(self):
        """Same contract through main(), so coverage sees the hook."""
        (self.root / "bad.py").write_text("x(verify=False)\n", encoding="utf-8")
        (self.root / "host.py").write_text(
            "ctx.check_hostname = False\nctx.other = False\n",
            encoding="utf-8",
        )
        (self.root / "ok.py").write_text(
            "x(verify=True)\nctx.check_hostname = True\n",
            encoding="utf-8",
        )
        self.assertEqual(crypto_tls_verify.main(["bad.py"]), 1)
        self.assertEqual(crypto_tls_verify.main(["host.py"]), 1)
        self.assertEqual(crypto_tls_verify.main(["ok.py"]), 0)

    def test_oversized_source_requires_review(self):
        """A source over 2 MiB is not parsed."""
        (self.root / "big.py").write_bytes(b"#" * (2 * 1024 * 1024 + 1))
        self.assertEqual(crypto_tls_verify.main(["big.py"]), 1)

    def test_path_outside_repository_is_refused(self):
        """A ../ or absolute path outside the repository is never read."""
        with tempfile.TemporaryDirectory() as other:
            outside = Path(other) / "outside.py"
            outside.write_text("x(verify=True)\n", encoding="utf-8")
            self.assertEqual(crypto_tls_verify.main([str(outside)]), 1)

    def test_symlink_and_syntax_error_require_review(self):
        """Unparseable or linked sources fail closed."""
        (self.root / "broken.py").write_text("def (:\n", encoding="utf-8")
        (self.root / "ok.py").write_text("x = 1\n", encoding="utf-8")
        (self.root / "link.py").symlink_to(self.root / "ok.py")
        self.assertEqual(crypto_tls_verify.main(["broken.py"]), 1)
        self.assertEqual(crypto_tls_verify.main(["link.py"]), 1)


if __name__ == "__main__":
    unittest.main()
