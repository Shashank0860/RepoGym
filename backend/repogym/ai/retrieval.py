import re
import math
import ast
from collections import Counter
from pathlib import Path, PurePosixPath
from sqlalchemy import func
from sqlalchemy.orm import Session
from ..models import Repository, RepositoryFile, CodeSymbol, Dependency, FileTerm
from .security import is_sensitive_path

MAX_RANGE_LINES=80
MAX_RANGE_CHARS=9000
MAX_SEARCH_FILES=8
MAX_TERM_MATCHES=1600
_QUERY_STOP_WORDS={"a","about","an","and","are","as","at","be","by","can","could","does","for","from","how","in","into","is","it","library","of","on","or","the","this","to","value","values","what","when","where","which","with"}

def query_terms(text:str)->list[str]:
    parts=re.findall(r"[A-Za-z_][A-Za-z0-9_]{1,}",text)
    terms=set()
    for part in parts:
        terms.add(part.lower())
        terms.update(x.lower() for x in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|$)|[0-9]+",part) if len(x)>1)
    return sorted(terms-_QUERY_STOP_WORDS)[:16]

def _qualified_python_symbols(source:str)->dict[int,str]:
    """Return indexed Python symbol lines with lexical class/function parents."""
    try: tree=ast.parse(source)
    except (SyntaxError,ValueError): return {}
    names={}
    def walk(nodes: list[ast.stmt], parents: tuple[str,...]=()):
        for node in nodes:
            if isinstance(node,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
                qualified=".".join((*parents,node.name))
                names[node.lineno]=qualified
                nested=getattr(node,"body",None)
                if nested and isinstance(node,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
                    walk(nested,(*parents,node.name))
            elif isinstance(node,(ast.If,ast.For,ast.AsyncFor,ast.While,ast.With,ast.AsyncWith,ast.Try)):
                for field in ("body","orelse","finalbody"):
                    walk(getattr(node,field,[]) or [],parents)
    walk(tree.body)
    return names

def _qualified_queries(text:str)->list[str]:
    return [part.lower() for part in re.findall(r"\b[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+\b",text)]

def safe_indexed_file(db:Session,repo:Repository,path:str)->tuple[RepositoryFile,Path]:
    normalized=path.replace("\\","/")
    pure=PurePosixPath(normalized)
    if pure.is_absolute() or not pure.parts or any(p in {"..","."} for p in pure.parts): raise ValueError("Invalid repository file path")
    rel=pure.as_posix()
    indexed=db.query(RepositoryFile).filter_by(repository_id=repo.id,path=rel).first()
    if not indexed: raise ValueError("File is not in this repository index")
    if is_sensitive_path(rel):raise ValueError("Sensitive file is excluded from AI context")
    root=Path(repo.root_path).resolve(); actual=(root/Path(*pure.parts)).resolve()
    if root not in actual.parents or actual.is_symlink() or not actual.is_file(): raise ValueError("File path is outside the selected repository")
    return indexed,actual

def read_range(db:Session,repo:Repository,path:str,start_line:int,end_line:int)->dict:
    if start_line<1 or end_line<start_line or end_line-start_line+1>MAX_RANGE_LINES: raise ValueError(f"File range must be 1–{MAX_RANGE_LINES} lines")
    indexed,actual=safe_indexed_file(db,repo,path)
    lines=actual.read_text(encoding="utf-8").splitlines()
    if start_line>len(lines): raise ValueError("Start line is beyond the end of the file")
    end=min(end_line,len(lines)); snippet="\n".join(f"{i}: {lines[i-1]}" for i in range(start_line,end+1))[:MAX_RANGE_CHARS]
    return {"path":indexed.path,"start_line":start_line,"end_line":end,"snippet":snippet}

def search_repository(db:Session,repo:Repository,query:str,limit:int=6)->list[dict]:
    terms=query_terms(query)
    if not terms:return []
    total_files=max(1,db.query(RepositoryFile).filter_by(repository_id=repo.id).count())
    document_counts=dict(db.query(FileTerm.term,func.count(func.distinct(FileTerm.file_path))).filter(FileTerm.repository_id==repo.id,FileTerm.term.in_(terms)).group_by(FileTerm.term).all())
    weights={term:math.log(1+(total_files+1)/(document_counts.get(term,0)+1)) for term in terms}
    rows=[]
    for term in sorted(terms,key=lambda value:document_counts.get(value,0)):
        rows.extend(db.query(FileTerm.file_path,FileTerm.term,FileTerm.line_number).filter(FileTerm.repository_id==repo.id,FileTerm.term==term).limit(MAX_TERM_MATCHES).all())
    score=Counter(); matched={}; lines={}; symbol_lines={}
    for path,term,line in rows:
        score[path]+=(2 if line>0 else 1)*weights[term]
        matched.setdefault(path,set()).add(term)
        if line>0: lines.setdefault(path,Counter())[line]+=1
    for path,matched_terms in matched.items():score[path]+=len(matched_terms)*2
    qualified_queries=_qualified_queries(query)
    symbols=db.query(CodeSymbol).filter(CodeSymbol.repository_id==repo.id).all()
    qualified_by_path={}
    qualified_names={name.rsplit(".",1)[-1] for name in qualified_queries}
    candidate_paths={sym.file_path for sym in symbols if sym.name.lower() in qualified_names}
    for path in candidate_paths:
        try:
            indexed,actual=safe_indexed_file(db,repo,path)
            if indexed.language=="Python":qualified_by_path[path]=_qualified_python_symbols(actual.read_text(encoding="utf-8"))
        except (ValueError,OSError,UnicodeDecodeError):continue
    for sym in symbols:
        name=sym.name.lower(); matching=[t for t in terms if t==name or (len(t)>3 and t in name)]
        qualified=qualified_by_path.get(sym.file_path,{}).get(sym.start_line,name).lower()
        exact_qualified=qualified in qualified_queries
        if exact_qualified or matching:
            # Definitions outrank term-only reference hits. A dotted exact match
            # receives a dominant score and selects its precise definition range.
            symbol_score=(10000 if exact_qualified else 500 if name in terms else 40)*max(1,sum(weights[t] for t in matching))
            if exact_qualified: symbol_score=100000
            score[sym.file_path]+=symbol_score
            symbol_lines.setdefault(sym.file_path,Counter())[sym.start_line]+=symbol_score
            lines.setdefault(sym.file_path,Counter())[sym.start_line]+=symbol_score
    for f in db.query(RepositoryFile).filter(RepositoryFile.repository_id==repo.id).all():
        path_terms=query_terms(f.path)
        matching=[t for t in terms if t in path_terms]
        if matching:score[f.path]+=sum(weights[t]*3 for t in matching)
    results=[]
    for path,_ in score.most_common(min(max(limit,1),MAX_SEARCH_FILES)):
        exact_lines=symbol_lines.get(path,Counter())
        line_counts=exact_lines if exact_lines else lines.get(path,Counter())
        start=max(1,line_counts.most_common(1)[0][0]-2) if line_counts else 1
        try: results.append(read_range(db,repo,path,start,start+12))
        except (ValueError,OSError,UnicodeDecodeError): continue
    return results

def file_outline(db:Session,repo:Repository,path:str)->dict:
    indexed,_=safe_indexed_file(db,repo,path)
    symbols=db.query(CodeSymbol).filter_by(repository_id=repo.id,file_path=indexed.path).order_by(CodeSymbol.start_line).limit(250).all()
    return {"path":indexed.path,"language":indexed.language,"size":indexed.size,"symbols":[{"path":indexed.path,"name":s.name,"kind":s.kind,"start_line":s.start_line,"end_line":s.end_line} for s in symbols]}

def symbol_definition(db:Session,repo:Repository,name:str)->list[dict]:
    if "." in name:
        base=name.rsplit(".",1)[-1]
        candidates=db.query(CodeSymbol).filter(CodeSymbol.repository_id==repo.id,CodeSymbol.name.ilike(base)).all()
        symbols=[]
        for symbol in candidates:
            try:
                indexed,actual=safe_indexed_file(db,repo,symbol.file_path)
                if indexed.language=="Python" and _qualified_python_symbols(actual.read_text(encoding="utf-8")).get(symbol.start_line," ").lower()==name.lower():symbols.append(symbol)
            except (ValueError,OSError,UnicodeDecodeError):continue
    else:symbols=db.query(CodeSymbol).filter(CodeSymbol.repository_id==repo.id,CodeSymbol.name.ilike(name)).limit(12).all()
    results=[]
    for symbol in symbols:
        try:results.append(read_range(db,repo,symbol.file_path,symbol.start_line,symbol.end_line))
        except (ValueError,OSError,UnicodeDecodeError):continue
    return results

def references(db:Session,repo:Repository,name:str)->list[dict]:
    rows=db.query(FileTerm.file_path,FileTerm.line_number).filter(FileTerm.repository_id==repo.id,FileTerm.term==name.lower(),FileTerm.line_number>0).limit(30).all()
    results=[]; seen=set()
    for path,line in rows:
        if (path,line) in seen:continue
        seen.add((path,line))
        try:results.append(read_range(db,repo,path,max(1,line-1),line+1))
        except (ValueError,OSError,UnicodeDecodeError):continue
    return results

def dependencies_for(db:Session,repo:Repository,path:str|None=None)->list[dict]:
    q=db.query(Dependency).filter_by(repository_id=repo.id)
    if path:
        safe_indexed_file(db,repo,path); q=q.filter_by(source_path=path.replace("\\","/"))
    results=[]
    for d in q.limit(120).all():
        if is_sensitive_path(d.source_path):continue
        line=db.query(FileTerm.line_number).filter_by(repository_id=repo.id,file_path=d.source_path,term=d.target.lower()).filter(FileTerm.line_number>0).first()
        item={"source_path":d.source_path,"target":d.target,"relation":d.relation,"confidence":d.confidence}
        if line:
            try:item["evidence"]=read_range(db,repo,d.source_path,max(1,line[0]-1),line[0]+1)
            except (ValueError,OSError,UnicodeDecodeError):pass
        results.append(item)
    return results

def related_tests(db:Session,repo:Repository,query:str)->list[dict]:
    tests=db.query(RepositoryFile).filter(RepositoryFile.repository_id==repo.id).filter(RepositoryFile.path.ilike("%test%")|RepositoryFile.path.ilike("%spec%")).limit(200).all()
    terms=set(query_terms(query)); ranked=[]
    for f in tests:
        if is_sensitive_path(f.path):continue
        overlap=len(terms & set(query_terms(f.path)))
        if overlap: ranked.append((overlap,f.path))
    out=[]
    for _,path in sorted(ranked,reverse=True)[:8]: out.append(read_range(db,repo,path,1,20))
    return out
