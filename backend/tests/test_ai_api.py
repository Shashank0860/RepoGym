import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from repogym.api import app
from repogym.database import Base, get_db
from repogym.models import Repository, RepositoryFile, FileTerm

@pytest.fixture
def repository_api(tmp_path):
    engine=create_engine(f"sqlite:///{tmp_path/'api-ai.db'}")
    Base.metadata.create_all(engine); Session=sessionmaker(bind=engine,expire_on_commit=False)
    root=tmp_path/"source";root.mkdir();(root/"auth.py").write_text("def create_session(user):\n    return user\n",encoding="utf-8")
    with Session() as db:
        repo=Repository(name="api-fixture",source="zip",root_path=str(root),status="ready");db.add(repo);db.flush()
        db.add(RepositoryFile(repository_id=repo.id,path="auth.py",language="Python",size=38));db.add(FileTerm(repository_id=repo.id,file_path="auth.py",term="session",line_number=1));db.commit();rid=repo.id
    def override():
        with Session() as db: yield db
    app.dependency_overrides[get_db]=override
    yield rid
    app.dependency_overrides.clear();engine.dispose()

def test_search_and_missing_ai_configuration(repository_api):
    with TestClient(app) as client:
        result=client.get(f"/api/repositories/{repository_api}/search?q=session")
        assert result.status_code==200 and result.json()["results"][0]["path"]=="auth.py"
        missing=client.post(f"/api/repositories/{repository_api}/mentor/ask",json={"question":"Explain sessions"})
        assert missing.status_code==503 and "REPOGYM_AI_ENDPOINT" in missing.json()["detail"]

def test_provider_failures_return_safe_frontend_messages(repository_api,monkeypatch):
    import repogym.api as api
    from repogym.ai.provider import ProviderError
    monkeypatch.setattr(api,"run_agent",lambda *args,**kwargs:(_ for _ in ()).throw(ProviderError("AI provider rate limited this request")))
    with TestClient(app) as client:
        result=client.post(f"/api/repositories/{repository_api}/mentor/ask",json={"question":"Explain sessions"})
        assert result.status_code==502
        assert result.json()["detail"]=="AI provider rate limited this request"
        assert "secret" not in result.text.lower()

def test_generate_mission_and_update_progress(repository_api,monkeypatch):
    import repogym.api as api
    def fake_agent(db,repo,question,mode):
        return {"missions":[{"title":"Trace sessions","objective":"Understand the function.","difficulty":"beginner","tasks":["Read auth.py"],"hints":["Start at create_session"],"references":[{"path":"auth.py","start_line":1,"end_line":2,"symbol":"create_session"}],"completion_condition":"Explain the return."}]}
    monkeypatch.setattr(api,"run_agent",fake_agent)
    with TestClient(app) as client:
        generated=client.post(f"/api/repositories/{repository_api}/missions/generate")
        assert generated.status_code==201
        mission=generated.json()["missions"][0]
        updated=client.patch(f"/api/repositories/{repository_api}/missions/{mission['id']}/progress",json={"completed_tasks":[0]})
        assert updated.status_code==200 and updated.json()["status"]=="completed"
        assert client.get(f"/api/repositories/{repository_api}/missions").json()[0]["completed_tasks"]==[0]

def test_change_planner_endpoint_validates_input_and_returns_plan(repository_api,monkeypatch):
    import repogym.api as api
    calls={}
    def fake_agent(db,repo,question,mode):
        calls.update(question=question,mode=mode)
        return {"summary":"Use the indexed session entry point.","relevant_files":[{"path":"auth.py","symbol":"create_session","description":"Existing entry point.","confidence":"confirmed","citations":[{"path":"auth.py","start_line":1,"end_line":2}]}],"patterns":[],"components":[],"tests":[],"risks":[],"sequence":[],"missing_information":[],"evidence_found":True,"security":{}}
    monkeypatch.setattr(api,"run_agent",fake_agent)
    with TestClient(app) as client:
        result=client.post(f"/api/repositories/{repository_api}/plan",json={"change_description":"Add password reset"})
        assert result.status_code==200 and result.json()["relevant_files"][0]["path"]=="auth.py"
        assert calls=={"question":"Add password reset","mode":"plan"}
        bad=client.post(f"/api/repositories/{repository_api}/plan",json={"change_description":"x"})
        assert bad.status_code==422

def test_change_planner_provider_failure_is_safe(repository_api,monkeypatch):
    import repogym.api as api
    from repogym.ai.provider import ProviderError
    monkeypatch.setattr(api,"run_agent",lambda *args,**kwargs:(_ for _ in ()).throw(ProviderError("AI provider rate limited this request")))
    with TestClient(app) as client:
        result=client.post(f"/api/repositories/{repository_api}/plan",json={"change_description":"Add password reset"})
        assert result.status_code==502 and result.json()["detail"]=="AI provider rate limited this request"
