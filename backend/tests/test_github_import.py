import io
import json
import tarfile
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from repogym.analysis import service
from repogym.database import Base
from repogym.ingestion import github
from repogym.models import AnalysisJob, CodeSymbol, Dependency, Repository, RepositoryFile


def archive(files: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as tf:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tf.addfile(info, io.BytesIO(content))
    return output.getvalue()


class Response(io.BytesIO):
    def __init__(self, data: bytes, url: str):
        super().__init__(data)
        self.url = url

    def geturl(self):
        return self.url


def github_responses(monkeypatch, metadata: dict, archive_bytes: bytes | None = None):
    calls = []
    def open_url(request, timeout):
        url = request.full_url
        calls.append(url)
        if url == "https://api.github.com/repos/example/repo":
            return Response(json.dumps(metadata).encode(), url)
        if archive_bytes is None:
            raise AssertionError("empty repositories must not request an archive")
        return Response(archive_bytes, url)
    monkeypatch.setattr(github.urllib.request, "urlopen", open_url)
    return calls


def test_default_branch_readme_only_and_nested_file_extraction(tmp_path, monkeypatch):
    payload = archive({
        "repo-stable/README": b"Hello from README\n",
        "repo-stable/src/nested/main.py": b"def main():\n    return 1\n",
        "repo-stable/node_modules/ignored.js": b"ignored",
        "repo-stable/image.png": b"\x00\x01",
    })
    calls = github_responses(monkeypatch, {"default_branch": "stable/current", "size": 1}, payload)

    result = github.download_github("https://github.com/example/repo", tmp_path / "repo")

    assert calls[1] == "https://codeload.github.com/example/repo/tar.gz/refs/heads/stable/current"
    assert result.default_branch == "stable/current"
    assert result.source_file_count == 4
    assert result.downloaded_file_count == 2
    assert (tmp_path / "repo" / "README").read_text() == "Hello from README\n"
    assert (tmp_path / "repo" / "src/nested/main.py").exists()
    assert not (tmp_path / "repo" / "node_modules/ignored.js").exists()


def test_empty_repository_skips_archive_fetch(tmp_path, monkeypatch):
    calls = github_responses(monkeypatch, {"default_branch": None, "size": 0})
    result = github.download_github("https://github.com/example/repo", tmp_path / "empty")
    assert result.source_file_count == result.downloaded_file_count == 0
    assert calls == ["https://api.github.com/repos/example/repo"]


def test_large_archive_fails_explicitly_instead_of_indexing_a_partial_tree(tmp_path, monkeypatch):
    payload = archive({f"repo/src/{index}.py": b"x\n" for index in range(3)})
    github_responses(monkeypatch, {"default_branch": "main", "size": 1}, payload)
    monkeypatch.setattr(github.settings, "max_files", 2)
    with pytest.raises(ValueError, match="analysis limits"):
        github.download_github("https://github.com/example/repo", tmp_path / "large")


def test_archive_import_uses_full_tarball_not_truncatable_recursive_tree(tmp_path, monkeypatch):
    payload = archive({f"repo/src/pkg/{index}.py": b"pass\n" for index in range(7)})
    calls = github_responses(monkeypatch, {"default_branch": "main", "size": 1}, payload)
    result = github.download_github("https://github.com/example/repo", tmp_path / "nested")
    assert len(calls) == 2
    assert all("git/trees" not in url for url in calls)
    assert result.source_file_count == result.downloaded_file_count == 7
    assert (tmp_path / "nested/src/pkg/6.py").exists()


def analyzed_repo(tmp_path, monkeypatch, *, source="github", ingestion=None, files=None):
    engine = create_engine(f"sqlite:///{tmp_path / 'analysis.db'}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    root = tmp_path / "source"
    root.mkdir()
    for relative, contents in (files or {}).items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
    with Session() as db:
        repo = Repository(name="example/repo", source=source, root_path=str(root), overview=ingestion or {})
        db.add(repo)
        db.flush()
        db.add(AnalysisJob(repository_id=repo.id))
        db.commit()
        repo_id = repo.id
    monkeypatch.setattr(service, "SessionLocal", Session)
    service.analyze_repository(repo_id)
    with Session() as db:
        repo = db.get(Repository, repo_id)
        snapshot = {
            "status": repo.status,
            "error": repo.error,
            "overview": repo.overview,
            "files": db.query(RepositoryFile).filter_by(repository_id=repo_id).count(),
            "symbols": db.query(CodeSymbol).filter_by(repository_id=repo_id).count(),
            "dependencies": db.query(Dependency).filter_by(repository_id=repo_id).count(),
            "job": db.query(AnalysisJob).filter_by(repository_id=repo_id).one().status,
        }
    engine.dispose()
    return snapshot


def test_readme_only_repository_reaches_ready_with_one_file(tmp_path, monkeypatch):
    result = analyzed_repo(tmp_path, monkeypatch,
        ingestion={"source_file_count": 1, "downloaded_file_count": 1, "repository_size_kb": 1},
        files={"README": "Hello from GitHub\n"})
    assert result["status"] == "ready"
    assert result["files"] == 1
    assert result["symbols"] == 0
    assert result["overview"]["file_count"] == 1


def test_nested_source_files_persist_file_symbol_and_dependency_counts(tmp_path, monkeypatch):
    result = analyzed_repo(tmp_path, monkeypatch,
        ingestion={"default_branch": "main", "source_file_count": 2, "downloaded_file_count": 2, "repository_size_kb": 1},
        files={
            "src/pkg/main.py": "from .helper import greet\ndef main():\n    return greet()\n",
            "src/pkg/helper.py": "def greet():\n    return 'hi'\n",
        })
    assert (result["status"], result["files"], result["symbols"], result["dependencies"]) == ("ready", 2, 2, 1)
    assert result["overview"]["default_branch"] == "main"


def test_genuinely_empty_github_repository_is_explicitly_empty(tmp_path, monkeypatch):
    result = analyzed_repo(tmp_path, monkeypatch,
        ingestion={"source_file_count": 0, "downloaded_file_count": 0, "repository_size_kb": 0})
    assert result["status"] == result["job"] == "empty"
    assert result["files"] == 0
    assert "empty" in result["error"].lower()


def test_nonempty_unindexable_github_repository_fails_with_safe_explanation(tmp_path, monkeypatch):
    result = analyzed_repo(tmp_path, monkeypatch,
        ingestion={"source_file_count": 2, "downloaded_file_count": 0, "repository_size_kb": 1})
    assert result["status"] == result["job"] == "failed"
    assert "none could be indexed" in result["error"]


def test_incomplete_indexing_is_reported_as_partial(tmp_path, monkeypatch):
    result = analyzed_repo(tmp_path, monkeypatch,
        ingestion={"source_file_count": 2, "downloaded_file_count": 2, "repository_size_kb": 1},
        files={"src/one.py": "def one(): pass\n"})
    assert result["status"] == result["job"] == "partial"
    assert "1 of 2" in result["error"]


def test_zip_empty_behavior_remains_ready(tmp_path, monkeypatch):
    result = analyzed_repo(tmp_path, monkeypatch, source="zip")
    assert result["status"] == "ready"
    assert result["job"] == "completed"
