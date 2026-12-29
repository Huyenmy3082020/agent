import json

import httpx
import openai
import pytest

from app.services import answer
from app.services.answer import AnswerError, Passage

PASSAGES = [Passage("a.pdf", "Nghỉ phép 12 ngày."), Passage("b.pdf", "Lương trả ngày 5.")]


def fake_openai(monkeypatch: pytest.MonkeyPatch, status: int, body: dict) -> list[dict]:
    """Use the real SDK against a fake HTTP server; returns the requests it receives."""
    requests: list[dict] = []

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(status, json=body)

    client = openai.AsyncOpenAI(
        api_key="test",
        max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle)),
    )
    monkeypatch.setattr(answer, "get_client", lambda: client)
    return requests


def response(text: str | None, status: str = "completed") -> dict:
    content = [{"type": "output_text", "text": text, "annotations": []}] if text else []
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 0,
        "model": "gpt-6-luna",
        "status": status,
        "output": [
            {
                "id": "m",
                "type": "message",
                "role": "assistant",
                "status": status,
                "content": content,
            }
        ],
        "usage": {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
    }


async def test_answer_with_citations(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = fake_openai(monkeypatch, 200, response("Bạn được nghỉ 12 ngày [1]."))

    result = await answer.answer_question("Nghỉ mấy ngày?", PASSAGES)

    assert result.text == "Bạn được nghỉ 12 ngày [1]."
    assert result.cited == {0}
    assert (result.input_tokens, result.output_tokens) == (100, 20)
    assert requests[0]["store"] is False
    assert "[2] b.pdf" in requests[0]["input"]
    assert requests[0]["input"].endswith("Question: Nghỉ mấy ngày?")


async def test_cut_off_answer_is_marked(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_openai(monkeypatch, 200, response("Bạn được", status="incomplete"))

    result = await answer.answer_question("?", PASSAGES)

    assert "bị cắt" in result.text


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (401, {"error": {"message": "bad key"}}, "API key không hợp lệ"),
        (404, {"error": {"message": "no model"}}, "OPENAI_MODEL"),
        (429, {"error": {"message": "x", "code": "insufficient_quota"}}, "hết tiền"),
        (429, {"error": {"message": "x", "code": "rate_limit_exceeded"}}, "vượt giới hạn"),
        (200, response(None), "không trả lời"),
    ],
)
async def test_failures_are_explained(
    monkeypatch: pytest.MonkeyPatch, status: int, body: dict, message: str
) -> None:
    fake_openai(monkeypatch, status, body)

    with pytest.raises(AnswerError, match=message):
        await answer.answer_question("?", PASSAGES)


def test_unknown_citation_numbers_are_ignored() -> None:
    assert answer.find_citations("A [1, 2]. B [9]. C [0].", passage_count=2) == {0, 1}
