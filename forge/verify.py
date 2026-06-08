import subprocess
import tempfile
import textwrap
from pathlib import Path
from forge.extract import CompilationUnit, extract_units_from_repo

def verify_unit(unit: CompilationUnit, timeout: int = 10) -> bool:
    """
    Returns True only if:
    1. The unit's code is syntactically valid
    2. The unit's test passes when run in isolation
    3. All dependencies are importable
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        # Write the unit + its test
        test_file = Path(tmpdir) / "test_unit.py"
        test_file.write_text(f"""
{unit.code}

{unit.test_code}
""")
        # Install dependencies
        if unit.dependencies:
            subprocess.run(
                ["uv", "pip", "install"] + unit.dependencies,
                capture_output=True, cwd=tmpdir
            )
        
        # Run the test
        result = subprocess.run(
            ["python", "-m", "pytest", str(test_file), "-x", "--tb=no", "-q"],
            capture_output=True, text=True, timeout=timeout, cwd=tmpdir
        )
        return result.returncode == 0

def build_verified_library(repos_file: str, output_db: str, target: int = 500):
    """Build a library of `target` verified patterns from repos."""
    try:
        from retrieval.hnsw_index import HNSWCodeIndex, CodeSnippet
        index = HNSWCodeIndex(output_db)
        use_hnsw = True
    except ImportError:
        from forge.index import PatternIndex
        index = PatternIndex(output_db)
        use_hnsw = False
    
    verified_count = 0
    
    with open(repos_file) as f:
        repos = [line.strip() for line in f if line.strip()]
    
    for repo_url in repos:
        if verified_count >= target:
            break
        print(f"Processing {repo_url}...")
        try:
            units = extract_units_from_repo(f"https://github.com/{repo_url}")
            for unit in units:
                if verify_unit(unit):
                    if use_hnsw:
                        snippet = CodeSnippet(
                            id=unit.id,
                            code=unit.code,
                            description=unit.description,
                            language=unit.language,
                            source=repo_url
                        )
                        index.add(snippet, slots=unit.slots, dependencies=unit.dependencies, verified=True)
                    else:
                        index.add(unit)
                    verified_count += 1
                    print(f"  ✓ {unit.id} ({verified_count}/{target})")
        except Exception as e:
            print(f"  ✗ Failed: {e}")
            
    if use_hnsw:
        index.save()
    
    print(f"\nLibrary built: {verified_count} verified patterns")
    return verified_count

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--repos", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--target", type=int, default=500)
    args = parser.parse_args()
    build_verified_library(args.repos, args.output, args.target)

if __name__ == "__main__":
    main()
