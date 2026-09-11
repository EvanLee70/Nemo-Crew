import pytest

from backend import observation_pack as op


class _Ctx:
    def __init__(self, messages):
        self.messages = messages


def _tool_message(content: str, *, name: str = "shell_exec", tool_call_id: str = "call-1") -> dict:
    return {"role": "tool", "name": name, "tool_call_id": tool_call_id, "content": content}


def _assistant_message(text: str = "ok") -> dict:
    return {"role": "assistant", "content": text}


@pytest.fixture(autouse=True)
def _reset_store():
    op._store.clear()
    op._store_bytes = 0
    yield
    op._store.clear()
    op._store_bytes = 0


def _extract_observation_id(placeholder: str) -> str:
    for line in placeholder.splitlines():
        if line.startswith("id="):
            return line.split()[0].removeprefix("id=")
    raise AssertionError(f"no id= line in placeholder: {placeholder!r}")


def test_pack_leaves_small_content_untouched():
    messages = [_tool_message("short"), _assistant_message(), _assistant_message()]
    op._pack_large_tool_results(_Ctx(messages))
    assert messages[0]["content"] == "short"


def test_pack_keeps_full_content_for_first_full_sends():
    large = "x" * (op.THRESHOLD_BYTES + 1)
    # 트레일링 assistant 메시지가 FULL_SENDS 미만이면 아직 원문 그대로여야 한다.
    messages = [_tool_message(large), _assistant_message()]
    op._pack_large_tool_results(_Ctx(messages))
    assert messages[0]["content"] == large


def test_pack_replaces_after_full_sends():
    large = "line one\n" + ("padding\n" * 2000) + "line last\n"
    assert len(large.encode("utf-8")) > op.THRESHOLD_BYTES
    messages = [_tool_message(large)] + [_assistant_message() for _ in range(op.FULL_SENDS)]
    op._pack_large_tool_results(_Ctx(messages))
    packed = messages[0]["content"]
    assert packed != large
    assert "축약됨" in packed
    assert "line one" in packed
    assert "line last" in packed


def test_pack_is_idempotent_once_replaced():
    large = "x" * (op.THRESHOLD_BYTES + 1)
    messages = [_tool_message(large)] + [_assistant_message() for _ in range(op.FULL_SENDS)]
    op._pack_large_tool_results(_Ctx(messages))
    first_pass = messages[0]["content"]
    messages.append(_assistant_message())
    op._pack_large_tool_results(_Ctx(messages))
    assert messages[0]["content"] == first_pass


def test_pack_ignores_non_tool_and_non_string_content():
    messages = [
        {"role": "user", "content": "x" * (op.THRESHOLD_BYTES + 1)},
        {"role": "tool", "name": "t", "tool_call_id": "c", "content": ["not", "a", "string"]},
        _assistant_message(),
        _assistant_message(),
    ]
    op._pack_large_tool_results(_Ctx(messages))
    assert messages[0]["content"] == "x" * (op.THRESHOLD_BYTES + 1)
    assert messages[1]["content"] == ["not", "a", "string"]


def test_recall_reconstructs_full_original_via_paging():
    large = "".join(f"line {i}\n" for i in range(2000))
    assert len(large.encode("utf-8")) > op.THRESHOLD_BYTES
    messages = [_tool_message(large)] + [_assistant_message() for _ in range(op.FULL_SENDS)]
    op._pack_large_tool_results(_Ctx(messages))
    observation_id = _extract_observation_id(messages[0]["content"])

    rebuilt = []
    offset = 0
    for _ in range(1000):
        chunk = recall_result = op.recall_observation_tool.run(id=observation_id, offset=offset)
        header, _, body = chunk.partition("\n")
        rebuilt.append(body)
        eof = "eof=True" in header
        next_offset = int(header.split("next_offset=")[1].split()[0])
        if eof:
            break
        offset = next_offset
    assert "".join(rebuilt) == large


def test_recall_unknown_id_returns_error():
    result = op._recall("obs_does_not_exist", 0)
    assert result.startswith("error=")


def test_recall_offset_out_of_range_returns_error():
    op._remember("obs_test", b"hello")
    result = op._recall("obs_test", 999)
    assert result.startswith("error=")


def test_remember_is_thread_safe_under_concurrent_calls():
    import threading

    def _worker(i):
        op._remember(f"obs_{i}", b"x" * 1000)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(50)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert op._store_bytes == sum(len(v) for v in op._store.values())


def test_store_eviction_bounds_total_bytes(monkeypatch):
    monkeypatch.setattr(op, "MAX_STORE_BYTES", 100)
    op._remember("obs_a", b"a" * 60)
    op._remember("obs_b", b"b" * 60)
    assert "obs_a" not in op._store
    assert "obs_b" in op._store
    assert op._store_bytes <= 100
