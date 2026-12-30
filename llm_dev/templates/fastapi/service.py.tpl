"""Local retrieval with optional, bounded Ollama generation."""

import re
import threading
from collections import deque
from pathlib import Path
from time import monotonic

import httpx

PUBLIC = (
    ("hours", ("운영 시간", "운영시간", "개관"), "평일 운영 시간은 09:00부터 18:00까지입니다."),
    ("loans", ("대출", "빌리"), "1인당 최대 5권을 14일 동안 대출할 수 있습니다."),
    ("returns", ("반납", "돌려"), "휴관일에는 정문 옆 무인 반납함을 이용하세요."),
)
NO_EVIDENCE = "자료에서 확인할 수 없습니다."
PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "answer.md"
PII = re.compile(
    r"[\w.+-]{1,64}@[\w.-]+\.[A-Za-z]{2,}|01[016789][- ]?\d{3,4}[- ]?\d{4}|\d{6}-?[1-8]\d{6}"
)


def mask_pii(text: str) -> str:
    """Example patterns only. Add domain-specific filters before using real data."""
    return PII.sub("[가림]", text)


class RateLimiter:
    def __init__(self, limit: int = 60):
        self.limit = limit
        self.calls = deque()
        self.lock = threading.Lock()

    def allow(self) -> bool:
        with self.lock:
            now = monotonic()
            while self.calls and self.calls[0] <= now - 60:
                self.calls.popleft()
            if len(self.calls) >= self.limit:
                return False
            self.calls.append(now)
            return True


async def generate(model: str, question: str, context: str) -> dict:
    prompt = PROMPT.read_text(encoding="utf-8").format(context=context, question=question)
    async with httpx.AsyncClient(timeout=8.0, trust_env=False) as client:
        result = await client.post(
            "http://127.0.0.1:11434/api/generate",
            json={
                "model": model, "prompt": prompt, "stream": False, "think": False,
                "options": {"temperature": 0, "num_predict": 160},
            },
        )
        result.raise_for_status()
        body = result.json()
        answer = body["response"]
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Empty response")
        payload = {"answer": mask_pii(answer.strip()), "mode": "ollama"}
        usage = [body.get("prompt_eval_count"), body.get("eval_count")]
        if all(type(n) is int and n >= 0 for n in usage):
            payload["tokens"] = sum(usage)
        return payload


async def answer(question: str, model: str = "") -> dict:
    query = mask_pii(question)
    # Only public snippets enter this collection. Filter by server-side permissions first.
    for source, keywords, passage in PUBLIC:
        if not any(word in query for word in keywords):
            continue
        if model:
            try:
                generated = await generate(model, query, passage)
                return {**generated, "sources": [source]}
            except (httpx.HTTPError, ValueError, TypeError, KeyError, OSError):
                return {"answer": passage, "sources": [source], "mode": "fallback"}
        return {"answer": passage, "sources": [source], "mode": "retrieval"}
    return {"answer": NO_EVIDENCE, "sources": [], "mode": "no_evidence"}
