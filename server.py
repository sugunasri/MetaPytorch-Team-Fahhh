"""FastAPI server exposing the PR Review Environment API."""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from environment.schemas import Action, Observation, StepResult
from environment.env import PRReviewEnv
from tasks.task_definitions import list_tasks

app = FastAPI(title="PR Review Environment", version="1.0.0",
              description="OpenEnv-compliant PR code review environment for AI agents.")
env = PRReviewEnv()


class ResetRequest(BaseModel):
    task_id: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/tasks")
def get_tasks():
    return {"tasks": list_tasks()}


@app.post("/reset", response_model=Observation)
def reset(req: ResetRequest):
    try:
        return env.reset(req.task_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/step", response_model=StepResult)
def step(action: Action):
    try:
        return env.step(action)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/state", response_model=Observation)
def state():
    try:
        return env.state()
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=7860)
