from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from repogym.database import Base
from repogym.models import Repository, AnalysisJob

def test_repository_and_job_persist(tmp_path):
    engine=create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    Session=sessionmaker(bind=engine)
    with Session() as db:
        repo=Repository(name="fixture",source="zip",root_path=str(tmp_path),status="queued")
        db.add(repo); db.flush(); db.add(AnalysisJob(repository_id=repo.id)); db.commit(); rid=repo.id
    with Session() as db:
        repo=db.get(Repository,rid)
        assert repo is not None and repo.status=="queued"
        assert db.query(AnalysisJob).filter_by(repository_id=rid).one().status=="queued"
    engine.dispose()
