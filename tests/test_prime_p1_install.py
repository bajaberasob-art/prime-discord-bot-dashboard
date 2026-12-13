"""Installer safety checks; CI does not download real model weights."""
import hashlib
import io
import tempfile
import tarfile
import unittest
from pathlib import Path
from unittest.mock import patch

import prime_p1_install as installer


class InstallerTests(unittest.TestCase):
    def test_checksum_and_size(self):
        data = b"GGUF test payload"
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / "model"
            with patch.object(installer, "request", return_value=io.BytesIO(data)):
                installer.download("https://example.invalid", dest, hashlib.sha256(data).hexdigest(), 1024)
            self.assertEqual(dest.read_bytes(), data)
            with patch.object(installer, "request", return_value=io.BytesIO(data)):
                with self.assertRaisesRegex(ValueError, "checksum"):
                    installer.download("https://example.invalid", dest.with_name("bad"), "0" * 64, 1024)
            with patch.object(installer, "request", return_value=io.BytesIO(data)):
                with self.assertRaisesRegex(ValueError, "size"):
                    installer.download("https://example.invalid", dest.with_name("large"), "0" * 64, 2)

    @unittest.skipUnless(hasattr(tarfile, "data_filter"), "safe tar extraction unavailable")
    def test_extract_rejects_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dest = root / "runtime"
            dest.mkdir()
            archive = root / "bad.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                member = tarfile.TarInfo("../escaped")
                member.size = 1
                tar.addfile(member, io.BytesIO(b"x"))
            with self.assertRaises(tarfile.FilterError):
                installer.extract_runtime(archive, dest)
            self.assertFalse((root / "escaped").exists())
