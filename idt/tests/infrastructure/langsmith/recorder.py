"""LangSmith 전송을 가로채 run 트리를 검사하는 테스트 도구 (네트워크 없음)."""
import asyncio
import gc
from dataclasses import dataclass, field

import langsmith
import pytest
from langchain_core.tracers.langchain import wait_for_all_tracers

DUMMY_KEY = "lsv2_dummy_key_for_test"


@dataclass
class RunRecorder:
    created: list[dict] = field(default_factory=list)
    updated: list[tuple[str, dict]] = field(default_factory=list)

    def names(self) -> list[str]:
        wait_for_all_tracers()
        return [r["name"] for r in self.created]

    def run(self, name: str) -> dict:
        names = self.names()
        found = [r for r in self.created if r["name"] == name]
        assert len(found) == 1, f"{name}: {len(found)}건 ({names})"
        return found[0]

    def root(self) -> dict:
        self.names()
        roots = [r for r in self.created if r.get("parent_run_id") is None]
        assert len(roots) == 1, [r["name"] for r in roots]
        return roots[0]

    def children(self, parent: dict) -> list[dict]:
        self.names()
        return [
            r for r in self.created
            if str(r.get("parent_run_id")) == str(parent["id"])
        ]

    def final(self, run: dict) -> dict:
        """종료 갱신 내용. run 이 열린 채면 실패한다."""
        self.names()
        updates = [kw for rid, kw in self.updated if rid == str(run["id"])]
        assert updates and updates[-1].get("end_time"), f"열린 run: {run['name']}"
        return updates[-1]

    def payload(self) -> str:
        """전송 내용 전체 문자열 — 새면 안 되는 문구를 찾을 때 쓴다."""
        self.names()
        return repr(self.created) + repr(self.updated)

    @staticmethod
    def metadata(run: dict) -> dict:
        return (run.get("extra") or {}).get("metadata") or {}


def install(monkeypatch: pytest.MonkeyPatch) -> RunRecorder:
    recorder = RunRecorder()
    monkeypatch.setenv("LANGCHAIN_API_KEY", DUMMY_KEY)
    monkeypatch.setattr(
        langsmith.Client, "create_run",
        lambda self, **kw: recorder.created.append(kw),
    )
    monkeypatch.setattr(
        langsmith.Client, "update_run",
        lambda self, run_id, **kw: recorder.updated.append((str(run_id), kw)),
    )
    return recorder


async def settle() -> None:
    """참조가 끊긴 async generator 의 종료 처리가 끝나길 기다린다."""
    gc.collect()
    for _ in range(5):
        await asyncio.sleep(0.01)
