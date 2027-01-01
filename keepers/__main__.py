"""Command line: python3 -m keepers [folder] [--albums NAME ...] [--export]"""

import argparse
import sys
from pathlib import Path

from .library import Library, LibraryError
from .server import App, serve

DATA = Path(__file__).resolve().parent.parent / "data"


def main():
    parser = argparse.ArgumentParser(prog="keepers", description="Sort a folder of photos into albums.")
    parser.add_argument("folder", nargs="?", help="the folder of photos (default: the last one opened)")
    parser.add_argument("--albums", nargs="+", metavar="NAME", help="album names for a folder opened for the first time")
    parser.add_argument("--export", action="store_true", help="copy the albums into folders without opening the page")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data", type=Path, default=DATA, help="where marks, previews and exports are kept")
    options = parser.parse_args()
    options.data.mkdir(parents=True, exist_ok=True)

    try:
        if options.export:
            if not options.folder:
                parser.error("--export needs a folder")
            export(Library(options.folder, options.data, options.albums))
            return
        app = App(options.data, options.albums)
        if options.folder:
            app.open(options.folder)
        else:
            app.open_last()
    except LibraryError as error:
        sys.exit(str(error))

    try:
        server = serve(app, options.port)
    except OSError:
        sys.exit(f"Port {options.port} is in use. Choose another with --port.")
    print(f"Open http://localhost:{options.port} (press Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


def export(library):
    counts = library.export()
    print(library.export_folder)
    for album in library.albums:
        print(f"  {album['name']}: {counts[album['id']]}")


if __name__ == "__main__":
    main()
