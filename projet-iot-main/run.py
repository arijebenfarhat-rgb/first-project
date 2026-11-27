"""
Point d'entrée unique — lancer depuis la racine du projet :
    python run.py
"""
import sys
from pathlib import Path

# Ajouter backend/ au Python path pour que les imports (config, database, ai…) fonctionnent
sys.path.insert(0, str(Path(__file__).parent / "backend"))

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        reload_dirs=["backend", "frontend"],
    )
