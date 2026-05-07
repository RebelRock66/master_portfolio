"""Shared configuration — paths can be overridden at runtime by the CLI."""
from pathlib import Path

VAULT_DIR: Path = Path("vault")
DB_PATH: Path = Path("brain.db")
