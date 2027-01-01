import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from keepers.server import App, serve


class ServerTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        (base / "Trip").mkdir()
        (base / "Trip" / "a.jpg").write_bytes(b"photo")
        (base / "secret.txt").write_text("secret")
        app = App(base / "data", ["Family"])
        app.open(base / "Trip")
        app.previews.stop()
        self.server = serve(app, 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        self.addCleanup(connection.close)
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        return response.status, response.read()

    def test_marks_are_saved_and_returned(self):
        self.assertEqual(self.request("POST", "/api/mark", {"changes": {"a.jpg": ["1"]}})[0], 200)
        state = json.loads(self.request("GET", "/api/state")[1])
        self.assertEqual((state["photos"], state["marks"]), (["a.jpg"], {"a.jpg": ["1"]}))

    def test_photos_are_served_but_nothing_outside_the_folder(self):
        self.assertEqual(self.request("GET", "/photo/a.jpg"), (200, b"photo"))
        for path in ("/photo/../secret.txt", "/photo/%2e%2e/secret.txt", "/preview/..%2Fsecret.txt", "/../server.py"):
            self.assertEqual(self.request("GET", path)[0], 404, path)

    def test_other_websites_are_refused(self):
        for headers in ({"Origin": "https://example.com"}, {"Host": "example.com"}, {"Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(self.request("GET", "/photo/a.jpg", **headers)[0], 403, headers)
            self.assertEqual(self.request("POST", "/api/mark", {"changes": {}}, **headers)[0], 403, headers)

    def test_wrong_requests_get_an_error(self):
        for body in ({}, [], {"changes": {"missing.jpg": ["1"]}}, {"changes": {"a.jpg": ["9"]}}):
            self.assertEqual(self.request("POST", "/api/mark", body)[0], 400, body)


if __name__ == "__main__":
    unittest.main()
