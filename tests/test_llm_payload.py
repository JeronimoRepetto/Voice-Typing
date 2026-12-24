from voice_typing.adapters.llm import WARMUP_MESSAGES, build_payload


def test_payload_carries_ttl_and_disables_thinking() -> None:
    msgs = [{"role": "user", "content": "hola"}]
    body = build_payload("qwen/qwen3-4b-2507", msgs, max_tokens=512, ttl_s=600)
    assert body["model"] == "qwen/qwen3-4b-2507"
    assert body["messages"] == msgs
    assert body["ttl"] == 600  # JIT-loaded model unloads itself after 10 min idle
    assert body["temperature"] == 0
    assert body["max_tokens"] == 512
    assert body["stream"] is False
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


def test_ttl_zero_or_negative_is_omitted() -> None:
    body = build_payload("m", [], max_tokens=1, ttl_s=0)
    assert "ttl" not in body


def test_warmup_messages_are_tiny() -> None:
    assert len(WARMUP_MESSAGES) == 1
    assert len(WARMUP_MESSAGES[0]["content"]) <= 4
