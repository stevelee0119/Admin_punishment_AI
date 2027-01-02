"""설치본 백엔드 실행 점검(운영 프로필). PyInstaller로 만든 실행파일을 직접 띄워 확인한다.

사용: python tests/smoke/packaged_backend.py <백엔드 실행파일> <빈 데이터 폴더>
확인: 표준입력 토큰 → DA_READY, /health, 최초 설정, 번들 초기 자료(법령 원문) 설치, 공개 서식 원본 저장, PC 점검.
가상 비밀번호만 쓴다. 사건 정보는 없다.
"""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path


def busy_waits(data: str) -> int:
    """운영 로그에 적힌 'AI 차례 기다리기 시간 초과' 횟수."""
    try:
        with open(os.path.join(data, "logs", "backend.log"), encoding="utf-8") as f:
            return f.read().count("AI 차례 기다리기 시간 초과")
    except OSError:
        return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows 콘솔(cp1252)에서 한글 출력 오류 방지
    exe, data = sys.argv[1], sys.argv[2]
    tok = secrets.token_urlsafe(48)
    env = {**os.environ, "DA_PROFILE": "production", "DA_DATA_DIR": data}
    p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=os.path.dirname(exe), text=True)
    p.stdin.write(tok + "\n")
    p.stdin.flush()
    t0 = time.time()
    port = None
    while time.time() - t0 < 120:
        line = p.stdout.readline()
        if line.startswith("DA_READY"):
            port = int(line.split()[1])
            break
        if p.poll() is not None:
            print("backend exited:", line, p.stdout.read())
            return 1
    if port is None:
        print("no DA_READY")
        return 1
    print(f"DA_READY in {time.time() - t0:.1f}s")
    sess = {}

    def call(method, path, body=None, idem=False):
        h = {"X-DA-Token": tok, "Content-Type": "application/json"}
        if sess.get("s"):
            h["X-DA-Session"] = sess["s"]
        if idem:
            h["Idempotency-Key"] = str(uuid.uuid4())
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers=h,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=int(os.environ.get('SMOKE_TIMEOUT', '120'))) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    try:
        assert call("GET", "/health")[0] == 200
        st, r = call("POST", "/v1/auth/setup", {"password": "가상 설치본 점검용 공용 비밀번호"})
        assert st == 201, r
        sess["s"] = r["data"]["session"]
        st, r = call("GET", "/v1/knowledge/documents")
        docs = r["data"]
        print("bundled documents:", len(docs))
        assert st == 200 and len(docs) >= 5, r
        st, r = call("GET", "/v1/knowledge/search?q=" + urllib.parse.quote("징계위원회"))
        assert st == 200 and r["data"], r
        st, r = call("POST", "/v1/cases", {}, idem=True)
        assert st == 201, r
        cid = r["data"]["id"]
        out = tempfile.mkdtemp()
        st, r = call("POST", "/v1/internal/capabilities", {"kind": "export_dir", "path": out})
        assert st == 200, r
        st, r = call("POST", f"/v1/cases/{cid}/public-forms/" + urllib.parse.quote("ADM_3084:별지1") + "/export", {"capability_id": r["data"]["capability_id"]})
        assert st == 200, r
        print("form exported:", r["data"]["file_name"])
        st, r = call("GET", "/v1/system/check")
        assert st == 200, r
        # 모델은 준비 신호 뒤 뒤 스레드에서 확인·로딩한다(2026-12-12 감사 T2). 끝날 때까지 기다린다(처음 확인값 계산은 몇 분).
        t_load = time.time()
        while "불러오는 중" in (r["data"]["ai"]["reason"] or "") and time.time() - t_load < float(os.environ.get("SMOKE_MODEL_WAIT", "900")):
            time.sleep(2)
            st, r = call("GET", "/v1/system/check")
        print(f"model ready wait: {time.time() - t_load:.1f}s")
        print("system:", json.dumps({i["key"]: i["value"] for i in r["data"]["items"]}), "ai:", r["data"]["ai"]["available"], r["data"]["ai"]["reason"])
        if os.environ.get("DA_MODEL_MANIFEST"):
            assert r["data"]["ai"]["available"] and r["data"]["ai"]["kind"] == "llm", r["data"]["ai"]  # 모델을 지정했으면 반드시 로딩
        if r["data"]["ai"]["available"] and os.environ.get("SMOKE_EXTRACT", "1") == "1":
            t1 = time.time()
            # 규칙이 모든 낱말을 읽은 답은 AI를 부르지 않으므로(2026-12-09) 규칙이 다 읽지 못하는 문장으로 AI 추출을 확인한다
            busy = 0
            while True:
                waits = busy_waits(data)
                st, r = call("POST", f"/v1/cases/{cid}/messages", {"text": "제3보병대대 병장 홍가상인데 평소에는 성실하다는 평을 들었습니다.", "mode": "auto", "step": 1,
                                                                  "guide_item": "s01_subject"}, idem=True)
                assert st == 201, r
                cand = next(m for m in reversed(r["data"]) if m["type"] == "candidate_review")["payload"]
                # 느린 PC에서는 켠 직후의 예열이 모델을 잡고 있어 앱이 기다리기 상한(llm.WAIT_SECONDS) 뒤 규칙 결과를 낸다(설계된 동작).
                # 운영 로그에 그 기록이 새로 생겼을 때만 다시 묻는다 — 다른 까닭의 규칙 결과는 바로 실패다(2027-01-02, CI가 2코어로 줄며 드러남)
                if cand["model_kind"] == "llm" or busy_waits(data) == waits or time.time() - t1 > float(os.environ.get("SMOKE_MODEL_WAIT", "900")):
                    break
                busy += 1
            print(f"busy waits before first AI answer: {busy}")
            assert cand["model_kind"] == "llm" and cand["fields"], cand
            print(f"llm extraction {time.time() - t1:.1f}s:", cand["model_kind"], [(f["path"], f["proposed_value"]) for f in cand["fields"]])
            times = []
            for txt in ("이름은 최가상이고 계급은 이병입니다.", "대상자는 김가상 상병이고 소속은 제12보병대대입니다.", "일병 박가상, 제7포병대대 통신병입니다."):
                cs = call("POST", "/v1/cases", {}, idem=True)[1]["data"]["id"]
                t2 = time.time()
                st, _ = call("POST", f"/v1/cases/{cs}/messages", {"text": txt, "mode": "auto", "step": 1, "guide_item": "s01_subject"}, idem=True)
                assert st == 201
                times.append(time.time() - t2)
            print("llm timings(s):", [round(x, 1) for x in times])
        st, r = call("GET", "/v1/system/check")
        models = {m["key"]: m["available"] for m in r["data"].get("models", [])}
        print("models:", models)
        # 공개키 파일이 설치본에서 빠지면 업데이트가 모두 거절된다(2027-01-02에 찾은 결함) — 저장소의 등록 수와 같아야 한다
        keys = json.loads((Path(__file__).resolve().parents[2] / "packages/content/trusted_keys.json").read_text("utf-8"))["keys"]
        print("update keys:", r["data"]["update_keys"])
        assert r["data"]["update_keys"] == len(keys)
        assert models.get("morph"), r["data"]["models"]  # 형태소 분석기(Kiwi)는 설치본에 함께 묶인다 — 불러오지 못하면 조용히 예전 동작이 되므로 여기서 잡는다
        if os.environ.get("DA_EMBED_MANIFEST"):
            assert models.get("semantic"), r["data"]["models"]  # 의미 검색 모델을 지정했으면 반드시 사용
        if os.environ.get("DA_RERANK_MANIFEST"):
            assert models.get("rerank"), r["data"]["models"]  # 근거 재정렬 모델을 지정했으면 반드시 사용
        if os.environ.get("SMOKE_EXPLAIN") == "1":
            assert models.get("explain"), r["data"]["models"]  # AI 설명(A.X 4.0 Light, 주 모델과 같은 인스턴스)을 반드시 사용
            # 규정 질문 → 근거 인용 답변 → 문장 강조·AI 설명(실제 모델, Windows)
            cs = call("POST", "/v1/cases", {}, idem=True)[1]["data"]
            call("POST", f"/v1/cases/{cs['id']}/dialogue/start", {"step": 1}, idem=True)
            cs = call("GET", f"/v1/cases/{cs['id']}")[1]["data"]
            st, r = call("POST", f"/v1/cases/{cs['id']}/dialogue/messages", {"text": "출석통지서는 언제까지 보내야 하나요?", "step": 1,
                                                                             "expected_revision": cs["revision"]}, idem=True)
            assert st == 201, r
            ans = next(m for m in r["data"] if m["type"] == "answer" and m["payload"].get("status") == "cited")
            t3 = time.time()
            st, r = call("POST", f"/v1/cases/{cs['id']}/messages/{ans['id']}/highlight", {}, idem=True)
            assert st == 200, r
            print(f"highlight {time.time() - t3:.1f}s:", r["data"]["payload"].get("state"))
            # (2026-12-02) AI 설명은 강조 뒤 따로 요청한다
            st, r = call("POST", f"/v1/cases/{cs['id']}/messages/{ans['id']}/explain", {}, idem=True)
            assert st == 200, r
            ex = r["data"]["payload"].get("explanation") or {}
            print(f"explain {time.time() - t3:.1f}s:", ex.get("state"), (ex.get("text") or "")[:120])
            assert ex.get("state") in ("ok", "not_found", "withheld"), ex
        st, r = call("GET", "/v1/settings")
        print("cipher:", r["data"]["cipher_version"], "backups:", [b["kind"] for b in r["data"]["backups"]])
        print("SMOKE OK")
        return 0
    finally:
        p.terminate()


if __name__ == "__main__":
    import urllib.parse  # noqa: F401
    sys.exit(main())
