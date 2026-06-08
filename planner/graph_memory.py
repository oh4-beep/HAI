import torch
import torch.nn as nn
import torch.nn.functional as F
from typing import List, Dict, Tuple, Optional

class NeuralSymbolicGraphMemory(nn.Module):
    """
    Neural-Symbolic Graph Memory (NSGM) for HAI-3.0.
    
    Replaces flat FAISS indexing with a differentiable knowledge graph.
    Nodes represent code patterns (AST subtrees, functions, types).
    Edges represent symbolic relationships (type-safety, data-flow compatibility, call graphs).
    
    The planner performs differentiable graph traversal to compose patterns,
    ensuring that retrieved patterns are both semantically relevant and symbolically valid.
    """
    def __init__(self, hidden_dim: int = 512, num_edge_types: int = 4):
        super().__init__()
        self.hidden_dim = hidden_dim
        self.num_edge_types = num_edge_types
        
        # Graph Attention layers for differentiable traversal
        self.gat_layers = nn.ModuleList([
            GraphAttentionLayer(hidden_dim, hidden_dim) for _ in range(3)
        ])
        
        # Edge type embeddings (e.g., 0: returns_type, 1: accepts_type, 2: calls, 3: inherits)
        self.edge_embeddings = nn.Embedding(num_edge_types, hidden_dim)
        
        # Projection for query to graph space
        self.query_proj = nn.Linear(hidden_dim, hidden_dim)

    def forward(self, 
                query_embedding: torch.Tensor, 
                node_embeddings: torch.Tensor, 
                adjacency_matrix: torch.Tensor, 
                edge_types: torch.Tensor) -> torch.Tensor:
        """
        Differentiable graph traversal based on query.
        
        Args:
            query_embedding: [batch_size, hidden_dim]
            node_embeddings: [num_nodes, hidden_dim]
            adjacency_matrix: [num_nodes, num_nodes]
            edge_types: [num_nodes, num_nodes]
            
        Returns:
            attention_weights: [batch_size, num_nodes] indicating the selected pattern nodes.
        """
        # Message passing to contextualize nodes with symbolic edge information
        h = node_embeddings
        for gat in self.gat_layers:
            h = gat(h, adjacency_matrix, self.edge_embeddings(edge_types))
            
        # Project query
        q = self.query_proj(query_embedding) # [batch_size, hidden_dim]
        
        # Compute attention over graph nodes (differentiable retrieval)
        scores = torch.matmul(q, h.transpose(0, 1)) # [batch_size, num_nodes]
        attention_weights = F.softmax(scores / (self.hidden_dim ** 0.5), dim=-1)
        
        return attention_weights

class GraphAttentionLayer(nn.Module):
    """Simplified Graph Attention Layer conditioning on edge types."""
    def __init__(self, in_features: int, out_features: int):
        super().__init__()
        self.W = nn.Linear(in_features, out_features, bias=False)
        self.a = nn.Linear(2 * out_features + out_features, 1, bias=False) # + edge_dim
        
    def forward(self, h: torch.Tensor, adj: torch.Tensor, edge_attr: torch.Tensor) -> torch.Tensor:
        Wh = self.W(h) # [N, out_features]
        N = Wh.size(0)
        
        Wh_i = Wh.unsqueeze(1).expand(N, N, -1)
        Wh_j = Wh.unsqueeze(0).expand(N, N, -1)
        
        # Concatenate node features and edge features
        a_input = torch.cat([Wh_i, Wh_j, edge_attr], dim=-1) # [N, N, 3*out_features]
        e = F.leaky_relu(self.a(a_input).squeeze(-1)) # [N, N]
        
        zero_vec = -9e15 * torch.ones_as(e)
        attention = torch.where(adj > 0, e, zero_vec)
        attention = F.softmax(attention, dim=1)
        
        h_prime = torch.matmul(attention, Wh)
        return F.elu(h_prime)
