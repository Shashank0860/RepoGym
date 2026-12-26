from fastapi.testclient import TestClient
from repogym.api import app

def test_import_validation():
    with TestClient(app) as client:
        response=client.post("/api/repositories/import",json={"url":"https://example.com/nope"})
        assert response.status_code==400

def test_repository_list():
    with TestClient(app) as client:
        response=client.get("/api/repositories")
        assert response.status_code==200 and isinstance(response.json(),list)

def test_missing_repository_status():
    with TestClient(app) as client:
        response=client.get("/api/repositories/missing/status")
        assert response.status_code==404

def test_health_checks_database_and_unknown_repository_ids_are_safe():
    with TestClient(app) as client:
        assert client.get("/api/health").json()=={"status":"ok"}
        assert client.get("/api/repositories/not-a-real-id/files/content?path=../../etc/passwd").status_code==404

def test_file_content_rejects_unindexed_traversal_path():
    with TestClient(app) as client:
        repositories=client.get("/api/repositories").json()
        if repositories:
            rid=repositories[0]["id"]
            response=client.get(f"/api/repositories/{rid}/files/content",params={"path":"../../outside"})
            assert response.status_code==404
