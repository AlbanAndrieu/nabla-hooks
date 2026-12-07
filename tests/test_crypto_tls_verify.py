"""Contract tests for the explicit TLS bypass gate."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "pre_commit_hooks/crypto_tls_verify.py"


class TestCryptoTLSVerify(unittest.TestCase):
    """Test rejection and acceptance with synthetic Python source."""

    def test_bypass_and_safe(self):
        """Detect explicit bypass without echoing the affected statement."""
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "example.py"
            source.write_text(
                "requests.get(url, verify=False)\nctx.check_hostname = False\n",
                encoding="utf-8",
            )
            cmd = [sys.executable, str(HOOK), str(source)]
            blocked = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(blocked.returncode, 1)
            self.assertEqual(blocked.stdout.count("TLS_VERIFICATION_BYPASS_REVIEW"), 2)
            self.assertNotIn("requests.get", blocked.stdout)
            source.write_text("requests.get(url, verify=True)\n", encoding="utf-8")
            accepted = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(accepted.returncode, 0)


if __name__ == "__main__":
    unittest.main()
