"""The local web server behind the Keepers page."""

import json
import mimetypes
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .library import MAX_ALBUMS, Library, LibraryError, file_inside, write_safely
from .previews import Previews

WEB = Path(__file__).parent / "web"
PAGES = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}
CONTENT_POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'"


class App:
    """The library that is open, shared by every request."""

    def __init__(self, data, album_names=None):
        self.data = Path(data).resolve()
        self.album_names = album_names
        self.library = self.previews = None
        self.lock = threading.Lock()

    def open(self, path):
        library = Library(path, self.data, self.album_names)
        if self.previews:
            self.previews.stop()
        self.library, self.previews = library, Previews(library)
        self.previews.start()
        write_safely(self.data / "last.txt", str(library.root))

    def open_last(self):
        last = self.data / "last.txt"
        if last.exists():
            try:
                self.open(last.read_text(encoding="utf-8").strip())
            except LibraryError:
                pass  # the folder was moved or deleted, so the page asks for a folder

    def state(self):
        common = {"canBrowse": sys.platform == "darwin", "maxAlbums": MAX_ALBUMS}
        if not self.library:
            return {**common, "root": None, "albums": [], "photos": [], "marks": {}}
        return {
            **common,
            "root": short_path(self.library.root),
            "export": short_path(self.library.export_folder),
            "albums": self.library.albums,
            "photos": self.library.photos(),
            "marks": self.library.marks,
        }


def short_path(path):
    home = Path.home()
    return f"~/{path.relative_to(home).as_posix()}" if home in path.parents else str(path)


def choose_folder():
    """The macOS folder picker. None if it was cancelled."""
    script = 'POSIX path of (choose folder with prompt "Choose a folder of photos")'
    picked = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    return picked.stdout.strip() or None


def show_folder(path):
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(path)], capture_output=True)


class Handler(BaseHTTPRequestHandler):
    app = None  # set by serve()

    def log_message(self, *args):
        pass

    def reply(self, status, body, content_type="application/json", cache="no-store"):
        content = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Security-Policy", CONTENT_POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def reply_file(self, path, cache="no-store"):
        if not path:
            return self.reply(404, {"error": "Not found."})
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.reply(200, path.read_bytes(), content_type, cache)

    def from_this_page(self):
        """Other websites must not be able to read photos or change marks through the local server."""
        host = self.headers.get("Host", "")
        return (
            host.rsplit(":", 1)[0] in ("localhost", "127.0.0.1")
            and self.headers.get("Origin") in (None, f"http://{host}")
            and self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none")
        )

    def do_GET(self):
        if not self.from_this_page():
            return self.reply(403, {"error": "Keepers only answers its own page."})
        path = unquote(urlsplit(self.path).path)
        if path in PAGES:
            return self.reply_file(WEB / PAGES[path])
        if path == "/api/state":
            with self.app.lock:
                return self.reply(200, self.app.state())
        if path == "/api/progress":
            previews = self.app.previews
            return self.reply(200, {"done": previews.done, "total": previews.total} if previews else {})
        if self.app.library and path.startswith("/preview/"):
            return self.reply_preview(path.removeprefix("/preview/"))
        if self.app.library and path.startswith("/photo/"):
            return self.reply_photo(path.removeprefix("/photo/"))
        self.reply(404, {"error": "Not found."})

    def reply_preview(self, photo):
        preview = file_inside(self.app.previews.folder, self.app.previews.path(photo))
        if preview:
            return self.reply_file(preview, "max-age=3600")
        self.reply_photo(photo, cache="no-store")  # not made yet, so the preview is used next time

    def reply_photo(self, photo, cache="max-age=3600"):
        path = file_inside(self.app.library.root, photo)
        if path and path.suffix.lower() == ".heic":
            path = self.app.previews.large(photo) or path
        self.reply_file(path, cache)

    def do_POST(self):
        if not self.from_this_page():
            return self.reply(403, {"error": "Keepers only answers its own page."})
        actions = {
            "/api/browse": lambda body: {"path": choose_folder()},
            "/api/open": self.open_library,
            "/api/first": self.preview_first,
            "/api/mark": self.mark,
            "/api/albums": self.set_albums,
            "/api/export": self.export,
            "/api/show": self.show_export,
        }
        action = actions.get(self.path)
        if not action:
            return self.reply(404, {"error": "Not found."})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            self.reply(200, action(body))
        except LibraryError as error:
            self.reply(400, {"error": str(error)})
        except (AttributeError, KeyError, TypeError, ValueError):
            self.reply(400, {"error": "The request was not understood."})
        except BrokenPipeError:
            raise
        except OSError as error:
            self.reply(500, {"error": f"{error.strerror}: {error.filename}"})

    def open_library(self, body):
        with self.app.lock:
            self.app.open(body["path"])
        return {}

    def preview_first(self, body):
        self.app.previews.first = str(body["folder"])
        return {}

    def mark(self, body):
        with self.app.lock:
            self.app.library.mark(body["changes"])
        return {}

    def set_albums(self, body):
        with self.app.lock:
            self.app.library.set_albums(body["albums"])
        return {}

    def export(self, body):
        with self.app.lock:
            return {"counts": self.app.library.export()}

    def show_export(self, body):
        show_folder(self.app.library.export_folder)
        return {}


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # Browsers drop image requests while scrolling, which is not an error.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def serve(app, port):
    """A server for the app. Only this computer can connect to it."""
    return Server(("127.0.0.1", port), type("AppHandler", (Handler,), {"app": app}))
