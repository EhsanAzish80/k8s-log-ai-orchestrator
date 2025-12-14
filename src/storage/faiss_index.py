"""FAISS vector store for semantic log search.

Stores log message embeddings for similarity search:
- "Show me logs similar to this error"
- "Find all connection timeout issues"
- Semantic filtering before SQL aggregation
"""
import os
import pickle
from typing import List, Tuple

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

from src.config import settings


class FAISSIndex:
    """Manages FAISS index for log message embeddings."""

    def __init__(self, index_path: str = None, embedding_model: str = None):
        """Initialize FAISS index and embedding model."""
        self.index_path = index_path or settings.faiss_index_path
        self.model_name = embedding_model or settings.embedding_model

        # Load sentence transformer
        self.model = SentenceTransformer(self.model_name)
        self.dimension = self.model.get_sentence_embedding_dimension()

        # Load or create index
        if os.path.exists(self.index_path):
            self.index = faiss.read_index(self.index_path)
        else:
            self.index = faiss.IndexFlatL2(self.dimension)

        # Metadata storage (maps vector ID -> log ID)
        self.metadata_path = self.index_path.replace(".faiss", "_metadata.pkl")
        if os.path.exists(self.metadata_path):
            with open(self.metadata_path, "rb") as f:
                self.id_map = pickle.load(f)
        else:
            self.id_map = {}

    def add_embeddings(self, texts: List[str], log_ids: List[int]):
        """
        Generate embeddings for texts and add to index.

        Args:
            texts: Log messages to embed
            log_ids: Corresponding DuckDB log IDs
        """
        if not texts:
            return

        # Generate embeddings
        embeddings = self.model.encode(texts, convert_to_numpy=True)

        # Add to FAISS index
        start_id = self.index.ntotal
        self.index.add(embeddings.astype("float32"))

        # Store metadata mapping
        for i, log_id in enumerate(log_ids):
            self.id_map[start_id + i] = log_id

        self.save()

    def search(self, query: str, k: int = 10) -> List[Tuple[int, float]]:
        """
        Search for similar log messages.

        Returns:
            List of (log_id, similarity_score) tuples
        """
        # Encode query
        query_embedding = self.model.encode([query], convert_to_numpy=True)

        # Search FAISS
        distances, indices = self.index.search(query_embedding.astype("float32"), k)

        # Map back to log IDs
        results = []
        for idx, dist in zip(indices[0], distances[0]):
            if idx in self.id_map:
                results.append((self.id_map[idx], float(dist)))

        return results

    def save(self):
        """Persist index and metadata to disk."""
        os.makedirs(os.path.dirname(self.index_path), exist_ok=True)

        faiss.write_index(self.index, self.index_path)

        with open(self.metadata_path, "wb") as f:
            pickle.dump(self.id_map, f)

    def close(self):
        """Cleanup resources."""
        self.save()
