"""FastAPI application for the PR Review Environment."""
try:
    from openenv.core.env_server.http_server import create_app
except Exception as e:
    raise ImportError("openenv is required. Install with: pip install openenv-core[core]") from e

import sys
import os

# Ensure the project root and server dir are on sys.path for all launch modes
_this_dir = os.path.dirname(os.path.abspath(__file__))
_project_root = os.path.dirname(_this_dir)
for _p in (_project_root, _this_dir):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from ..models import PRReviewAction, PRReviewObservation
    from .pr_review_env_environment import PRReviewEnvironment
except (ImportError, ModuleNotFoundError):
    from models import PRReviewAction, PRReviewObservation
    from pr_review_env_environment import PRReviewEnvironment

app = create_app(
    PRReviewEnvironment,
    PRReviewAction,
    PRReviewObservation,
    env_name="pr_review_env",
    max_concurrent_envs=1,
)


@app.get("/")
def root():
    return {
        "name": "PR Review Environment",
        "version": "0.1.0",
        "endpoints": ["/reset", "/step", "/state", "/health"],
        "tasks": ["easy_001", "medium_001", "hard_001", "very_hard_001", "extreme_001"],
    }


def main(host: str = "0.0.0.0", port: int = 8000):
    import uvicorn
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
