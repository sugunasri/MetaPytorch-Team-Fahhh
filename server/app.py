"""FastAPI application for the PR Review Environment."""
try:
    from openenv.core.env_server.http_server import create_app
except Exception as e:
    raise ImportError("openenv is required. Install with: pip install openenv-core[core]") from e

try:
    from ..models import PRReviewAction, PRReviewObservation
    from .pr_review_env_environment import PRReviewEnvironment
except (ImportError, ModuleNotFoundError):
    from models import PRReviewAction, PRReviewObservation
    from server.pr_review_env_environment import PRReviewEnvironment

app = create_app(
    PRReviewEnvironment,
    PRReviewAction,
    PRReviewObservation,
    env_name="pr_review_env",
    max_concurrent_envs=1,
)


def main(host: str = "0.0.0.0", port: int = 8000):
    import uvicorn
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
