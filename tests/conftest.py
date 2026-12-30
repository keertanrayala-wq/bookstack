import os
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["TOKEN_SECRET"] = "test-secret"
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.main import app, Base, db_session

@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, expire_on_commit=False)
    def override_db():
        with TestingSession() as session: yield session
    app.dependency_overrides[db_session] = override_db
    app.state.test_session = TestingSession
    with TestClient(app) as c: yield c
    app.dependency_overrides.clear()
    del app.state.test_session
    Base.metadata.drop_all(engine)

def register(client, email="s@vit.ac.in"):
    r = client.post("/auth/register", json={"email": email, "name": "Student", "password": "password123"})
    assert r.status_code == 201
    return {"Authorization": "Bearer " + r.json()["access_token"]}

def staff(client):
    from app.main import User, hash_password
    with client.app.state.test_session() as db:
        db.add(User(email="lib@vit.ac.in", name="Librarian", password_hash=hash_password("password123"), role="staff")); db.commit()
    r = client.post("/auth/login", json={"email":"lib@vit.ac.in", "password":"password123"})
    return {"Authorization":"Bearer " + r.json()["access_token"]}
