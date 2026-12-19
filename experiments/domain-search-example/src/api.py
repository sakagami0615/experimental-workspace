import hmac

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from pipeline import AnswerResponse, answer_question
from settings import load_api_key, load_settings

app = FastAPI(title="Domain Search Service")


class AnswerRequest(BaseModel):
    """Request body for answering a question."""

    question: str = Field(min_length=1)


def verify_api_key(authorization: str | None = Header(default=None)) -> None:
    """Enforce Bearer token authentication when SEARCH_SERVICE_API_KEY is configured."""
    expected_key = load_api_key()
    if not expected_key:
        return

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    provided_key = authorization.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(provided_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )


@app.get("/health")
async def health() -> dict[str, str]:
    """Return service health."""
    return {"status": "ok"}


@app.post("/answer", dependencies=[Depends(verify_api_key)])
async def answer(request: AnswerRequest) -> AnswerResponse:
    """Answer a question using configured web sources."""
    return await answer_question(request.question, load_settings())
