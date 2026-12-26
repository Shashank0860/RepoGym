from pathlib import Path
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text
from pydantic import BaseModel, Field
from .database import Base, engine, get_db, SessionLocal
from .models import Repository, RepositoryFile, CodeSymbol, Dependency, AnalysisJob, LearningMission, FileTerm
from .config import settings
from .ingestion.security import extract_zip, validate_github_url
from .ingestion.github import download_github
from .analysis.service import analyze_repository
from .ai.agent import run_agent
from .ai.provider import ProviderConfigurationError, ProviderError
from .ai.retrieval import search_repository
from .ai.retrieval import safe_indexed_file

Base.metadata.create_all(engine)
app=FastAPI(title="RepoGym API",version="0.1.0",description="Safe repository ingestion and static codebase indexing.")
app.add_middleware(CORSMiddleware,allow_origins=settings.cors_origins,allow_methods=["*"],allow_headers=["*"])
pool=ThreadPoolExecutor(max_workers=2)

class ImportRequest(BaseModel): url: str
class QuestionRequest(BaseModel): question: str = Field(min_length=1,max_length=2000)
class TraceRequest(BaseModel): concept: str = Field(min_length=1,max_length=300)
class ChangePlanRequest(BaseModel): change_description: str = Field(min_length=3,max_length=2000)
class ProgressRequest(BaseModel): completed_tasks: list[int]

@app.get("/api/health")
def health(db:Session=Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status":"ok"}

def repo_dict(r): return {"id":r.id,"name":r.name,"source":r.source,"source_url":r.source_url,"status":r.status,"error":r.error,"technologies":r.technologies or [],"overview":r.overview or {},"created_at":r.created_at}
def create_repo(name,source,url,root,db,ingestion=None):
    r=Repository(name=name,source=source,source_url=url,root_path=str(root),overview=ingestion or {}); db.add(r); db.flush(); j=AnalysisJob(repository_id=r.id); db.add(j); db.commit(); pool.submit(analyze_repository,r.id); return r

@app.post("/api/repositories/import",status_code=202)
def import_github(body:ImportRequest,db:Session=Depends(get_db)):
    try:
        validate_github_url(body.url); root=Path(settings.repository_root)/uuid.uuid4().hex; imported=download_github(body.url,root)
    except ValueError as e:
        if "root" in locals():shutil.rmtree(root,ignore_errors=True)
        raise HTTPException(400,str(e))
    ingestion={"default_branch":imported.default_branch,"source_file_count":imported.source_file_count,"downloaded_file_count":imported.downloaded_file_count,"repository_size_kb":imported.repository_size_kb}
    return repo_dict(create_repo(imported.name,"github",body.url,root,db,ingestion))

@app.post("/api/repositories/upload",status_code=202)
async def upload_zip(file:UploadFile=File(...),db:Session=Depends(get_db)):
    if not file.filename or not file.filename.lower().endswith(".zip"): raise HTTPException(400,"Upload a .zip file")
    data=await file.read(settings.max_zip_bytes+1)
    root=Path(settings.repository_root)/uuid.uuid4().hex
    try: extract_zip(data,root)
    except ValueError as e:
        shutil.rmtree(root,ignore_errors=True)
        raise HTTPException(400,str(e))
    except Exception as e:
        shutil.rmtree(root,ignore_errors=True)
        raise HTTPException(400,"ZIP could not be safely extracted") from e
    return repo_dict(create_repo(Path(file.filename).stem,"zip",None,root,db))

@app.get("/api/repositories")
def list_repositories(db:Session=Depends(get_db)): return [repo_dict(r) for r in db.query(Repository).order_by(Repository.created_at.desc()).all()]
@app.get("/api/repositories/{rid}")
def get_repository(rid:str,db:Session=Depends(get_db)):
    r=db.get(Repository,rid)
    if not r: raise HTTPException(404,"Repository not found")
    return repo_dict(r)
@app.get("/api/repositories/{rid}/status")
def status(rid:str,db:Session=Depends(get_db)):
    r=db.get(Repository,rid)
    if not r: raise HTTPException(404,"Repository not found")
    j=db.query(AnalysisJob).filter_by(repository_id=rid).order_by(AnalysisJob.created_at.desc()).first()
    return {"status":r.status,"stage":j.stage if j else r.status,"error":r.error}
@app.get("/api/repositories/{rid}/files")
def files(rid:str,db:Session=Depends(get_db)):
    if not db.get(Repository,rid): raise HTTPException(404,"Repository not found")
    return [{"path":f.path,"language":f.language,"size":f.size} for f in db.query(RepositoryFile).filter_by(repository_id=rid).order_by(RepositoryFile.path).all()]
@app.get("/api/repositories/{rid}/files/content")
def file_content(rid:str,path:str,db:Session=Depends(get_db)):
    r=db.get(Repository,rid)
    if not r: raise HTTPException(404,"Repository not found")
    try:indexed,actual=safe_indexed_file(db,r,path)
    except ValueError as e: raise HTTPException(404,"File not found") from e
    try:return {"path":indexed.path,"content":actual.read_text(encoding="utf-8")}
    except (OSError,UnicodeDecodeError) as e: raise HTTPException(404,"File content is unavailable") from e
@app.get("/api/repositories/{rid}/symbols")
def symbols(rid:str,file_path:str|None=None,db:Session=Depends(get_db)):
    if not db.get(Repository,rid): raise HTTPException(404,"Repository not found")
    q=db.query(CodeSymbol).filter_by(repository_id=rid)
    if file_path: q=q.filter_by(file_path=file_path)
    return [{"name":s.name,"kind":s.kind,"file_path":s.file_path,"start_line":s.start_line,"end_line":s.end_line} for s in q.order_by(CodeSymbol.file_path,CodeSymbol.start_line).all()]
@app.get("/api/repositories/{rid}/dependencies")
def dependencies(rid:str,db:Session=Depends(get_db)):
    if not db.get(Repository,rid): raise HTTPException(404,"Repository not found")
    return [{"source_path":d.source_path,"target":d.target,"relation":d.relation,"confidence":d.confidence} for d in db.query(Dependency).filter_by(repository_id=rid).all()]
@app.get("/api/repositories/{rid}/overview")
def overview(rid:str,db:Session=Depends(get_db)):
    r=db.get(Repository,rid)
    if not r: raise HTTPException(404,"Repository not found")
    return {**(r.overview or {}),"technologies":r.technologies or []}

def require_repository(rid:str,db:Session)->Repository:
    repo=db.get(Repository,rid)
    if not repo: raise HTTPException(404,"Repository not found")
    if repo.status!="ready": raise HTTPException(409,"Repository analysis is not ready")
    return repo

def agent_response(db:Session,repo:Repository,text:str,mode:str):
    try:return run_agent(db,repo,text,mode)
    except ProviderConfigurationError as e:raise HTTPException(503,str(e))
    except ProviderError as e:raise HTTPException(502,str(e))

@app.get("/api/repositories/{rid}/search")
def repository_search(rid:str,q:str,db:Session=Depends(get_db)):
    repo=require_repository(rid,db)
    return {"query":q,"results":search_repository(db,repo,q,limit=8)}

@app.post("/api/repositories/{rid}/mentor/ask")
def mentor_ask(rid:str,body:QuestionRequest,db:Session=Depends(get_db)):
    repo=require_repository(rid,db)
    return agent_response(db,repo,body.question,"answer")

@app.post("/api/repositories/{rid}/trace")
def trace_feature(rid:str,body:TraceRequest,db:Session=Depends(get_db)):
    repo=require_repository(rid,db)
    return agent_response(db,repo,f"Trace the actual repository flow for: {body.concept}","flow")

@app.post("/api/repositories/{rid}/plan")
def plan_change(rid:str,body:ChangePlanRequest,db:Session=Depends(get_db)):
    repo=require_repository(rid,db)
    return agent_response(db,repo,body.change_description,"plan")

def mission_dict(m:LearningMission):
    return {"id":m.id,"repository_id":m.repository_id,"title":m.title,"objective":m.objective,"difficulty":m.difficulty,"tasks":m.tasks,"hints":m.hints,"references":m.references,"completion_condition":m.completion_condition,"completed_tasks":m.completed_tasks,"status":m.status,"created_at":m.created_at,"updated_at":m.updated_at}

@app.post("/api/repositories/{rid}/missions/generate",status_code=201)
def generate_missions(rid:str,db:Session=Depends(get_db)):
    repo=require_repository(rid,db)
    result=agent_response(db,repo,"Generate learning missions based on concrete indexed repository structures, symbols, and tests.","missions")
    saved=[]
    for raw in result["missions"]:
        mission=LearningMission(repository_id=rid,title=raw["title"],objective=raw["objective"],difficulty=raw["difficulty"],tasks=raw["tasks"],hints=raw["hints"],references=raw["references"],completion_condition=raw["completion_condition"],completed_tasks=[],status="active")
        db.add(mission);saved.append(mission)
    db.commit()
    return {"missions":[mission_dict(m) for m in saved],"security":result.get("security",{})}

@app.get("/api/repositories/{rid}/missions")
def list_missions(rid:str,db:Session=Depends(get_db)):
    if not db.get(Repository,rid):raise HTTPException(404,"Repository not found")
    return [mission_dict(m) for m in db.query(LearningMission).filter_by(repository_id=rid).order_by(LearningMission.created_at.desc()).all()]

@app.patch("/api/repositories/{rid}/missions/{mission_id}/progress")
def update_mission_progress(rid:str,mission_id:str,body:ProgressRequest,db:Session=Depends(get_db)):
    mission=db.query(LearningMission).filter_by(id=mission_id,repository_id=rid).first()
    if not mission:raise HTTPException(404,"Mission not found")
    if any(i<0 or i>=len(mission.tasks) for i in body.completed_tasks):raise HTTPException(400,"Task index is outside this mission")
    mission.completed_tasks=sorted(set(body.completed_tasks))
    mission.status="completed" if mission.tasks and len(mission.completed_tasks)==len(mission.tasks) else "active"
    db.commit();db.refresh(mission)
    return mission_dict(mission)

@app.on_event("startup")
def resume_jobs():
    with SessionLocal() as db:
        for r in db.query(Repository).all():
            has_files=db.query(RepositoryFile.id).filter_by(repository_id=r.id).first() is not None
            has_terms=db.query(FileTerm.id).filter_by(repository_id=r.id).first() is not None
            if r.status in {"queued","analyzing"} or (has_files and not has_terms):pool.submit(analyze_repository,r.id)
