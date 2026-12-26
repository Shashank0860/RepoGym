import io, os, stat, zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse
from ..config import settings

EXCLUDED = {".git", "node_modules", "dist", "build", ".next", "venv", ".venv", "__pycache__", "coverage", "target"}
TEXT_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".json", ".md", ".txt", ".yml", ".yaml", ".toml", ".html", ".css", ".scss", ".sh", ".sql", ".env.example", ".ini", ".cfg", ".xml", ".gitignore"}

def validate_github_url(url: str) -> tuple[str, str]:
    p = urlparse(url)
    parts = [x for x in p.path.strip("/").split("/") if x]
    if p.scheme != "https" or p.hostname != "github.com" or p.port or p.username or p.password or p.query or p.fragment or len(parts) != 2:
        raise ValueError("Use a public repository URL such as https://github.com/owner/repository")
    owner, repo = parts[:2]
    repo = repo.removesuffix(".git")
    if not all(x and x not in (".", "..") and x.replace("-", "a").replace("_", "a").isalnum() for x in (owner, repo)):
        raise ValueError("Invalid GitHub owner or repository name")
    return owner, repo

def is_text_file(path: str) -> bool:
    p = Path(path)
    return p.name.casefold() in {"readme", "dockerfile", "makefile", "license", ".gitignore", ".env.example"} or p.suffix.lower() in TEXT_SUFFIXES

def extract_zip(data: bytes, destination: Path) -> list[str]:
    if len(data) > settings.max_zip_bytes: raise ValueError("ZIP exceeds the compressed size limit")
    destination.mkdir(parents=True, exist_ok=True)
    entries = []
    total = 0
    root=destination.resolve()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > settings.max_files: raise ValueError("ZIP contains too many files")
        seen=set()
        for info in infos:
            mode = info.external_attr >> 16
            file_type=stat.S_IFMT(mode)
            raw = info.filename.replace("\\", "/")
            rel = PurePosixPath(raw)
            if rel.is_absolute() or any(part in ("..", "") for part in raw.split("/")) or (len(rel.parts) and ":" in rel.parts[0]): raise ValueError("ZIP contains an unsafe path")
            if file_type==stat.S_IFLNK: raise ValueError("ZIP contains a symlink")
            if file_type not in (0,stat.S_IFREG): raise ValueError("ZIP contains an unsupported special file")
            if any(part in EXCLUDED for part in rel.parts): continue
            if not is_text_file(raw): continue
            if info.file_size > settings.max_extract_bytes-total: raise ValueError("ZIP exceeds the extracted size limit")
            out = (root / Path(*rel.parts)).resolve()
            if root not in out.parents: raise ValueError("ZIP contains an unsafe path")
            if rel.as_posix() in seen or out.exists(): raise ValueError("ZIP contains duplicate file paths")
            seen.add(rel.as_posix())
            out.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, out.open("wb") as dst:
                file_total=0
                while chunk := src.read(1024 * 1024):
                    file_total+=len(chunk);total+=len(chunk)
                    if file_total>info.file_size or total>settings.max_extract_bytes:
                        dst.close();out.unlink(missing_ok=True)
                        raise ValueError("ZIP exceeds the extracted size limit")
                    dst.write(chunk)
                if file_total!=info.file_size: raise ValueError("ZIP contains an invalid file size")
            entries.append(out.relative_to(root).as_posix())
    return entries
