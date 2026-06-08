import os
import tempfile
import subprocess
import sys
from stitcher.schema import Recipe, RecipeStep
from stitcher.compose import compose

def test_e2e_fastapi_todo():
    recipe = Recipe(
        name="FastAPI Todo API",
        steps=[
            RecipeStep(pattern_id="fastapi_app_init", slots={"app_title": "Todo API"}),
            RecipeStep(pattern_id="fastapi_cors_middleware", slots={}),
            RecipeStep(pattern_id="sqlite_db_setup", slots={"db_name": "todos"}),
            RecipeStep(pattern_id="sqlalchemy_base", slots={}),
            RecipeStep(pattern_id="db_dependency", slots={}),
            RecipeStep(pattern_id="sqlalchemy_model_todo", slots={}),
            RecipeStep(pattern_id="pydantic_schema_todo", slots={}),
            RecipeStep(pattern_id="crud_todo", slots={}),
            RecipeStep(pattern_id="fastapi_routes_todo", slots={}),
            RecipeStep(pattern_id="fastapi_include_router", slots={}),
            RecipeStep(pattern_id="create_tables", slots={}),
            RecipeStep(pattern_id="pytest_fixture_client", slots={}),
            RecipeStep(pattern_id="pytest_test_todo_create", slots={}),
            RecipeStep(pattern_id="pytest_test_todo_get_all", slots={}),
            RecipeStep(pattern_id="pytest_test_todo_get_one", slots={}),
            RecipeStep(pattern_id="pytest_test_todo_update", slots={}),
            RecipeStep(pattern_id="pytest_test_todo_delete", slots={}),
        ]
    )
    
    with tempfile.TemporaryDirectory() as tmpdir:
        # Run stitcher
        generated_files = compose(recipe, tmpdir)
        
        # Verify files were created
        assert "main.py" in generated_files
        assert "database.py" in generated_files
        assert "models.py" in generated_files
        assert "schemas.py" in generated_files
        assert "crud.py" in generated_files
        assert "routers.py" in generated_files
        assert "tests/conftest.py" in generated_files
        assert "tests/test_todos.py" in generated_files
        
        # Run pytest on the generated tests
        # We need to make sure the generated code can find its own modules
        env = os.environ.copy()
        env["PYTHONPATH"] = tmpdir
        
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/"],
            cwd=tmpdir,
            env=env,
            capture_output=True,
            text=True
        )
        
        print("STDOUT:", result.stdout)
        print("STDERR:", result.stderr)
        
        assert result.returncode == 0, f"Pytest failed in generated app:\n{result.stdout}\n{result.stderr}"
