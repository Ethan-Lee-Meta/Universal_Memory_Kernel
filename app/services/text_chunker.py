from __future__ import annotations
import hashlib
from dataclasses import dataclass
from typing import List

@dataclass
class Chunk:
    ordinal: int
    char_start: int
    char_end: int
    text: str
    content_hash: str
    token_estimate: int

def chunk_text(text: str, max_chars: int = 2400, overlap_chars: int = 200) -> List[Chunk]:
    chunks = []
    if not text:
        return chunks
    
    pos = 0
    ordinal = 0
    while pos < len(text):
        end = min(pos + max_chars, len(text))
        chunk_text = text[pos:end]
        
        h = hashlib.sha256(chunk_text.encode("utf-8")).hexdigest()
        # Step-2 simple estimate
        tokens = len(chunk_text) // 4 
        
        chunks.append(Chunk(
            ordinal=ordinal,
            char_start=pos,
            char_end=end,
            text=chunk_text,
            content_hash=h,
            token_estimate=max(1, tokens)
        ))
        
        ordinal += 1
        if end >= len(text):
            break
        # move forward by max_chars - overlap
        pos += (max_chars - overlap_chars)
        
    return chunks
