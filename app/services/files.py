"""
File system utilities
"""
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Union

def atomic_write_json(path: Union[str, Path], data: Any):
    """Write JSON file atomically using a temporary file."""
    path = Path(path)
    dir_name = path.parent
    dir_name.mkdir(parents=True, exist_ok=True)
    
    # Create temp file in same directory to ensure atomic move works
    with tempfile.NamedTemporaryFile(mode='w', dir=str(dir_name), delete=False, encoding='utf-8') as tf:
        json.dump(data, tf, ensure_ascii=False, indent=2)
        temp_name = tf.name
        
    try:
        os.replace(temp_name, str(path))
    except Exception:
        if os.path.exists(temp_name):
            os.remove(temp_name)
        raise
