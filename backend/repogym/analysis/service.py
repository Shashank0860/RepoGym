import json, os, re, ast
from pathlib import Path
from sqlalchemy import delete
from ..database import SessionLocal
from ..models import Repository, RepositoryFile, CodeSymbol, Dependency, AnalysisJob, FileTerm
from .languages import detect_language
from .parser import python_symbols, js_symbols, imports, exports
from ..ingestion.security import EXCLUDED, is_text_file

def line_terms(value: str) -> set[str]:
    pieces=re.findall(r"[A-Za-z_][A-Za-z0-9_]{1,}",value)
    terms=set()
    for piece in pieces:
        terms.add(piece.lower())
        terms.update(x.lower() for x in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|$)|[0-9]+",piece) if len(x)>1)
    return terms

def top_level_directories(root: Path) -> list[str]:
    return sorted(p.name for p in root.iterdir() if p.is_dir() and p.name not in EXCLUDED)

def analyze_repository(repository_id: str):
    db=SessionLocal()
    try:
        repo=db.get(Repository,repository_id)
        if not repo: return
        repo.status="analyzing"; job=db.query(AnalysisJob).filter_by(repository_id=repository_id).order_by(AnalysisJob.created_at.desc()).first()
        if job: job.status="running"; job.stage="indexing files"
        db.commit()
        db.execute(delete(RepositoryFile).where(RepositoryFile.repository_id==repository_id)); db.execute(delete(CodeSymbol).where(CodeSymbol.repository_id==repository_id)); db.execute(delete(Dependency).where(Dependency.repository_id==repository_id)); db.execute(delete(FileTerm).where(FileTerm.repository_id==repository_id)); db.commit()
        ingestion=dict(repo.overview or {}) if repo.source=="github" else {}
        expected_files=int(ingestion.get("downloaded_file_count",0))
        root=Path(repo.root_path); languages=set(); configs=[]; entry=[]; routes=[]; file_count=0; symbol_count=0
        for path in root.rglob("*"):
            if not path.is_file() or any(part in EXCLUDED for part in path.relative_to(root).parts): continue
            rel=path.relative_to(root).as_posix()
            if not is_text_file(rel): continue
            try:
                if path.stat().st_size > 1_000_000: continue
                source=path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError): continue
            lang=detect_language(rel); file_count+=1
            db.add(RepositoryFile(repository_id=repository_id,path=rel,language=lang,size=path.stat().st_size))
            db.add_all(FileTerm(repository_id=repository_id,file_path=rel,term=term,line_number=0) for term in line_terms(rel))
            for line_number,line in enumerate(source.splitlines(),1):
                db.add_all(FileTerm(repository_id=repository_id,file_path=rel,term=term,line_number=line_number) for term in line_terms(line))
            if lang: languages.add(lang)
            if path.name in {"package.json","pyproject.toml","requirements.txt","Cargo.toml","go.mod","pom.xml","Dockerfile","docker-compose.yml"}: configs.append(rel)
            if re.search(r"(^|/)(main|index|app|server)\.(py|js|jsx|ts|tsx)$",rel): entry.append(rel)
            symbols=python_symbols(source) if lang=="Python" else js_symbols(source,lang) if lang in {"JavaScript","TypeScript"} else []
            for sym in symbols: db.add(CodeSymbol(repository_id=repository_id,file_path=rel,**sym)); symbol_count+=1
            for target in imports(source,lang) if lang in {"Python","JavaScript","TypeScript"} else []:
                db.add(Dependency(repository_id=repository_id,source_path=rel,target=target,relation="imports",confidence="confirmed"))
            for target in exports(source,lang):
                db.add(Dependency(repository_id=repository_id,source_path=rel,target=target,relation="exports",confidence="confirmed"))
            if lang == "Python":
                try:
                    py_tree=ast.parse(source)
                    for node in ast.walk(py_tree):
                        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
                            for decorator in node.decorator_list:
                                if isinstance(decorator,ast.Call) and isinstance(decorator.func,ast.Attribute) and decorator.func.attr in {"get","post","put","patch","delete","route"} and decorator.args and isinstance(decorator.args[0],ast.Constant):
                                    routes.append({"file":rel,"method":decorator.func.attr.upper(),"path":decorator.args[0].value,"handler":node.name})
                except (SyntaxError,ValueError): pass
            elif lang in {"JavaScript","TypeScript"}:
                for method,path_value,handler in re.findall(r"\.(get|post|put|patch|delete)\s*\(\s*['\"]([^'\"]+)['\"]\s*,\s*([\w$]+)",source,re.I):
                    routes.append({"file":rel,"method":method.upper(),"path":path_value,"handler":handler})
        frameworks=[]; managers=[]
        names={Path(c).name for c in configs}
        if "package.json" in names:
            managers.append("npm" if (root/"package-lock.json").exists() else "Node package")
            try:
                pkg=json.loads((root/"package.json").read_text()); deps={**pkg.get("dependencies",{}),**pkg.get("devDependencies",{})}
                frameworks.extend(x for x in ("next","react","vue","express","fastapi") if x in deps)
            except Exception: pass
        if "pyproject.toml" in names or "requirements.txt" in names: managers.append("pip")
        top_dirs=top_level_directories(root)
        repo.technologies=sorted(languages|set(frameworks)|set(managers)); repo.overview={**ingestion,"file_count":file_count,"symbol_count":symbol_count,"configuration_files":configs[:80],"entry_points":entry[:40],"frameworks":frameworks,"package_managers":managers,"top_level_directories":top_dirs,"frontend_directories":[x for x in top_dirs if x.lower() in {"frontend","client","web","ui"}],"backend_directories":[x for x in top_dirs if x.lower() in {"backend","server","api"}],"routes":routes[:250]}
        if repo.source=="github" and file_count==0:
            empty=ingestion.get("source_file_count",0)==0 and ingestion.get("repository_size_kb",0)==0
            repo.status="empty" if empty else "failed"
            repo.error="Repository is empty; no files were available to index." if empty else "Repository contains files, but none could be indexed. Check supported file types and repository size limits."
            if job: job.status=repo.status; job.stage="complete" if empty else "failed"; job.error=repo.error
        elif repo.source=="github" and file_count<expected_files:
            repo.status="partial"; repo.error=f"Indexed {file_count} of {expected_files} supported files; some files exceeded analysis limits or could not be read."
            if job: job.status="partial"; job.stage="partial"; job.error=repo.error
        else:
            repo.status="ready"; repo.error=None
            if job: job.status="completed"; job.stage="complete"; job.error=None
        db.commit()
    except Exception as e:
        db.rollback(); repo=db.get(Repository,repository_id)
        if repo:
            repo.status="failed"
            repo.error="Repository analysis failed due to an internal processing error." if repo.source=="github" else str(e)[:1000]
        job=db.query(AnalysisJob).filter_by(repository_id=repository_id).order_by(AnalysisJob.created_at.desc()).first()
        if job: job.status="failed"; job.stage="failed"; job.error=repo.error if repo else "Repository analysis failed."
        db.commit()
    finally: db.close()
