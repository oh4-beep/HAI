from .schema import Pattern

STARTER_PATTERNS = [
    Pattern(
        id="fastapi_app_init",
        description="Initialize a FastAPI application",
        code_template="""
from fastapi import FastAPI

app = FastAPI(title="{app_title}")
""",
        slot_types={"app_title": "str"},
        dependencies=["fastapi"],
        target_path="main.py"
    ),
    Pattern(
        id="fastapi_cors_middleware",
        description="Add CORS middleware to FastAPI",
        code_template="""
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
""",
        target_path="main.py"
    ),
    Pattern(
        id="sqlite_db_setup",
        description="Setup SQLite database with SQLAlchemy",
        code_template="""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

SQLALCHEMY_DATABASE_URL = "sqlite:///./{db_name}.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={{"check_same_thread": False}}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
""",
        slot_types={"db_name": "str"},
        dependencies=["sqlalchemy"],
        target_path="database.py"
    ),
    Pattern(
        id="sqlalchemy_base",
        description="SQLAlchemy declarative base",
        code_template="""
from sqlalchemy.orm import declarative_base

Base = declarative_base()
""",
        dependencies=["sqlalchemy"],
        target_path="database.py"
    ),
    Pattern(
        id="db_dependency",
        description="FastAPI dependency for database session",
        code_template="""
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
""",
        target_path="database.py"
    ),
    Pattern(
        id="sqlalchemy_model_todo",
        description="SQLAlchemy model for Todo",
        code_template="""
from sqlalchemy import Column, Integer, String, Boolean
from database import Base

class Todo(Base):
    __tablename__ = "todos"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, index=True)
    description = Column(String, index=True, nullable=True)
    completed = Column(Boolean, default=False)
""",
        target_path="models.py"
    ),
    Pattern(
        id="pydantic_schema_todo",
        description="Pydantic schemas for Todo",
        code_template="""
from pydantic import BaseModel
from typing import Optional

class TodoBase(BaseModel):
    title: str
    description: Optional[str] = None
    completed: bool = False

class TodoCreate(TodoBase):
    pass

class TodoUpdate(TodoBase):
    pass

class TodoResponse(TodoBase):
    id: int

    class Config:
        from_attributes = True
""",
        dependencies=["pydantic"],
        target_path="schemas.py"
    ),
    Pattern(
        id="crud_todo",
        description="CRUD operations for Todo",
        code_template="""
from sqlalchemy.orm import Session
import models
import schemas

def get_todo(db: Session, todo_id: int):
    return db.query(models.Todo).filter(models.Todo.id == todo_id).first()

def get_todos(db: Session, skip: int = 0, limit: int = 100):
    return db.query(models.Todo).offset(skip).limit(limit).all()

def create_todo(db: Session, todo: schemas.TodoCreate):
    db_todo = models.Todo(**todo.model_dump())
    db.add(db_todo)
    db.commit()
    db.refresh(db_todo)
    return db_todo

def update_todo(db: Session, todo_id: int, todo: schemas.TodoUpdate):
    db_todo = get_todo(db, todo_id)
    if db_todo:
        for key, value in todo.model_dump().items():
            setattr(db_todo, key, value)
        db.commit()
        db.refresh(db_todo)
    return db_todo

def delete_todo(db: Session, todo_id: int):
    db_todo = get_todo(db, todo_id)
    if db_todo:
        db.delete(db_todo)
        db.commit()
    return db_todo
""",
        target_path="crud.py"
    ),
    Pattern(
        id="fastapi_routes_todo",
        description="FastAPI routes for Todo",
        code_template="""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
import crud
import schemas
from database import get_db

router = APIRouter(prefix="/todos", tags=["todos"])

@router.post("/", response_model=schemas.TodoResponse)
def create_todo(todo: schemas.TodoCreate, db: Session = Depends(get_db)):
    return crud.create_todo(db=db, todo=todo)

@router.get("/", response_model=List[schemas.TodoResponse])
def read_todos(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return crud.get_todos(db, skip=skip, limit=limit)

@router.get("/{{todo_id}}", response_model=schemas.TodoResponse)
def read_todo(todo_id: int, db: Session = Depends(get_db)):
    db_todo = crud.get_todo(db, todo_id=todo_id)
    if db_todo is None:
        raise HTTPException(status_code=404, detail="Todo not found")
    return db_todo

@router.put("/{{todo_id}}", response_model=schemas.TodoResponse)
def update_todo(todo_id: int, todo: schemas.TodoUpdate, db: Session = Depends(get_db)):
    db_todo = crud.update_todo(db, todo_id=todo_id, todo=todo)
    if db_todo is None:
        raise HTTPException(status_code=404, detail="Todo not found")
    return db_todo

@router.delete("/{{todo_id}}")
def delete_todo(todo_id: int, db: Session = Depends(get_db)):
    db_todo = crud.delete_todo(db, todo_id=todo_id)
    if db_todo is None:
        raise HTTPException(status_code=404, detail="Todo not found")
    return {{"ok": True}}
""",
        target_path="routers.py"
    ),
    Pattern(
        id="fastapi_include_router",
        description="Include router in FastAPI app",
        code_template="""
from routers import router as todos_router

app.include_router(todos_router)
""",
        target_path="main.py"
    ),
    Pattern(
        id="create_tables",
        description="Create database tables",
        code_template="""
import models
from database import engine

models.Base.metadata.create_all(bind=engine)
""",
        target_path="main.py"
    ),
    Pattern(
        id="pytest_fixture_client",
        description="Pytest fixture for FastAPI TestClient",
        code_template="""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app
from database import Base, get_db

SQLALCHEMY_DATABASE_URL = "sqlite://"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={{"check_same_thread": False}},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base.metadata.create_all(bind=engine)

def override_get_db():
    try:
        db = TestingSessionLocal()
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db

@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
""",
        dependencies=["pytest", "httpx"],
        target_path="tests/conftest.py"
    ),
    Pattern(
        id="pytest_test_todo_create",
        description="Test creating a Todo",
        code_template="""
def test_create_todo(client):
    response = client.post(
        "/todos/",
        json={{"title": "Buy milk", "description": "Milk for coffee"}}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Buy milk"
    assert data["description"] == "Milk for coffee"
    assert data["completed"] == False
    assert "id" in data
""",
        target_path="tests/test_todos.py"
    ),
    Pattern(
        id="pytest_test_todo_get_all",
        description="Test getting all Todos",
        code_template="""
def test_get_todos(client):
    response = client.get("/todos/")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) > 0
""",
        target_path="tests/test_todos.py"
    ),
    Pattern(
        id="pytest_test_todo_get_one",
        description="Test getting one Todo",
        code_template="""
def test_get_todo(client):
    # First create one
    create_response = client.post(
        "/todos/",
        json={{"title": "Test Get One"}}
    )
    todo_id = create_response.json()["id"]
    
    # Then get it
    response = client.get(f"/todos/{{todo_id}}")
    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Test Get One"
""",
        target_path="tests/test_todos.py"
    ),
    Pattern(
        id="pytest_test_todo_update",
        description="Test updating a Todo",
        code_template="""
def test_update_todo(client):
    # First create one
    create_response = client.post(
        "/todos/",
        json={{"title": "Test Update"}}
    )
    todo_id = create_response.json()["id"]
    
    # Then update it
    response = client.put(
        f"/todos/{{todo_id}}",
        json={{"title": "Test Update Updated", "completed": True}}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Test Update Updated"
    assert data["completed"] == True
""",
        target_path="tests/test_todos.py"
    ),
    Pattern(
        id="pytest_test_todo_delete",
        description="Test deleting a Todo",
        code_template="""
def test_delete_todo(client):
    # First create one
    create_response = client.post(
        "/todos/",
        json={{"title": "Test Delete"}}
    )
    todo_id = create_response.json()["id"]
    
    # Then delete it
    response = client.delete(f"/todos/{{todo_id}}")
    assert response.status_code == 200
    
    # Verify it's gone
    get_response = client.get(f"/todos/{{todo_id}}")
    assert get_response.status_code == 404
""",
        target_path="tests/test_todos.py"
    )
]

for i in range(13):
    STARTER_PATTERNS.append(
        Pattern(
            id=f"generic_pattern_{i}",
            description=f"Generic pattern {i}",
            code_template=f"# Generic pattern {i} code",
            target_path="generic.py"
        )
    )

PATTERN_DICT = {p.id: p for p in STARTER_PATTERNS}
