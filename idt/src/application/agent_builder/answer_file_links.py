"""이번 턴 파일 다운로드 링크를 최종 답변에 결정적으로 남긴다.

answer-download-link-guard Design §3.1 (C안):
- 파일 생성 워커(엑셀·문서 생성·양식 합성·발표)는 결과를 본문 글자
  `[이름](/api/v1/document-extractor/files/{id})` 로만 낸다. final_answer LLM 이
  이 줄을 빼면 사용자는 새 파일을 받을 수 없다(같은 파일명 재생성 시 실측).
- 이번 턴 = 마지막 user 메시지 이후 메시지 (이전 턴 답변·재주입 링크 제외).
- 이미지 마크다운(`![…](…)`)은 append_generated_images 가 맡으므로 추출하지 않는다.
LLM 호출 없는 순수 함수만 둔다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from src.application.agent_builder.message_content import message_text
from src.application.image_generation.answer_links import FILES_PATH_PREFIX

_USER_ROLES = ("user", "human")
_LINK_RE = re.compile(
    r"(?<!!)\[([^\]\n]+)\]\(" + re.escape(FILES_PATH_PREFIX) + r"([^)\s]+)\)"
)


@dataclass(frozen=True)
class FileLink:
    name: str
    file_id: str

    def markdown(self) -> str:
        return f"다운로드: [{self.name}]({FILES_PATH_PREFIX}{self.file_id})"


def extract_file_links(text: str) -> list[FileLink]:
    """본문의 파일 링크 — 같은 id 는 첫 번째만, 출현 순서 유지."""
    seen: set[str] = set()
    links: list[FileLink] = []
    for name, file_id in _LINK_RE.findall(text or ""):
        if file_id in seen:
            continue
        seen.add(file_id)
        links.append(FileLink(name, file_id))
    return links


def turn_messages(messages: list | None) -> list:
    """이번 턴 메시지 = 마지막 user 메시지 이후 (user 가 없으면 전체)."""
    start = 0
    for i, msg in enumerate(messages or []):
        if _role(msg) in _USER_ROLES:
            start = i + 1
    return list(messages or [])[start:]


def turn_file_links(messages: list | None) -> list[FileLink]:
    """이번 턴 메시지들의 파일 링크."""
    return extract_file_links(
        "\n".join(message_text(m) for m in turn_messages(messages))
    )


def missing_file_links(answer: str, links: list[FileLink]) -> list[FileLink]:
    """답변에 `{접두}{id}` 경로가 없는 링크 — 덧붙임과 로그가 같은 판정을 쓴다."""
    return [
        link for link in links
        if f"{FILES_PATH_PREFIX}{link.file_id}" not in (answer or "")
    ]


def append_missing_file_links(answer: str, links: list[FileLink]) -> str:
    """답변에 `{접두}{id}` 가 없는 링크만 `다운로드: [이름](경로)` 줄로 끝에 붙인다."""
    missing = missing_file_links(answer, links)
    if not missing:
        return answer
    extra = "\n".join(link.markdown() for link in missing)
    base = (answer or "").rstrip()
    return f"{base}\n\n{extra}" if base else extra


def _role(msg) -> str:
    if isinstance(msg, dict):
        return str(msg.get("role", ""))
    return str(getattr(msg, "type", ""))
