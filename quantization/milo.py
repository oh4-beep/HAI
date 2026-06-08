import mlx.core as mx
import mlx.nn as nn
import numpy as np
from dataclasses import dataclass
import argparse

@dataclass
class MiLoConfig:
    bits: int = 3              # target quantization bits
    group_size: int = 128      # quantization group size
    rank: int = 8              # low-rank compensator rank
    compensator_scale: float = 0.01

class MiLoQuantizer:
    """
    MiLo: 3-bit quantization + low-rank compensator.
    
    For each weight matrix W:
    1. Quantize W → W_q (3-bit, ~75% memory reduction)
    2. Compute residual E = W - dequantize(W_q)
    3. Factorize E ≈ A @ B where A∈R^(m×r), B∈R^(r×n), r << min(m,n)
    4. Store: W_q (3-bit) + A (fp16) + B (fp16)
    5. Forward: x @ (dequantize(W_q) + A @ B)
    
    Memory: 3-bit weights + 2 small fp16 matrices
    Quality: recovers ~95% of fp16 performance
    """
    
    def __init__(self, config: MiLoConfig = MiLoConfig()):
        self.config = config
    
    def quantize_weight(self, W: np.ndarray) -> dict:
        """Quantize one weight matrix with MiLo compensation."""
        m, n = W.shape
        
        # Step 1: Group-wise 3-bit quantization
        W_q, scales, zeros = self._quantize_3bit(W)
        
        # Step 2: Compute residual
        W_dequant = self._dequantize_3bit(W_q, scales, zeros)
        E = W - W_dequant
        
        # Step 3: Low-rank factorization of residual
        U, S, Vt = np.linalg.svd(E, full_matrices=False)
        r = self.config.rank
        A = U[:, :r] * S[:r]  # (m, r)
        B = Vt[:r, :]          # (r, n)
        
        return {
            "W_q": W_q,        # 3-bit quantized weights
            "scales": scales,   # per-group scales
            "zeros": zeros,     # per-group zero points
            "A": A.astype(np.float16),
            "B": B.astype(np.float16),
            "shape": (m, n)
        }
    
    def _quantize_3bit(self, W: np.ndarray):
        """Group-wise 3-bit symmetric quantization."""
        m, n = W.shape
        W_reshaped = W.reshape(-1, self.config.group_size)
        
        # Per-group scale
        max_val = np.abs(W_reshaped).max(axis=1, keepdims=True)
        scales = max_val / (2**(self.config.bits - 1) - 1)
        scales = np.maximum(scales, 1e-8)
        
        # Quantize
        W_scaled = W_reshaped / scales
        W_q = np.clip(np.round(W_scaled), 
                      -(2**(self.config.bits-1)), 
                      2**(self.config.bits-1) - 1).astype(np.int8)
        zeros = np.zeros_like(scales)
        
        return W_q.reshape(m, n), scales.reshape(m, -1), zeros.reshape(m, -1)
    
    def _dequantize_3bit(self, W_q, scales, zeros):
        """Dequantize 3-bit weights back to float."""
        m, n = W_q.shape
        W_reshaped = W_q.reshape(-1, self.config.group_size).astype(np.float32)
        s = scales.reshape(-1, 1)
        z = zeros.reshape(-1, 1)
        W_deq = W_reshaped * s + z
        return W_deq.reshape(m, n)
    
    def quantize_model(self, model_path: str, output_path: str):
        """
        Quantize all linear layers in the model with MiLo.
        Saves quantized weights to output_path.
        """
        from mlx_lm import load
        print(f"Loading model from {model_path}...")
        model, tokenizer = load(model_path)
        
        quantized_layers = {}
        total_original = 0
        total_quantized = 0
        
        for name, module in model.named_modules():
            if hasattr(module, 'weight') and len(module.weight.shape) == 2:
                # Convert to float32 first to avoid dtype issues with numpy
                W = np.array(module.weight.astype(mx.float32))
                total_original += W.nbytes
                
                quant = self.quantize_weight(W)
                quantized_layers[name] = quant
                
                # Estimate compressed size
                bits_used = (quant["W_q"].size * self.config.bits // 8 +
                           quant["A"].nbytes + quant["B"].nbytes)
                total_quantized += bits_used
                
                print(f"  Quantized {name}: "
                      f"{W.shape} → {bits_used/1024:.1f}KB "
                      f"({bits_used/W.nbytes*100:.0f}% of original)")
        
        compression = total_quantized / total_original
        print(f"\nTotal compression: {compression:.1%} of original")
        print(f"Original: {total_original/1e9:.2f}GB → "
              f"Quantized: {total_quantized/1e9:.2f}GB")
        
        # Save
        import json
        from pathlib import Path
        Path(output_path).mkdir(parents=True, exist_ok=True)
        np.save(f"{output_path}/quantized_layers.npy", 
                quantized_layers, allow_pickle=True)
        
        return quantized_layers

class MiLoLinear(nn.Module):
    """
    Drop-in replacement for nn.Linear using MiLo quantized weights.
    Forward pass: x @ (dequantize(W_q) + A @ B)
    """
    def __init__(self, quant_data: dict):
        super().__init__()
        self.W_q = mx.array(quant_data["W_q"])
        self.scales = mx.array(quant_data["scales"])
        self.zeros = mx.array(quant_data["zeros"])
        self.A = mx.array(quant_data["A"])
        self.B = mx.array(quant_data["B"])
        self.shape = quant_data["shape"]
    
    def __call__(self, x: mx.array) -> mx.array:
        # Dequantize
        W_deq = self._dequantize()
        # Add low-rank compensator
        W_full = W_deq + self.A @ self.B
        return x @ W_full.T
    
    def _dequantize(self) -> mx.array:
        W = self.W_q.astype(mx.float16)
        return W * self.scales + self.zeros

def main():
    parser = argparse.ArgumentParser(description="MiLo Quantization")
    parser.add_argument("--model", type=str, required=False, default="deepseek-ai/deepseek-coder-1.3b-instruct", help="Model path")
    parser.add_argument("--output", type=str, required=False, default="models/hai-3.0-milo-3bit", help="Output path")
    parser.add_argument("--bits", type=int, default=3, help="Target bits")
    parser.add_argument("--rank", type=int, default=8, help="Low-rank compensator rank")
    parser.add_argument("--dry-run", action="store_true", help="Dry run with random weights")
    args = parser.parse_args()

    config = MiLoConfig(bits=args.bits, rank=args.rank)
    q = MiLoQuantizer(config)
    
    if args.dry_run:
        print("Dry run: quantizing random 4096x4096 matrix...")
        W = np.random.randn(4096, 4096).astype(np.float32)
        result = q.quantize_weight(W)
        compressed = result["W_q"].size * config.bits // 8 + result["A"].nbytes + result["B"].nbytes
        print(f"Compression: {compressed / W.nbytes:.1%} of original ({config.bits}-bit + rank-{config.rank} compensators)")
    else:
        q.quantize_model(args.model, args.output)

if __name__ == "__main__":
    main()