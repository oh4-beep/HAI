from mlx_lm import load
print("Downloading Qwen2.5-Coder-1.5B-Instruct in MLX format...")
model, tokenizer = load("mlx-community/Qwen2.5-Coder-1.5B-Instruct-4bit")
print("Model loaded. Testing generation...")
from mlx_lm import generate
result = generate(model, tokenizer, prompt="def fibonacci(n):", max_tokens=100)
print("Output:", result)
print("REAL INFERENCE WORKING")
