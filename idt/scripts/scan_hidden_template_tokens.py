"""서식 영역(style·script·noscript·template)에 슬롯 토큰이 든 저장 양식을 찾는다.

Design Ref: extractor-tokenize-style-skip §2.1·§8.5 — 판정은 도메인
HiddenBlockPolicy 하나를 공유한다(저장 검증·채움과 같은 규칙).

이 양식들은 채울 때 해당 칸이 본문에 반영되지 않는다(채움 단계에서 CSS 손상은
막지만 본문 값은 비어 있음). 목록을 양식 소유자에게 전달해 다시 확정하게 한다.

실행 (idt/ 에서):
    python -m scripts.scan_hidden_template_tokens
    python -m scripts.scan_hidden_template_tokens --json

주의: 읽기 전용이다(DB 변경 없음). 예시값 원문은 출력하지 않는다.
"""
import argparse
import asyncio
import json
import sys
from dataclasses import asdict, dataclass

from sqlalchemy import select
from src.domain.document_extractor.policies import HiddenBlockPolicy
from src.infrastructure.document_extractor.models import DocumentTemplateModel
from src.infrastructure.persistence.database import get_session_factory


@dataclass(frozen=True)
class AffectedTemplate:
    template_id: str
    agent_id: str
    name: str
    status: str
    hidden_keys: list[str]


def find_affected(rows) -> list[AffectedTemplate]:
    """(id, agent_id, name, status, html_skeleton) 행 → 영향 양식 목록 (순수 함수)."""
    affected: list[AffectedTemplate] = []
    for template_id, agent_id, name, status, skeleton in rows:
        keys = HiddenBlockPolicy.hidden_tokens(skeleton or "")
        if keys:
            affected.append(
                AffectedTemplate(template_id, agent_id, name, status, keys)
            )
    return affected


async def _load_rows() -> list[tuple]:
    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(
            select(
                DocumentTemplateModel.id,
                DocumentTemplateModel.agent_id,
                DocumentTemplateModel.name,
                DocumentTemplateModel.status,
                DocumentTemplateModel.html_skeleton,
            )
        )
        return [tuple(r) for r in result.all()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="JSON 으로 출력")
    args = parser.parse_args()

    rows = asyncio.run(_load_rows())
    affected = find_affected(rows)
    if args.json:
        print(json.dumps(
            {"total": len(rows), "affected": [asdict(a) for a in affected]},
            ensure_ascii=False, indent=2,
        ))
    else:
        print(f"저장 양식 {len(rows)}건 중 서식 영역 토큰 {len(affected)}건")
        for a in affected:
            print(
                f"- {a.template_id} | agent={a.agent_id} | {a.name} "
                f"| {a.status} | keys={a.hidden_keys}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
