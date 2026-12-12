"""Offline tests only. Never request a dataset during discovery."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"/"worldforge"))
try:
    import fetch_m2_data as fetch
    import inventory_environment as inventory
finally:
    sys.path.pop(0)


class Response(io.BytesIO):
    def __init__(self, body, length=None):
        super().__init__(body)
        self.headers = {} if length is None else {"Content-Length": str(length)}


class Acquisition(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = b"II*\x00sample"
        self.spec = fetch.Source("7", "https://example.invalid/test.tif", len(self.data), "tiff")
        self.records = {"version": 1, "files": {}}

    def acquire(self, body, length=None):
        return fetch.acquire(self.root, self.spec, self.records, lambda url: Response(body, length))

    def test_envelope(self):
        all_files = list(fetch.sources())
        self.assertEqual(len(set(s.key for s in all_files)), 14)
        self.assertEqual(sum(s.size for s in all_files if fetch.ROLES[s.dataset] == "production"), 360887874)
        self.assertEqual([s.name for s in all_files if s.dataset == "4"],
                         ["031311031.tif", "031311031.tif.msk", "031311031.geojson"])
        self.assertEqual({s.dataset for s in all_files}, {"1", "2", "3", "4", "7", "8"})
        self.assertTrue(all(s.url.startswith("https://") for s in all_files))

    def test_retry_verifies_and_skips(self):
        self.assertEqual(self.acquire(self.data), "downloaded")
        record = json.loads((self.root/"manifest.json").read_text(encoding="utf-8"))
        info = record["files"][self.spec.key]
        self.assertEqual(info["role"], "validation")
        self.assertEqual(info["sha256"], hashlib.sha256(self.data).hexdigest())
        self.assertEqual(fetch.acquire(self.root, self.spec, record, lambda url: self.fail("redownload")), "verified")
        (self.root/self.spec.key).write_bytes(self.data[:-1]+b"x")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.acquire(self.data)

    def test_bad_content_never_published(self):
        for data, length in [(self.data, 9), (self.data[:-1], None), (self.data+b"x", None),
                             (b"<html>oops", None)]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.acquire(data, length)
            self.assertFalse((self.root/self.spec.key).exists())
            self.assertFalse((self.root/"manifest.json").exists())

    def test_orphan_file_preserved(self):
        path = self.root/self.spec.key
        path.parent.mkdir()
        path.write_bytes(b"unowned")
        with self.assertRaisesRegex(ValueError, "existing file"):
            self.acquire(self.data)
        self.assertEqual(path.read_bytes(), b"unowned")

    def test_listing(self):
        xml = b'<ListBucketResult xmlns="urn:s3"><IsTruncated>false</IsTruncated><Contents><Key>test</Key><Size>42</Size></Contents></ListBucketResult>'
        with patch.object(fetch, "request", return_value=Response(xml)):
            self.assertEqual(fetch.cop_catalogue(), {fetch.COP+"test":42})

    def test_redirect_refused(self):
        with self.assertRaisesRegex(ValueError, "redirect"):
            fetch.DirectOnly().redirect_request(None, None, 302, "", {}, "https://example.invalid/other")

    def test_rectangular_maps_and_previews(self):
        header = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + bytes.fromhex("00000400000008000802000000")
        with zipfile.ZipFile(self.root/"Bark_2K-PNG.zip", "w") as z:
            z.writestr("Bark.png", b"thumbnail")
            z.writestr("Bark_2K-PNG_Color.png", header)
        row = inventory.inspect_file(self.root, {"name":"Bark_2K-PNG.zip"}, True)
        self.assertEqual(row["channels"], {"Color":[1024,2048,8]})


if __name__ == "__main__":
    unittest.main()
