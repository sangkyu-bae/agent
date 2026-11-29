"""POST 응답 직후 목록 GET이 새 항목을 못 보는지(커밋-응답 경합) 실서버(8000)로 확인. cwd = worktree idt."""
import os
import sys
import time

sys.path.insert(0, os.getcwd())
import httpx  # noqa: E402

from src.infrastructure.auth.jwt_adapter import JWTAdapter  # noqa: E402
from src.infrastructure.config.auth_config import AuthConfig  # noqa: E402

H = {"Authorization": "Bearer " + JWTAdapter(AuthConfig()).create_access_token(7, "admin")}
BASE = "http://localhost:8000/api/v1/document-themes"
misses, created = 0, []
with httpx.Client(timeout=30) as c, httpx.Client(timeout=30) as g:
    for i in range(20):
        r = c.post(BASE, headers=H, json={"name": f"[경합확인] {i}"})
        tid = r.json()["id"]
        created.append(tid)
        ids = [t["id"] for t in g.get(BASE, headers=H, params={"scope": "mine"}).json()["themes"]]
        hit_now = tid in ids
        time.sleep(0.3)
        ids2 = [t["id"] for t in c.get(BASE, headers=H, params={"scope": "mine"}).json()["themes"]]
        print(i, "immediate:", hit_now, "after 300ms:", tid in ids2)
        misses += (not hit_now)
    for tid in created:
        c.delete(f"{BASE}/{tid}", headers=H)
print("MISSES", misses, "/ 20")
