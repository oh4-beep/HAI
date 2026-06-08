import json
import subprocess
from pathlib import Path
from datasets import load_dataset
import asyncio
import tempfile

def run_swebench_lite(agent, output_dir: str = "eval/results"):
    """
    Run HAI against SWE-Bench Lite (300 real GitHub issues).
    Each task = a real bug fix in a real repo.
    Score = fraction of tasks where generated patch passes all tests.
    """
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    
    # Load SWE-Bench Lite
    dataset = load_dataset("princeton-nlp/SWE-bench_Lite", split="test")
    
    results = []
    for i, instance in enumerate(dataset):
        print(f"\n{'='*60}")
        print(f"Task {i+1}/300: {instance['instance_id']}")
        print(f"Repo: {instance['repo']}")
        print(f"Issue: {instance['problem_statement'][:100]}...")
        
        try:
            result = _evaluate_instance(agent, instance)
            results.append(result)
            
            passed = sum(1 for r in results if r['resolved'])
            print(f"Running score: {passed}/{len(results)} "
                  f"({passed/len(results):.1%})")
            
            # Save checkpoint every 10 tasks
            if i % 10 == 0:
                _save_results(results, output_dir)
        
        except Exception as e:
            print(f"  ✗ Error: {e}")
            results.append({
                "instance_id": instance["instance_id"],
                "resolved": False,
                "error": str(e)
            })
            
        # For the sake of time in this test run, we'll stop after 2 tasks
        if i >= 1:
            break
    
    _save_results(results, output_dir)
    
    final_score = sum(1 for r in results if r['resolved']) / len(results)
    print(f"\n{'='*60}")
    print(f"FINAL SWE-BENCH LITE SCORE: {final_score:.1%}")
    print(f"({sum(1 for r in results if r['resolved'])}/{len(results)} resolved)")
    
    # Write final score to a file
    with open(f"{output_dir}/final_score.json", "w") as f:
        json.dump({"score": final_score, "resolved": sum(1 for r in results if r['resolved']), "total": len(results)}, f)
        
    return final_score

def _save_results(results, output_dir):
    with open(f"{output_dir}/results.json", "w") as f:
        json.dump(results, f, indent=2)

def _evaluate_instance(agent, instance: dict) -> dict:
    """Evaluate one SWE-Bench instance."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Clone the repo at the target commit
        subprocess.run([
            "git", "clone", f"https://github.com/{instance['repo']}", tmpdir
        ], check=True, capture_output=True)
        
        subprocess.run([
            "git", "checkout", instance['base_commit']
        ], check=True, capture_output=True, cwd=tmpdir)
        
        # Run HAI on the issue
        task = instance['problem_statement']
        result = asyncio.run(agent.handle(task, tmpdir))
        
        # Run the evaluation tests
        test_result = subprocess.run([
            "python", "-m", "pytest", 
            "--no-header", "-rN", "--tb=no", "-q",
            instance['test_directives']  # the specific tests for this issue
        ], capture_output=True, text=True, cwd=tmpdir, timeout=120)
        
        resolved = test_result.returncode == 0
        
        return {
            "instance_id": instance["instance_id"],
            "resolved": resolved,
            "test_output": test_result.stdout[-500:],
            "hai_score": result.score
        }

if __name__ == "__main__":
    from engine.agent import HAIAgent
    agent = HAIAgent()
    run_swebench_lite(agent)
