import atexit
import os
import subprocess
import sys
import tempfile

# Resolve repository paths relative to frontend/e2e/
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend")

# Create an isolated temporary SQLite database outside the project tree
TEMP_DB_PATH = os.path.join(tempfile.gettempdir(), f"smartstock_e2e_{os.getpid()}.db")
TEMP_DB_URI = f"sqlite:///{TEMP_DB_PATH.replace(os.sep, '/')}"


def _cleanup_temp_db() -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = f"{TEMP_DB_PATH}{suffix}"
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass


atexit.register(_cleanup_temp_db)
_cleanup_temp_db()

# Set environment BEFORE importing any SmartStock backend modules
os.environ["DATABASE_URL"] = TEMP_DB_URI
os.environ["ENVIRONMENT"] = "development"
os.environ["SECRET_KEY"] = "e2e-test-secret-key-not-for-production-0123456789"
os.environ["CORS_ORIGINS"] = "http://127.0.0.1:4173,http://localhost:4173"
os.environ["AI_ENABLE_BACKGROUND_MONITOR"] = "false"


def main() -> None:
    os.chdir(BACKEND_DIR)
    if BACKEND_DIR not in sys.path:
        sys.path.insert(0, BACKEND_DIR)

    # Apply Alembic migrations (000 -> head) cleanly onto the temporary SQLite DB
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=os.environ.copy(),
        check=True,
    )

    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8199, log_level="warning")


if __name__ == "__main__":
    main()
