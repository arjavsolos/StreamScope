import json
import unittest
from http.client import HTTPConnection
from threading import Thread

from streamscope.app import server


class Workspace(unittest.TestCase):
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
