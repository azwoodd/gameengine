"""Offline tests only. Never request a dataset during discovery."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from urllib.request import Request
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
        self.assertEqual(len(set(s.key for s in all_files)), 16)
        self.assertEqual(sum(s.size for s in all_files if fetch.ROLES[s.dataset] == "production"), 360887874)
        self.assertEqual([s.name for s in all_files if s.dataset == "4"],
                         ["031311031.tif", "031311031.tif.msk", "031311031.geojson"])
        self.assertEqual({s.dataset for s in all_files}, {"1", "2", "3", "4", "7", "8", "9", "O1"})
        geology, = [s for s in all_files if s.dataset == "O1"]
        self.assertEqual((geology.key, geology.size, geology.kind, fetch.ROLES["O1"]),
                         ("O1/BGS_Geology_625k_bedrock_gpkg.zip", 16680428, "zip", "validation"))
        self.assertEqual(geology.url, "https://www.bgs.ac.uk/download/bgs-geology-625k-bedrock/?wpdmdl=115345")
        self.assertLessEqual(geology.size, 200_000_000)                      # O1 cap
        self.assertNotIn("O1", fetch.DEFERRED)
        self.assertNotIn(geology.url, fetch.REVIEWED_REDIRECTS)              # direct; redirects still refused
        self.assertTrue(all(s.url.startswith("https://") for s in all_files))
        rivers, = [s for s in all_files if s.dataset == "9"]
        self.assertEqual((rivers.key, rivers.size, fetch.ROLES["9"]), ("9/oprvrs_gpkg_gb.zip", 52461242, "validation"))
        self.assertEqual(fetch.PROVIDER_MD5[rivers.key], "dd777b3f966fb814ae2352d9c2076cd4")
        self.assertNotIn("9", fetch.DEFERRED)
        self.assertEqual(fetch.REVIEWED_REDIRECTS[rivers.url],
                         ("omseprd1stdstordownload.blob.core.windows.net",
                          "/downloads/OpenRivers/2026-10/allGB/Geopackage/oprvrs_gpkg_gb.zip"))

    def test_conditional_southern_objects_resume_with_pinned_tags(self):
        south = {s.key: s for s in fetch.southern_sources()}
        self.assertEqual(fetch.MULTIPART["4/031311033.tif"], "1caf76e68c432f53cfcd0374c4fe8dc1-26")
        self.assertEqual(fetch.MULTIPART["4/031311033.geojson"], "d97ba94bcb8473b709fdb19ec4a6249c-5")
        self.assertEqual(fetch.PROVIDER_MD5["4/031311033.tif.msk"], "dc127580d539ba21572502ca57c3cd61")
        self.assertEqual(sum(s.size for s in south.values()), 257776506)
        self.assertNotIn("4/031311033.tif", {s.key for s in fetch.sources()})  # still conditional only

    def test_reviewed_redirect_is_narrow_and_quiet(self):
        api = "https://api.example.invalid/downloads?area=GB&redirect"
        with patch.dict(fetch.REVIEWED_REDIRECTS, {api: ("blob.example.invalid", "/x/rivers.zip")}):
            ok = fetch.ReviewedRedirect(api).redirect_request(
                Request(api), None, 307, "", {}, "https://blob.example.invalid/x/rivers.zip?sig=SECRET")
            self.assertEqual(urlsplit(ok.full_url).hostname, "blob.example.invalid")
            for target in ["http://blob.example.invalid/x/rivers.zip?sig=SECRET",
                           "https://other.example.invalid/x/rivers.zip?sig=SECRET",
                           "https://blob.example.invalid/x/other.zip?sig=SECRET",
                           "https://blob.example.invalid/y/x/rivers.zip?sig=SECRET",
                           "https://blob.example.invalid.evil/x/rivers.zip?sig=SECRET",
                           "https://user@blob.example.invalid/x/rivers.zip?sig=SECRET",
                           "https://blob.example.invalid:8443/x/rivers.zip?sig=SECRET"]:
                with self.subTest(target=target), self.assertRaisesRegex(ValueError, "redirect") as caught:
                    fetch.ReviewedRedirect(api).redirect_request(Request(api), None, 302, "", {}, target)
                self.assertNotIn("SECRET", str(caught.exception))
            handler = fetch.ReviewedRedirect(api)
            handler.redirect_request(Request(api), None, 302, "", {}, "https://blob.example.invalid/x/rivers.zip?s=1")
            with self.assertRaisesRegex(ValueError, "redirect"):
                handler.redirect_request(Request(api), None, 302, "", {}, "https://blob.example.invalid/x/rivers.zip?s=2")
        with self.assertRaisesRegex(ValueError, "redirect"):
            fetch.ReviewedRedirect("https://example.invalid/unreviewed")

    def test_provider_md5_checked_before_publication(self):
        data = b"PK\x03\x04rivers"
        spec = fetch.Source("9", "https://api.example.invalid/downloads?redirect", len(data), "zip", "rivers.zip")
        with patch.dict(fetch.PROVIDER_MD5, {spec.key: hashlib.md5(b"other", usedforsecurity=False).hexdigest()}):
            with self.assertRaisesRegex(ValueError, "MD5"):
                fetch.acquire(self.root, spec, self.records, lambda url: Response(data))
            self.assertFalse((self.root/spec.key).exists())
            self.assertFalse((self.root/"manifest.json").exists())
        with patch.dict(fetch.PROVIDER_MD5, {spec.key: hashlib.md5(data, usedforsecurity=False).hexdigest()}):
            self.assertEqual(fetch.acquire(self.root, spec, self.records, lambda url: Response(data)), "downloaded")
        record = json.loads((self.root/"manifest.json").read_text(encoding="utf-8"))["files"][spec.key]
        self.assertEqual(record["url"], spec.url)
        with self.assertRaisesRegex(ValueError, "header"):
            fetch.checked_bytes(io.BytesIO(b"<html>no zip"), fetch.Source("9", "https://x.invalid/a", 12, "zip", "a.zip"))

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

    def test_resume_checks_complete_multipart_object(self):
        path = self.root/"source.partial"
        path.write_bytes(self.data)
        etag = fetch.multipart_tag(path)
        calls = []
        def read(spec, start, tag):
            self.assertEqual(tag, etag)
            calls.append(start)
            return Response(self.data[start:])
        with patch.dict(fetch.MULTIPART, {self.spec.key: etag}):
            path.write_bytes(self.data[:4])
            self.assertIsNone(fetch.resume_part(self.spec, path, 0, read))
            self.assertEqual(path.read_bytes(), self.data[:4])
            self.assertEqual(fetch.resume_part(self.spec, path, float("inf"), read),
                             hashlib.sha256(self.data).hexdigest())
            self.assertEqual(calls, [4, 4])
            path.write_bytes(b"xxxx")
            with self.assertRaisesRegex(ValueError, "multipart digest"):
                fetch.resume_part(self.spec, path, float("inf"), read)

    def test_range_rejects_changed_or_ignored_response(self):
        n = len(self.data)
        for status, tag, offset in [(200, '"abc"', 4), (206, '"def"', 4), (206, '"abc"', 0)]:
            r = Response(self.data[4:], n-4)
            r.headers.update({"ETag": tag, "Content-Range": f"bytes {offset}-{n-1}/{n}"})
            r.status = status
            r.geturl = lambda: self.spec.url
            with patch.object(fetch, "build_opener") as mocked:
                mocked.return_value.open.return_value = r
                with self.assertRaisesRegex(ValueError, "range"):
                    fetch.read_range(self.spec, 4, "abc")
                self.assertTrue(r.closed)

    def test_conditional_plan_never_downloads_on_missing_evidence(self):
        quiet = patch("builtins.print")
        quiet.start()
        self.addCleanup(quiet.stop)
        argv = ["fetch", "--fetch", "--datasets", "4", "--south-if-needed"]
        for gap, expected in [(False, 3), (True, 6)]:
            with patch.object(fetch, "ROOT", self.root), patch.object(sys, "argv", argv), \
                    patch.object(fetch, "southern_gap", return_value=gap), \
                    patch.object(fetch, "acquire", return_value="verified") as acquire:
                fetch.main()
                self.assertEqual(acquire.call_count, expected)
        with patch.object(fetch, "ROOT", self.root), patch.object(sys, "argv", argv), \
                patch.object(fetch, "southern_gap", side_effect=ValueError("missing evidence")), \
                patch.object(fetch, "acquire", return_value="verified") as acquire:
            with self.assertRaisesRegex(ValueError, "evidence"):
                fetch.main()
            self.assertEqual(acquire.call_count, 3)

    def test_rectangular_maps_and_previews(self):
        header = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + bytes.fromhex("00000400000008000802000000")
        with zipfile.ZipFile(self.root/"Bark_2K-PNG.zip", "w") as z:
            z.writestr("Bark.png", b"thumbnail")
            z.writestr("Bark_2K-PNG_Color.png", header)
        row = inventory.inspect_file(self.root, {"name":"Bark_2K-PNG.zip"}, True)
        self.assertEqual(row["channels"], {"Color":[1024,2048,8]})


if __name__ == "__main__":
    unittest.main()
