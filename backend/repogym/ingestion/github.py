import io, json, tarfile, urllib.request
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from .security import validate_github_url
from ..config import settings

@dataclass(frozen=True)
class GitHubDownload:
    name: str
    default_branch: str | None
    source_file_count: int
    downloaded_file_count: int
    repository_size_kb: int

def download_github(url: str, destination: Path):
    owner,repo=validate_github_url(url)
    api=f"https://api.github.com/repos/{owner}/{repo}"
    def request(u):
        req=urllib.request.Request(u,headers={"User-Agent":"RepoGym/0.1","Accept":"application/vnd.github+json"})
        return urllib.request.urlopen(req,timeout=20)
    try:
        with request(api) as response:
            meta=json.load(response)
        if not isinstance(meta,dict): raise ValueError("GitHub returned invalid repository metadata")
        size_kb=meta.get("size",0)
        if not isinstance(size_kb,int) or size_kb<0: raise ValueError("GitHub returned invalid repository metadata")
        branch=meta.get("default_branch")
        if size_kb==0:
            destination.mkdir(parents=True,exist_ok=True)
            return GitHubDownload(f"{owner}/{repo}",branch,0,0,size_kb)
        if not isinstance(branch,str) or not branch: raise ValueError("GitHub did not report a default branch for this non-empty repository")
        archive=f"https://codeload.github.com/{owner}/{repo}/tar.gz/refs/heads/{quote(branch,safe='/')}"
        with request(archive) as response:
            if response.geturl().split("/")[2] not in {"codeload.github.com","github.com"}: raise ValueError("Unexpected download host")
            data=response.read(settings.max_github_bytes+1)
        if len(data)>settings.max_github_bytes: raise ValueError("Repository download exceeds the size limit")
        destination.mkdir(parents=True,exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(data),mode="r|gz") as tf:
            files=[]; total=0; source_file_count=0; member_count=0; root=destination.resolve()
            from .security import EXCLUDED,is_text_file
            for m in tf:
                member_count+=1
                if member_count>settings.max_files*3+1000: raise ValueError("Repository archive contains too many entries")
                raw=m.name.replace("\\","/"); archive_path=PurePosixPath(raw)
                if archive_path.is_absolute() or any(x==".." for x in raw.split("/")) or (archive_path.parts and ":" in archive_path.parts[0]): raise ValueError("Repository archive contains an unsafe path")
                if len(archive_path.parts)<2: continue
                parts=archive_path.parts[1:]
                if not parts: continue
                if not m.isfile():
                    if m.issym() or m.islnk() or m.isdev() or m.isfifo(): continue
                    continue
                source_file_count+=1
                if source_file_count>settings.max_files: raise ValueError("Repository exceeds analysis limits")
                rel=PurePosixPath(*parts).as_posix()
                if any(x in EXCLUDED for x in parts) or not is_text_file(rel): continue
                if m.size<0 or m.size>settings.max_extract_bytes-total: raise ValueError("Repository exceeds analysis limits")
                out=(root.joinpath(*parts)).resolve()
                if root not in out.parents: raise ValueError("Repository archive contains an unsafe path")
                if out.exists(): raise ValueError("Repository archive contains duplicate file paths")
                source=tf.extractfile(m)
                if source is None: continue
                out.parent.mkdir(parents=True,exist_ok=True); file_total=0
                with source,out.open("wb") as dst:
                    while chunk:=source.read(1024*1024):
                        file_total+=len(chunk);total+=len(chunk)
                        if file_total>m.size or total>settings.max_extract_bytes:
                            dst.close();out.unlink(missing_ok=True)
                            raise ValueError("Repository exceeds analysis limits")
                        dst.write(chunk)
                if file_total!=m.size: raise ValueError("Repository archive contains an invalid file size")
                files.append(rel)
    except Exception as exc:
        if isinstance(exc,ValueError): raise
        raise ValueError("GitHub repository is unavailable or rate limited") from exc
    return GitHubDownload(f"{owner}/{repo}",branch,source_file_count,len(files),size_kb)
