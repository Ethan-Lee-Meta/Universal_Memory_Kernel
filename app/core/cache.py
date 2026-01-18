"""
LRU Cache utilities for UMK.
Provides caching for frequently accessed data.
"""
from __future__ import annotations
import hashlib
import json
import time
from collections import OrderedDict
from dataclasses import dataclass
from functools import wraps
from threading import RLock
from typing import Any, Callable, Dict, Optional, TypeVar, Generic

T = TypeVar('T')


@dataclass
class CacheEntry(Generic[T]):
    """A cache entry with value and metadata."""
    value: T
    created_at: float
    expires_at: Optional[float] = None
    hits: int = 0


class LRUCache(Generic[T]):
    """
    Thread-safe LRU cache with TTL support.
    
    Features:
    - Configurable max size
    - Optional TTL (time-to-live)
    - Hit/miss statistics
    - Thread-safe operations
    """
    
    def __init__(self, max_size: int = 1000, ttl_seconds: Optional[float] = None):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self._cache: OrderedDict[str, CacheEntry[T]] = OrderedDict()
        self._lock = RLock()
        self._hits = 0
        self._misses = 0
    
    def get(self, key: str) -> Optional[T]:
        """Get value from cache, or None if not found/expired."""
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                self._misses += 1
                return None
            
            # Check expiration
            if entry.expires_at and time.time() > entry.expires_at:
                del self._cache[key]
                self._misses += 1
                return None
            
            # Move to end (most recently used)
            self._cache.move_to_end(key)
            entry.hits += 1
            self._hits += 1
            return entry.value
    
    def set(self, key: str, value: T, ttl_seconds: Optional[float] = None) -> None:
        """Set a value in the cache."""
        with self._lock:
            now = time.time()
            ttl = ttl_seconds if ttl_seconds is not None else self.ttl_seconds
            expires_at = now + ttl if ttl else None
            
            # Update existing or create new
            if key in self._cache:
                self._cache.move_to_end(key)
                self._cache[key] = CacheEntry(value, now, expires_at)
            else:
                # Evict oldest if at capacity
                while len(self._cache) >= self.max_size:
                    self._cache.popitem(last=False)
                self._cache[key] = CacheEntry(value, now, expires_at)
    
    def delete(self, key: str) -> bool:
        """Delete a key from cache. Returns True if key existed."""
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                return True
            return False
    
    def clear(self) -> None:
        """Clear all entries from cache."""
        with self._lock:
            self._cache.clear()
    
    def stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        with self._lock:
            total = self._hits + self._misses
            hit_rate = (self._hits / total * 100) if total > 0 else 0.0
            return {
                "size": len(self._cache),
                "max_size": self.max_size,
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate_percent": round(hit_rate, 2),
            }


def cache_key(*args, **kwargs) -> str:
    """Generate a cache key from arguments."""
    key_data = json.dumps({"args": args, "kwargs": kwargs}, sort_keys=True, default=str)
    return hashlib.sha256(key_data.encode()).hexdigest()[:32]


def cached(
    cache: LRUCache,
    key_prefix: str = "",
    ttl_seconds: Optional[float] = None
):
    """
    Decorator to cache function results.
    
    Usage:
        _cache = LRUCache(max_size=100, ttl_seconds=300)
        
        @cached(_cache, key_prefix="user")
        def get_user(user_id: str) -> dict:
            ...
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Generate cache key
            key = f"{key_prefix}:{cache_key(*args, **kwargs)}"
            
            # Try cache first
            result = cache.get(key)
            if result is not None:
                return result
            
            # Call function and cache result
            result = func(*args, **kwargs)
            if result is not None:
                cache.set(key, result, ttl_seconds)
            return result
        
        # Attach cache bypass method
        wrapper.cache_clear = lambda: cache.clear()
        wrapper.cache_stats = lambda: cache.stats()
        return wrapper
    return decorator


# Global caches for common use cases
_query_cache: Optional[LRUCache] = None
_policy_cache: Optional[LRUCache] = None


def get_query_cache() -> LRUCache:
    """Get or create the query result cache."""
    global _query_cache
    if _query_cache is None:
        _query_cache = LRUCache(max_size=500, ttl_seconds=60.0)
    return _query_cache


def get_policy_cache() -> LRUCache:
    """Get or create the policy cache."""
    global _policy_cache
    if _policy_cache is None:
        _policy_cache = LRUCache(max_size=100, ttl_seconds=300.0)
    return _policy_cache
