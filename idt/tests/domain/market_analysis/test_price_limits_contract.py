"""ma-regime-price-limits Analysis G-1 — 판정 경로는 price_limits 로만 값을 읽는다.

`setting.min_rr`·`setting.max_stop_pct` 를 직접 읽으면 체제별 덮어쓰기를 건너뛴다.
허용: 결정 지점(setting.py)·설정 검증·저장소·API 매핑,
PriceLimits 값(limits·base·lim·price_limits(..)).
"""

import re
from pathlib import Path

_SRC = Path(__file__).resolve().parents[3] / "src"
_ATTR = re.compile(r"([\w\)\]]+)\.(min_rr|max_stop_pct)\b")
_ALLOWED_FILES = {
    "domain/market_analysis/setting.py",
    "domain/market_analysis/setting_validation.py",
    "infrastructure/market_analysis/repositories.py",
    "api/routes/market_analysis_router.py",
}
_ALLOWED_RECEIVERS = {"limits", "base", "lim", ")"}


def test_g1_price_values_are_read_only_through_price_limits():
    offenders = []
    for path in _SRC.rglob("*.py"):
        rel = path.relative_to(_SRC).as_posix()
        if rel in _ALLOWED_FILES:
            continue
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for receiver, attr in _ATTR.findall(line):
                last = ")" if receiver.endswith(")") else receiver
                if last not in _ALLOWED_RECEIVERS:
                    offenders.append(f"{rel}:{no} {receiver}.{attr}")
    assert offenders == []
