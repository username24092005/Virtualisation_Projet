"""Offline checks only: these do not assert that a Docker/VM deployment works."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "infra" / "frontend" / "deploy-preview.sh"
HTML = ROOT / "app" / "frontend" / "index.html"


class PreviewDeployTests(unittest.TestCase):
    def test_bash_syntax(self):
        subprocess.run(["bash", "-n", str(SCRIPT)], check=True)

    def test_invalid_site_rejected_before_deployment(self):
        for args in ([], ["d"], ["A"]):
            with self.subTest(args=args):
                result = subprocess.run(
                    ["bash", str(SCRIPT), *args], capture_output=True, text=True
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn("Usage:", result.stderr)

    def test_site_specific_html_rendering(self):
        for site in "abc":
            with self.subTest(site=site):
                result = subprocess.run(
                    ["sed", "-e", f"s/Site A/Site {site.upper()}/g",
                     "-e", f"s/worker-a/worker-{site}/g", str(HTML)],
                    check=True, capture_output=True, text=True,
                )
                self.assertIn(f"Site {site.upper()} - worker-{site}", result.stdout)
                self.assertIn("Changes are not saved", result.stdout)
                self.assertNotIn("<script", result.stdout)
                self.assertNotIn("<style", result.stdout)
                if site != "a":
                    self.assertNotIn("Site A", result.stdout)
                    self.assertNotIn("worker-a", result.stdout)


if __name__ == "__main__":
    unittest.main()
