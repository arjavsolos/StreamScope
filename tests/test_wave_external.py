import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks.validation.external import acquire, check
from streamscope.examples import write_vcd


class PinnedCaptures(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        self.case = dict(name="example", repo="owner/project", ref="a"*40, path="sample.vcd",
                         sha256=hashlib.sha256(b"sample").hexdigest())

    def test_offline_and_corrupt_cache(self):
        with self.assertRaises(FileNotFoundError):
            acquire(self.case, self.cache, True)
        path = self.cache/"example.vcd"
        path.write_bytes(b"sample")
        self.assertEqual(acquire(self.case, self.cache, True), path)
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Checksum"):
            acquire(self.case, self.cache, False)

    def test_bad_download_is_never_published(self):
        def download(args, **kwargs):
            Path(args[args.index("--output")+1]).write_bytes(b"bad download")
        with patch("benchmarks.validation.external.subprocess.run", side_effect=download):
            with self.assertRaisesRegex(ValueError, "Checksum"):
                acquire(self.case, self.cache, False)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_correct_verdict_wrong_edge_is_a_failure(self):
        wave = self.cache/"example.vcd"
        write_vcd(wave, [(1,1,0,1,15,9), (1,1,1,1,15,8)])
        self.case.update(port="top.m_axis", verdict="FAIL", beats=1, stalls=1,
                         events=[[1, "payload"]])
        with self.assertRaises(AssertionError):
            check(wave, self.case)
        self.case["events"] = [[2, "payload"]]
        self.assertEqual(check(wave, self.case)["verdict"], "FAIL")
