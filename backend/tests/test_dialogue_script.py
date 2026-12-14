"""대화 엔진 6: 대본 3차안(docs/superpowers/specs/2026-11-30-대화대본-1-4단계-design.md) 1~4단계 장면을 그대로 진행한다.
가상 사건(제3보병대대 1중대 상병 김가상, 피해자 A, 목격자 B·C). 추출은 고정표(대본의 대상자 문장만), 나머지는 엔진 규칙."""
from __future__ import annotations

from app.dialogue import engine as E
from app.documents import service as S
from app.documents.layout import walk
from tests.conftest import new_case
from tests.test_dialogue_engine import _case, _db, fake_extractor


def _say(api, c, step, text):
    msgs = E.handle(_db(api), _case(api, c), step, text, fake_extractor, None)
    return {"types": [m["type"] for m in msgs], "msgs": msgs,
            "q": next((m["payload"] for m in reversed(msgs) if m["type"] == "question"), None),
            "advice": [m["payload"]["title"] for m in msgs if m["type"] == "advice"],
            "done": next((m["payload"] for m in msgs if m["type"] == "step_done"), None)}


def _advance(api, c):
    cur = _case(api, c)
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    body = {"target_step": cur["current_step"] + 1, "expected_revision": cur["revision"], "evaluation_id": ev["evaluation_id"]}
    if ev["blockers"]:
        body["exception"] = {"result_ids": ev["blockers"], "reason": "대본 시험(가상)"}
    r = api.post(f"/v1/cases/{c['id']}/transitions", body)
    assert r.status_code == 200, r.text


def _text(layout) -> str:
    return "".join(r["text"] for b in walk(layout) if b["type"] == "p" for r in b["runs"])


def test_script_steps_1_to_4(api):
    run_steps_1_to_4(api)


def run_steps_1_to_4(api):
    """대본 1~4단계를 끝까지 진행한 가상 사건(5~10단계 시험의 준비로도 쓴다)."""
    db = _db(api)
    c = new_case(api)
    # ---- 1단계 (대본 §4) ----
    start = E.start_step(db, _case(api, c), 1, None)
    assert start[0]["type"] == "intro" and start[-1]["payload"]["slot"] == "subject"
    assert any(m["type"] == "advice" and "관할 확인" in m["payload"]["title"] for m in start)  # 유의사항은 관련 질문과 함께(⑤ 점검 ④)
    r = _say(api, c, 1, "제3보병대대 1중대 상병 김가상이고 운전병이에요.")
    assert "applied" in r["types"] and r["q"]["slot"] == "service_number"
    r = _say(api, c, 1, "나중에 알려 드릴게요.")
    assert r["q"]["slot"] == "at_act"
    r = _say(api, c, 1, "네, 같아요.")
    assert r["q"]["slot"] == "acts"
    r = _say(api, c, 1, "후임한테 폭언을 했고, 위병 근무 때 근무지를 이탈했어요.")
    assert len(_case(api, c)["acts"]) == 2 and r["q"]["slot"] == "specific" and "바보 멍청이" in r["q"]["text"]
    r = _say(api, c, 1, "“이 새끼야 똑바로 안 해?”라고 소리를 질렀대요.")
    assert r["q"]["slot"] == "target"
    r = _say(api, c, 1, "후임 일병이요. 피해자 A로 할게요.")
    assert r["q"]["slot"] == "when" and "징계시효" in r["advice"]  # 시효 안내는 일시를 물을 때 함께(점검 ④)
    r = _say(api, c, 1, "11월 3일 저녁 9시 반쯤이요.")
    assert r["q"]["text"] == "몇 년도였나요?"
    r = _say(api, c, 1, "2026년이요.")
    assert r["q"]["slot"] == "location" and "징계시효" not in r["advice"]
    r = _say(api, c, 1, "2생활관이요.")
    assert r["q"]["slot"] == "circumstance"
    r = _say(api, c, 1, "점호 준비가 늦었다는 이유로요. 그날 한 번이었어요.")
    assert r["q"]["slot"] == "specific"  # 두 번째 일(근무지 이탈)로 넘어감 — 횟수도 함께 말해 따로 묻지 않음
    r = _say(api, c, 1, "2026년 11월 20일 새벽 2시에 위병소 근무 중에 허락 없이 PX 앞 자판기에 갔다가 2시 30분쯤 돌아왔어요.")
    assert r["q"]["slot"] == "more_acts"  # 일시·장소·행동을 한 번에 말해 더 묻지 않음 → 징계번호 전 '더 반영할 사항'(2026-12-14 사용자 요청)
    r = _say(api, c, 1, "없어요.")
    assert r["q"]["slot"] == "number"
    r = _say(api, c, 1, "아직 없어요.")
    assert r["q"]["slot"] == "notice"
    r = _say(api, c, 1, "없어요.")
    assert r["done"] and any("군번" in m for m in r["done"]["missing"])
    a1, a2 = _case(api, c)["acts"]
    f1, f2 = a1["fields"], a2["fields"]
    assert f1["date_exact"]["value"] == "2026-11-03" and f1["time_text"]["value"] == "21:30" and f1["location"]["value"] == "2생활관"
    assert f1["count_text"]["value"] == "1회" and f1["target"]["value"] == "후임 일병(피해자 A)"
    assert f2["date_exact"]["value"] == "2026-11-20" and f2["time_text"]["value"] == "02:00~02:30" and f2["location"]["value"] == "위병소"
    # 붙임 「징계혐의사실」은 1단계부터 기재례 문장으로 채워진다
    lay = S.layout_for(db, _case(api, c), "D09A", True)["layout"]
    assert "징계혐의자는 2026. 11. 3. 21:30경 2생활관에서 점호 준비가 늦었다는 이유로 피해자 A(후임 일병)에게" in _text(lay)

    # ---- 2단계 (대본 §5) ----
    _advance(api, c)
    E.start_step(db, _case(api, c), 2, None)
    # 의무 조항을 징계건명보다 먼저 정한다(2026-12-05 사용자 결정, 예전에는 4단계)
    r = _say(api, c, 2, "첫 번째는 ‘군인의 지위 및 복무에 관한 기본법 제26조에 따르면 군인은 사적 제재를 하여서는 아니 된다.’, 두 번째는 ‘같은 법 제25조, 제29조에 따르면 군인은 허가 없이 근무지를 이탈하여서는 아니 된다.’로 해 주세요.")
    assert r["q"]["slot"] == "charge"
    r = _say(api, c, 2, "첫 번째는 ①번, 두 번째도 ①번이요.")
    cats = [a["fields"]["charge_category"]["value"] for a in _case(api, c)["acts"]]
    assert cats == ["품위유지의무위반(그 밖의 비행사실)", "근무지이탈금지의무위반"]
    # 조사로 확인할 점·목격자 질문은 없고, 징계부가금은 혐의사실·건명에 금품·공금 낱말이 없어 '해당 없음'(2026-12-05 사용자 결정)
    assert r["done"] and _case(api, c)["case_fields"]["surcharge_applicable"]["value"] == "no"
    aliases = sorted(p["fields"]["alias"]["value"] for p in _case(api, c)["parties"])
    assert aliases == ["피해자 A"]

    # ---- 3단계 (대본 §6) ----
    _advance(api, c)
    E.start_step(db, _case(api, c), 3, None)
    r = _say(api, c, 3, "진술은 하겠대요. 일정 안내랑 결과 통보 다 원한대요.")
    v = next(p for p in _case(api, c)["parties"] if p["fields"]["alias"]["value"] == "피해자 A")["fields"]
    assert v["statement_intent"]["value"] == "yes" and v["schedule_notice"]["value"] == "yes" and v["result_notice"]["value"] == "yes"
    # 포상·처벌 내역과 평소 근무 태도는 묻지 않는다(2026-12-05 사용자 결정: 확인서와 중복)
    assert r["q"]["slot"] == "victim_request"  # 훈령 제27조① 개최일시 안내 신청 일시·방법(2026-12-05)
    r = _say(api, c, 3, "2026년 12월 4일에 서면으로 신청했어요.")
    assert r["q"]["slot"] == "materials"
    r = _say(api, c, 3, "위병소 근무일지, 피해자·목격자 진술서 3부요.")
    assert r["done"] and len(_case(api, c)["materials"]) >= 2

    # ---- 4단계 (대본 §7) ----
    _advance(api, c)
    E.start_step(db, _case(api, c), 4, None)
    r = _say(api, c, 4, "첫 번째 일이 한 번이 아니라 11월 3일, 7일, 10일 세 번이었고 말은 비슷했대요.")
    f1 = _case(api, c)["acts"][0]["fields"]
    assert f1["date_mode"]["value"] == "range" and f1["date_end"]["value"] == "2026-11-10" and f1["count_text"]["value"] == "총 3회"
    assert r["q"]["slot"] == "more_times"
    r = _say(api, c, 4, "둘 다 저녁 9시쯤이요.")
    assert r["q"]["slot"] == "decision"  # 조사 의견은 묻지 않고(2026-12-05), 의무 조항은 2단계에서 정했다
    r = _say(api, c, 4, "징계의결요구로 건의할게요.")
    assert r["q"]["slot"] == "violation" and "의결 요구 시 준비 서류" in r["advice"]
    r = _say(api, c, 4, "해당하는 거 없어요. 형사처벌이나 변상도 없어요.")
    assert r["q"]["slot"] == "execution"
    r = _say(api, c, 4, "없어요.")
    # '혐의사실을 확정할까요?'는 묻지 않는다(2026-12-13 사용자 의견: 다음 단계로 이동할 때 확정) — 집행 여건이 마지막 질문
    assert r["done"] and _case(api, c)["case_fields"]["execution_check"]["value"] == "ok"
    assert not _case(api, c).get("allegation_snapshot")
    r = _say(api, c, 4, "네, 확정해 주세요.")  # 말로 확정을 청하면 예전처럼 바로 확정
    assert _case(api, c)["allegation_snapshot"]["is_current"]

    # 서식: 붙임 문장(대본 7.3 구조), 별지 제1호·제2호에 대상자·조사 의견·평소 행실
    att = _text(S.layout_for(db, _case(api, c), "D09A", True)["layout"])
    assert "군인의 지위 및 복무에 관한 기본법 제26조" in att
    assert "그럼에도 불구하고 징계혐의자는 2026. 11. 3. 21:30경" in att and "2026. 11. 10. 21:00경까지 사이에 총 3회에 걸쳐" in att
    assert "이로써 징계혐의자는 품위유지의무를 위반(그 밖의 비행사실)하였다." in att
    assert "징계혐의자는 제3보병대대 1중대 운전병으로 근무하는 자이다." in att  # 기재례 ① 직책 문장
    assert "어요" not in att and "위병소에서 위병소" not in att  # 구어 끝맺음·장소 중복 없음
    assert "위병소에서 근무하던 중 허락 없이 PX 앞 자판기에 갔다가 돌아왔다." in att
    assert "소리를 질러 폭언하였다. 그 무렵부터 2026. 11. 10. 21:00경까지 사이에 총 3회에 걸쳐 같은 행위를 하였다." in att
    d09 = _text(S.layout_for(db, _case(api, c), "D09", True)["layout"])
    # 별지 제1호: 조사 의견 같은 서식 밖 덧붙임은 넣지 않고 건의란에 '요구'만(사용자 결정 2026-12-02 (b))
    assert "김가상" in d09 and "의결요구가 필요" not in d09 and "건    의 : 징계의결요구" in d09
    assert "※ 붙임 : 「징계혐의사실」 참조" in d09 and "위병소에서 근무하던 중" not in d09
    # 사용자 의견(2026-12-02): 징계건명은 2단계에서 고른 건명, 정상자료는 '상벌발췌확인서', '징계권자의 조치'란은 비움
    assert "1. 품위유지의무위반(그 밖의 비행사실)2. 근무지이탈금지의무위반" in d09.replace("\n", "") and "후임한테 폭언" not in d09
    assert "상벌발췌확인서" in d09 and "휴가제한" not in d09
    # 2026-12-03 사용자 결정: 서식 문구 '요구'도 지워 공란. 하단 '0 0 0 0 0'은 징계권자 부대 이름(직위가 없으면 빈칸)
    assert d09.rstrip().endswith("징계권자의 조치 :") and "0  0  0  0  0" not in d09
    d35 = _text(S.layout_for(db, _case(api, c), "D35", True)["layout"])
    # 평소 행실은 대화에서 묻지 않아 확인서에서 직접 적는다(2026-12-05 사용자 결정)
    assert "구두 주의" not in d35 and "[√] 해당 없음" in d35
    return c
