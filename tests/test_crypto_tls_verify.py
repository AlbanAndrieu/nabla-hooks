"""Contract tests for the explicit TLS bypass gate."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "pre_commit_hooks/crypto-tls-verify.py"

class TestCryptoTLSVerify(unittest.TestCase):
    def test_bypass_and_safe(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "example.py"
            source.write_text("requests.get(url, verify=False)\nctx.check_hostname = False\n")
            blocked = subprocess.run([sys.executable, str(HOOK), str(source)], capture_output=True, text=True)
            self.assertEqual(blocked.returncode, 1)
            self.assertEqual(blocked.stdout.count("TLS_VERIFICATION_BYPASS_REVIEW"), 2)
            self.assertNotIn("requests.get", blocked.stdout)
            source.write_text("requests.get(url, verify=True)\n")
            accepted = subprocess.run([sys.executable, str(HOOK), str(source)], capture_output=True, text=True)
            self.assertEqual(accepted.returncode, 0)
if __name__ == "__main__":
    unittest.main()
