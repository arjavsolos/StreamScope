import json
import unittest
from http.client import HTTPConnection
from threading import Thread

from streamscope.app import server


class Workspace(unittest.TestCase):
    def test_pipeline_verdict_with_clean_interfaces(self):
        import tempfile
        from pathlib import Path
        from streamscope.app import inspect_wave
        from streamscope.examples import write_vcd
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wave = root/"test.vcd"
            write_vcd(wave, [(1, 1, 1, 1, 15, 10)])
            other = """$var wire 1 a out_tvalid $end
$var wire 1 b out_tready $end
$var wire 1 e out_tlast $end
$var wire 32 z out_tdata $end
"""
            wave.write_text(wave.read_text().replace("$upscope", other+"$upscope")
                            .replace("#0 0!", "#0 0! b1011 z"))
            data = inspect_wave(root, wave, dict(stages=["top.m_axis", "top.out"]))
            self.assertEqual(data["interface_verdict"], "PASS")
            self.assertEqual(data["pipeline_verdict"], "FAIL")
            panel = data["reports"]["Pipeline"]
            report = json.loads(panel.split("const report=", 1)[1].split(";\n", 1)[0])
            self.assertEqual(report["links"][0]["issue"]["bytes"],
                             [dict(lane=0, expected=10, actual=11)])
            self.assertEqual(data["verdict"], "FAIL")

    def test_pipeline_latency_option(self):
        import tempfile
        from pathlib import Path
        from streamscope.app import inspect_wave
        from streamscope.examples import write_pipeline_demo, PIPELINE_STAGES
        for budget in (None, 0, 1, 2, -1, True, 1.5, "2", 2**53):
            with self.subTest(budget=budget), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                wave = root/"demo.vcd"
                write_pipeline_demo(wave)
                options = dict(stages=PIPELINE_STAGES[:2], max_latency=budget)
                if budget is not None and (type(budget) is not int or budget not in (0, 1, 2)):
                    with self.assertRaisesRegex(ValueError, "latency"):
                        inspect_wave(root, wave, options)
                else:
                    data = inspect_wave(root, wave, options)
                    self.assertEqual(data["pipeline_verdict"], "FAIL" if budget in (0, 1) else "PASS")

    def test_local_session(self):
        with server() as http:
            worker = Thread(target=http.serve_forever, args=(0.02,), daemon=True)
            worker.start()
            try:
                def request(method, headers, body=b""):
                    client = HTTPConnection(http.host, timeout=5)
                    try:
                        client.request(method, "/", body, headers)
                        response = client.getresponse()
                        return response.status, response.read()
                    finally:
                        client.close()

                self.assertEqual(request("GET", {"Host":"example.com"})[0],404)
                self.assertEqual(request("POST", {})[0],403)
                status, page = request("GET", {})
                self.assertEqual(status,200)
                self.assertIn(http.token.encode(),page)
                headers = {"X-Session":http.token}
                self.assertEqual(request("POST",headers,b"invalid")[0],400)
                headers["X-Options"] = '{"demo":true}'
                status, payload = request("POST",headers)
                self.assertEqual(status,200)
                data = json.loads(payload)
                self.assertEqual((data["total"],data["findings"]),(5,2))
                self.assertEqual(set(data["reports"]),{"Transactions","Diagnostics"})
            finally:
                http.shutdown()
                worker.join()
