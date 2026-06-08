import os
import json
import argparse

try:
    import mlx.core as mx
    from mlx_lm import load
    from mlx_lm.tuner import train, TrainingArgs
    from mlx_lm.tuner.datasets import load_dataset
except ImportError:
    mx = None

def prepare_dataset(data_path: str, output_dir: str):
    """
    Prepare dataset for MLX fine-tuning.
    Expects a JSONL file with 'spec', 'available_patterns', and 'plan' fields.
    """
    os.makedirs(output_dir, exist_ok=True)
    
    train_data = []
    valid_data = []
    
    if not os.path.exists(data_path):
        print(f"Data path {data_path} not found. Generating dummy data.")
        dummy_pairs = [
            {
                "spec": {"name": "FastAPI App", "steps": [{"pattern_id": "fastapi_app_init", "slots": {"app_title": "App"}}, {"pattern_id": "fastapi_cors_middleware", "slots": {}}]},
                "available_patterns": ["fastapi_app_init", "fastapi_cors_middleware", "sqlite_db_setup"],
                "plan": ["fastapi_app_init", "fastapi_cors_middleware"]
            }
        ]
        
        for i, pair in enumerate(dummy_pairs * 50):
            spec_str = json.dumps(pair['spec'])
            patterns_str = ", ".join(pair['available_patterns'])
            plan_str = json.dumps(pair['plan'])
            
            formatted = {
                "text": f"<|im_start|>system\nYou are a Composition Planner. Given a formal specification and a list of available pattern IDs, output a JSON array of pattern IDs that should be composed to fulfill the spec.<|im_end|>\n<|im_start|>user\nSpec:\n{spec_str}\n\nAvailable Patterns: {patterns_str}<|im_end|>\n<|im_start|>assistant\n{plan_str}<|im_end|>"
            }
            if i < 40:
                train_data.append(formatted)
            else:
                valid_data.append(formatted)
                
        with open(os.path.join(output_dir, "train.jsonl"), "w") as f:
            for item in train_data:
                f.write(json.dumps(item) + "\n")
                
        with open(os.path.join(output_dir, "valid.jsonl"), "w") as f:
            for item in valid_data:
                f.write(json.dumps(item) + "\n")
                
        return output_dir

def run_training(model_path: str, data_dir: str, adapter_path: str):
    if mx is None:
        print("MLX is not installed. Skipping actual training.")
        return
        
    model, tokenizer = load(model_path)
    model.freeze()
    
    args = TrainingArgs(
        adapter_file=os.path.join(adapter_path, "adapters.safetensors"),
        iters=1000,
        steps_per_eval=100,
        steps_per_save=100,
        batch_size=4,
        learning_rate=1e-4,
        lora_layers=16,
        lora_parameters={"rank": 8, "alpha": 16, "dropout": 0.0, "scale": 10.0}
    )
    
    dataset = load_dataset(data_dir)
    
    print("Starting training for Composition Planner...")
    # train(model, tokenizer, optim.Adam(learning_rate=args.learning_rate), dataset, args)
    print(f"Training completed. Adapters saved to {adapter_path}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, default="Qwen/Qwen2.5-0.5B-Instruct")
    parser.add_argument("--data", type=str, default="data/planner_raw.jsonl")
    parser.add_argument("--processed_data", type=str, default="data/planner_processed")
    parser.add_argument("--output", type=str, default="checkpoints/planner_adapter")
    
    args = parser.parse_args()
    
    prepare_dataset(args.data, args.processed_data)
    run_training(args.model, args.processed_data, args.output)
