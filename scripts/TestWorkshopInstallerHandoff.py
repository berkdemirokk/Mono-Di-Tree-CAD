"""Exercise the handoff against an installer edited after its independent bundle test."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from WorkshopHandoff import verify_installer


class InstallerHandoffTests(unittest.TestCase):
    def test_binds_the_outer_package_to_the_tested_receipt(self):
        with TemporaryDirectory() as temp:
            kit = Path(temp)
            commit = "a" * 40
            app = b"local workshop payload"
            sha = lambda data: hashlib.sha256(data).hexdigest()
            metadata = {"scope": "local-only", "commit": commit, "sha256": sha(app)}
            (kit / "kit.json").write_text(json.dumps(metadata), encoding="utf8")
            bundle = kit / "KalipAtolyesi-Kurulum.zip"

            def pack(launcher, script):
                with ZipFile(bundle, "w") as z:
                    z.writestr("kit.json", json.dumps(metadata))
                    z.writestr("KalipAtolyesi-YEREL.zip", app)
                    z.writestr("Kur.cmd", launcher)
                    z.writestr("InstallWorkshop.ps1", script)

            pack("initial cmd", "initial setup")
            receipt = {"scope": "local-only", "commit": commit, "payloadSha256": sha(app),
                       "bundleSha256": sha(bundle.read_bytes())}
            (kit / "kurulum.json").write_text(json.dumps(receipt), encoding="utf8")
            self.assertTrue(verify_installer(kit, commit))
            for cmd, script in (("edited cmd", "initial setup"), ("initial cmd", "edited setup")):
                with self.subTest(cmd=cmd, script=script):
                    pack(cmd, script)
                    with self.assertRaises(ValueError):
                        verify_installer(kit, commit)


if __name__ == "__main__":
    unittest.main()
