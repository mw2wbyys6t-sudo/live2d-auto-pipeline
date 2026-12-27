"""Read the latest atomic parameter snapshot published by the Rust workbench."""
import json
from pathlib import Path


class StudioControl:
    def __init__(self, directory):
        self.directory = Path(directory) if directory else None
        self.signature = None
        self.parameters = {}

    def stopped(self):
        return self.directory is not None and (self.directory / "stop").is_file()

    def latest(self):
        if self.directory is None:
            return {}
        path = self.directory / "parameters.json"
        try:
            info = path.stat()
            signature = (info.st_mtime_ns, info.st_size, info.st_ino)
            if signature != self.signature:
                with path.open(encoding="utf-8") as handle:
                    frame = json.load(handle)
                self.parameters = frame if isinstance(frame, dict) else {}
                self.signature = signature
        except (OSError, ValueError):
            pass
        return self.parameters
