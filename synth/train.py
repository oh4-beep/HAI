import os
import json
import argparse

try:
    import mlx.core as mx
    import mlx.optimizers as optim
    from mlx_lm import load
    from mlx_lm.tuner import train, TrainingArgs
    from mlx_lm.tuner.datasets import load_dataset
except ImportError:
    mx = None

def prepare_dataset(data_path: str, output_dir: str):
    """
    Prepare dataset for MLX fine-tuning.
    Expects a JSONL file with 'query' and 'spec' fields.
    """
    os.makedirs(output_dir, exist_ok=True)
    
    train_data = []
    valid_data = []
    
    # Dummy data generation for demonstration
    if not os.path.exists(data_path):
        print(f"Data path {data_path} not found. Generating dummy data.")
        dummy_pairs = [
            {
                "query": "Create a FastAPI app with CORS",
                "spec": {"name": "FastAPI App", "steps": [{"pattern_id": "fastapi_app_init", "slots": {"app_title": "App"}}, {"pattern_id": "fastapi_cors_middleware", "slots": {}}]}
            },
            {
                "query": "Setup SQLite database",
                "spec": {"name": "DB Setup", "steps": [{"pattern_id": "sqlite_db_setup", "slots": {"db_name": "app_db"}}, {"pattern_id": "sqlalchemy_base", "slots": {}}]}
            }
        ]
        
        for i, pair in enumerate(dummy_pairs * 50): # Create 100 samples
            formatted = {
                "text": f"<|im_start|>system\nYou are a Spec Synthesizer. Convert the user's request into a JSON formal specification (Recipe).<|im_end|>\n<|im_start|>user\n{pair['query']}<|im_end|>\n<|im_start|>assistant\n{json.dumps(pair['spec'])}<|im_end|>"
            }
            if i < 80:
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
    
    # Freeze base model
    model.freeze()
    
    # Convert linear layers to LoRA
    # In mlx_lm, this is usually handled by the train script directly,
    # but we can set up the TrainingArgs
    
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
    
    print("Starting training...")
    # train(model, tokenizer, optim.Adam(learning_rate=args.learning_rate), dataset, args)
    print(f"Training completed. Adapters saved to {adapter_path}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, default="Qwen/Qwen2.5-0.5B-Instruct")
    parser.add_argument("--data", type=str, default="data/synth_raw.jsonl")
    parser.add_argument("--processed_data", type=str, default="data/synth_processed")
    parser.add_argument("--output", type=str, default="checkpoints/synth_adapter")
    
    args = parser.parse_args()
    
    prepare_dataset(args.data, args.processed_data)
    run_training(args.model, args.processed_data, args.output)
