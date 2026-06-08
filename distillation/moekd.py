import mlx.core as mx
import mlx.nn as nn
import mlx.optimizers as optim
from mlx_lm import load, generate
import json
from pathlib import Path
import argparse

class MoEKDDistiller:
    """
    Mixture-of-Experts Knowledge Distillation.
    
    Teachers:
    - fixer_teacher: specialized in bug fixing (trained on bug-fix pairs)
    - builder_teacher: specialized in code generation (trained on build tasks)
    
    Student: small model that learns to route and combine teacher knowledge.
    
    Loss = cross_entropy(student, ground_truth)
         + alpha * KL(student || fixer_teacher)   [for fix tasks]
         + alpha * KL(student || builder_teacher)  [for build tasks]
    """
    
    def __init__(self, student_path: str, 
                 fixer_teacher_path: str,
                 builder_teacher_path: str,
                 alpha: float = 0.5,
                 temperature: float = 2.0):
        print("Loading student model...")
        try:
            self.student, self.student_tok = load(student_path)
        except Exception as e:
            print(f"Failed to load student model: {e}")
            self.student, self.student_tok = None, None
            
        print("Loading fixer teacher...")
        try:
            self.fixer_teacher, _ = load(fixer_teacher_path)
        except Exception as e:
            print(f"Failed to load fixer teacher, falling back to student model as teacher: {e}")
            self.fixer_teacher = self.student
            
        print("Loading builder teacher...")
        try:
            self.builder_teacher, _ = load(builder_teacher_path)
        except Exception as e:
            print(f"Failed to load builder teacher, falling back to student model as teacher: {e}")
            self.builder_teacher = self.student
        
        self.alpha = alpha
        self.temperature = temperature
    
    def distill_batch(self, batch: list[dict]) -> float:
        """
        Distill one batch of examples.
        Each example: {task_type: "fix"|"build", input: str, output: str}
        Returns total loss.
        """
        total_loss = 0.0
        
        for example in batch:
            task_type = example["task_type"]
            teacher = (self.fixer_teacher if task_type == "fix" 
                      else self.builder_teacher)
            
            if teacher is None or self.student is None:
                continue
                
            # Get teacher logits
            teacher_logits = self._get_logits(teacher, example["input"])
            
            # Get student logits
            student_logits = self._get_logits(self.student, example["input"])
            
            # Compute KL divergence (distillation loss)
            T = self.temperature
            teacher_probs = mx.softmax(teacher_logits / T, axis=-1)
            student_log_probs = mx.log_softmax(student_logits / T, axis=-1)
            kl_loss = -mx.sum(teacher_probs * student_log_probs) * (T ** 2)
            
            # Compute cross entropy (task loss)
            target_tokens = self.student_tok.encode(example["output"])
            ce_loss = self._cross_entropy(student_logits, target_tokens)
            
            loss = (1 - self.alpha) * ce_loss + self.alpha * kl_loss
            total_loss += loss.item()
        
        return total_loss / len(batch) if len(batch) > 0 else 0.0
    
    def generate_distillation_data(self, 
                                    tasks: list[str],
                                    output_path: str,
                                    samples_per_task: int = 100):
        """
        Generate distillation training data using teachers.
        For each task, generate responses from both teachers.
        Save as JSONL for MLX LoRA training.
        """
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w') as f:
            for task in tasks:
                task_type = self._classify_task(task)
                teacher = (self.fixer_teacher if task_type == "fix"
                          else self.builder_teacher)
                
                if teacher is None:
                    # Mock output for testing
                    response = f"def mock_function():\n    # {task}\n    pass"
                else:
                    # Generate teacher response
                    prompt = f"<|im_start|>system\n{self._get_system_prompt(task_type)}<|im_end|>\n<|im_start|>user\n{task}<|im_end|>\n<|im_start|>assistant\n"
                    response = generate(
                        teacher, self.student_tok,
                        prompt=prompt,
                        max_tokens=512
                    )
                
                # Format as ChatML training example
                example = {
                    "messages": [
                        {"role": "system", 
                         "content": self._get_system_prompt(task_type)},
                        {"role": "user", "content": task},
                        {"role": "assistant", "content": response}
                    ]
                }
                f.write(json.dumps(example) + "\n")
                print(f"  Generated: {task[:50]}...")
        
        print(f"\nDistillation data: {len(tasks)} examples → {output_path}")
    
    def _classify_task(self, task: str) -> str:
        fix_keywords = ["fix", "bug", "error", "broken", "exception",
                       "traceback", "failing", "crash", "wrong"]
        return "fix" if any(k in task.lower() for k in fix_keywords) else "build"
    
    def _get_system_prompt(self, task_type: str) -> str:
        if task_type == "fix":
            return ("You are an expert bug fixer. Given broken code and an "
                   "error message, produce the minimal correct fix. "
                   "Always verify your fix mentally before outputting it.")
        return ("You are an expert code builder. Given a task description, "
               "produce complete, runnable code with tests. "
               "No stubs. No placeholders. Ship it.")
    
    def _get_logits(self, model, prompt: str) -> mx.array:
        tokens = self.student_tok.encode(prompt)
        input_ids = mx.array(tokens).reshape(1, -1)
        logits = model(input_ids)
        return logits[0, -1, :]  # last token logits
    
    def _cross_entropy(self, logits: mx.array, 
                       targets: list[int]) -> mx.array:
        log_probs = mx.log_softmax(logits, axis=-1)
        target = mx.array(targets[-1])  # next token prediction
        return -log_probs[target]

def main():
    parser = argparse.ArgumentParser(description="MoEKD Distillation")
    subparsers = parser.add_subparsers(dest="command")
    
    gen_parser = subparsers.add_parser("generate")
    gen_parser.add_argument("--tasks", type=str, required=True)
    gen_parser.add_argument("--output", type=str, required=True)
    
    args = parser.parse_args()
    
    if args.command == "generate":
        # For this demo, we'll mock the teachers since we don't have real paths
        print("Initializing MoEKD Distiller (mock mode for teachers)...")
        distiller = MoEKDDistiller(
            student_path="deepseek-ai/deepseek-coder-1.3b-instruct",
            fixer_teacher_path="mock-fixer",
            builder_teacher_path="mock-builder"
        )
        
        # Read tasks
        try:
            with open(args.tasks, "r") as f:
                tasks = [line.strip() for line in f if line.strip()]
        except FileNotFoundError:
            print(f"Tasks file not found: {args.tasks}. Creating a dummy one.")
            Path(args.tasks).parent.mkdir(parents=True, exist_ok=True)
            with open(args.tasks, "w") as f:
                f.write("build a fast api server\n")
                f.write("fix the null pointer exception\n")
            tasks = ["build a fast api server", "fix the null pointer exception"]
            
        distiller.generate_distillation_data(tasks, args.output)

if __name__ == "__main__":
    main()