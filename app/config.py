import os 
from pathlib import Path 

from dotenv import load_dotenv


REPO_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(REPO_ROOT / ".env")
SQL_DIR = REPO_ROOT / "sql"


DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT")  
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_SSLMODE = os.getenv("DB_SSLMODE") or None
JWT_SECRET = os.getenv("JWT_SECRET")

if DB_SSLMODE is not None and DB_SSLMODE not in {
    "disable",
    "allow",
    "prefer",
    "require",
    "verify-ca",
    "verify-full",
}:
    raise RuntimeError(
        "DB_SSLMODE must be one of: disable, allow, prefer, require, verify-ca, verify-full"
    )

required = ["DB_HOST", "DB_PORT","DB_NAME","DB_USER","DB_PASSWORD", "JWT_SECRET"]

for name in required:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} is not set")

if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET must be at least 32 characters")