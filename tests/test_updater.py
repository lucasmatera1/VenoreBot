import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import release
import updater


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


class UpdaterTests(unittest.TestCase):
    def test_parse_and_compare_versions(self):
        self.assertEqual(updater.parse_version("v2.1.0"), (2, 1, 0))
        self.assertTrue(updater.is_newer_version("2.1", "2.0"))
        self.assertTrue(updater.is_newer_version("v2.0.1", "2.0"))
        self.assertFalse(updater.is_newer_version("2.0", "2.0"))
        self.assertFalse(updater.is_newer_version("1.9.9", "2.0"))

    def test_apply_update_preserves_personal_files_and_updates_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("OLD = 1\n", encoding="utf-8")
            (root / "config.json").write_text('{"char_name": "MySecretChar"}', encoding="utf-8")
            (root / ".chrome_profile").mkdir()
            (root / ".chrome_profile" / "cookies").write_text("secret-cookie", encoding="utf-8")
            (root / "profiles" / "conta2").mkdir(parents=True)
            (root / "profiles" / "conta2" / "config.json").write_text('{"char_name": "Alt"}', encoding="utf-8")

            # Malicious/noisy ZIP trying to overwrite config.json and .chrome_profile along with valid app.py
            payload = _make_zip_bytes({
                "VenoreBot/app.py": b"NEW = 2\n",
                "VenoreBot/config.json": b'{"char_name": "OVERWRITTEN"}',
                "VenoreBot/.chrome_profile/cookies": b"wiped",
                "VenoreBot/profiles/conta2/config.json": b"wiped",
                "VenoreBot/templates/new.png": b"\x89PNG\r\n\x1a\n",
            })
            sha = updater.sha256_bytes(payload)
            res = updater.apply_update_from_zip_bytes(
                root, payload, expected_sha256=sha, install_requirements=False
            )

            self.assertEqual((root / "app.py").read_text(encoding="utf-8"), "NEW = 2\n")
            self.assertTrue((root / "templates" / "new.png").is_file())
            self.assertIn("app.py", res["updated_files"])
            # Personal data MUST be untouched!
            self.assertIn("MySecretChar", (root / "config.json").read_text(encoding="utf-8"))
            self.assertEqual((root / ".chrome_profile" / "cookies").read_text(encoding="utf-8"), "secret-cookie")
            self.assertIn("Alt", (root / "profiles" / "conta2" / "config.json").read_text(encoding="utf-8"))

    def test_apply_update_rejects_bad_sha256_syntax_error_and_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "core.py").write_text("OK = True\n", encoding="utf-8")

            good = _make_zip_bytes({"VenoreBot/core.py": b"OK = False\n"})
            with self.assertRaises(ValueError):
                updater.apply_update_from_zip_bytes(root, good, expected_sha256="deadbeef", install_requirements=False)
            self.assertEqual((root / "core.py").read_text(encoding="utf-8"), "OK = True\n")

            bad_syntax = _make_zip_bytes({"VenoreBot/core.py": b"def broken(:\n"})
            with self.assertRaises(SyntaxError):
                updater.apply_update_from_zip_bytes(root, bad_syntax, install_requirements=False)
            self.assertEqual((root / "core.py").read_text(encoding="utf-8"), "OK = True\n")

            traversal = _make_zip_bytes({"../../evil.py": b"x = 1\n"})
            with self.assertRaises(ValueError):
                updater.apply_update_from_zip_bytes(root, traversal, install_requirements=False)

    def test_check_for_update_parses_github_release_payload(self):
        fake_release = json.dumps({
            "tag_name": "v2.5",
            "body": "Melhorias de velocidade",
            "html_url": "https://github.com/lucasmatera1/VenoreBot/releases/tag/v2.5",
            "assets": [
                {"name": updater.ASSET_ZIP_NAME, "browser_download_url": "https://example.com/update.zip"},
                {"name": updater.ASSET_SHA_NAME, "browser_download_url": "https://example.com/update.zip.sha256"},
            ],
        }).encode("utf-8")
        with patch("updater._http_get_bytes", return_value=fake_release):
            info = updater.check_for_update("2.0", repo="lucasmatera1/VenoreBot")
        self.assertTrue(info["ok"])
        self.assertTrue(info["available"])
        self.assertEqual(info["latest"], "2.5")
        self.assertEqual(info["download_url"], "https://example.com/update.zip")
        self.assertEqual(info["sha256_url"], "https://example.com/update.zip.sha256")

    def test_release_builder_produces_clean_audited_zips(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = release.build_release_artifacts(release.ROOT, out_dir=Path(tmp), version="2.0")
            self.assertTrue(res["update_zip"].is_file())
            self.assertTrue(res["share_zip"].is_file())
            self.assertTrue(res["sha_file"].is_file())
            with zipfile.ZipFile(res["update_zip"], "r") as zf:
                names = set(zf.namelist())
                self.assertIn("VenoreBot/updater.py", names)
                self.assertIn("VenoreBot/INSTALAR.bat", names)
                # Update ZIP must NEVER include config.json
                self.assertNotIn("VenoreBot/config.json", names)
            with zipfile.ZipFile(res["share_zip"], "r") as zf:
                names = set(zf.namelist())
                self.assertIn("VenoreBot/config.json", names)
                cfg = json.loads(zf.read("VenoreBot/config.json").decode("utf-8"))
                self.assertEqual(cfg["char_name"], "")


if __name__ == "__main__":
    unittest.main()
