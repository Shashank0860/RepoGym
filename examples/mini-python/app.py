from pathlib import Path

def load_name(path: str) -> str:
    """Return a repository fixture's file name."""
    return Path(path).name

class Workspace:
    def open(self, path: str) -> str:
        return load_name(path)
