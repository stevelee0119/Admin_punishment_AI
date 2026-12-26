"""로컬 API 경로: 대화·후보.

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

import threading

from ..domain.errors import ApiError
from ..domain.errors import not_found
from ..domain.util import dumps
from ..domain.util import loads
from ..domain.util import now_utc
from ..services import cases as case_svc
from ..services import conversation as conv
from fastapi import Request
from starlette.concurrency import run_in_threadpool
from typing import Any
from .app import _ok
from . import schemas

_EXPLAINING: dict[tuple[str, str], threading.Event] = {}  # 만드는 중인 AI 설명의 멈춤 신호


def register(app, ctx) -> None:
    # ---------- 대화·후보 ----------
    @app.get("/v1/cases/{case_id}/messages")
    async def messages_get(request: Request, case_id: str):
        ov = ctx.session(request)
        case_svc.get_case(ov.db, case_id)
        step = request.query_params.get("step")
        return _ok(conv.list_messages(ov.db, case_id, int(step) if step else None), request.state.rid)

    @app.post("/v1/cases/{case_id}/messages")
    async def messages_post(request: Request, case_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        schemas.check(b, schemas.StepBody)  # 값 종류 검사(틀리면 400)

        def run():
            c = case_svc.get_case(ov.db, case_id)
            msgs = conv.post_message(ov.db, c, int(b.get("step", c["current_step"])), b.get("text", ""), b.get("mode", "auto"),
                                     ctx.adapter, request.state.rid, guide_item=b.get("guide_item"))
            return msgs, c["revision"]
        return ctx.idem(request, ov, "messages.post", b, run, status=201)

    def _extractor(case: dict, text: str, slot: str | None):
        st = ctx.adapter.status()
        ex, *_ = conv._run_extraction(text, case, slot, ctx.adapter, st)  # noqa: SLF001 — 규칙 + AI 구절 선택
        return ex.candidates

    def _router():
        """말 의도 판별(dialogue/intent). 실제 AI 모델을 쓸 수 있을 때만(개발 Mock은 규칙 + 되묻기)."""
        st = ctx.adapter.status()
        if not (st.available and st.kind == "llm" and hasattr(ctx.adapter, "complete_json")):
            return None
        from ..dialogue import intent  # noqa: PLC0415

        return lambda text, question, step, fields: intent.route_with(ctx.adapter.complete_json, text, question, fields)

    def _placer():
        """5~10단계 자리 고르기(dialogue/place): 실제 AI 모델이 있을 때만. 검증은 place.verify(코드)."""
        st = ctx.adapter.status()
        if not (st.available and st.kind == "llm" and hasattr(ctx.adapter, "complete_json")):
            return None
        from ..dialogue import place  # noqa: PLC0415

        return lambda text, question, keys: place.ask_with(ctx.adapter.complete_json, text, question, keys)

    def _structurer():
        """행위 답의 구조 해석(dialogue/structure): 실제 AI 모델이 있을 때만. 검사는 structure.apply(코드)."""
        st = ctx.adapter.status()
        if not ctx.settings.structure or not (st.available and st.kind == "llm" and hasattr(ctx.adapter, "complete_json")):
            return None
        from ..dialogue import structure  # noqa: PLC0415

        return lambda text, review=None: structure.ask_with(ctx.adapter.complete_json, text, review)

    def _kinder():
        """비위 유형 판정 보조(dialogue/kinds): 실제 AI 모델이 있을 때만. 받는 유형·근거 검사는 kinds.pick(코드)."""
        st = ctx.adapter.status()
        if not ctx.settings.kinds or not (st.available and st.kind == "llm" and hasattr(ctx.adapter, "complete_json")):
            return None
        from ..dialogue import kinds  # noqa: PLC0415

        return lambda text: kinds.ask_with(ctx.adapter.complete_json, text)

    def _changer():
        """4단계 달라진 점 AI 해석(dialogue/change): 실제 AI 모델이 있을 때만. 검증은 change.check(코드)."""
        st = ctx.adapter.status()
        if not ctx.settings.change or not (st.available and st.kind == "llm" and hasattr(ctx.adapter, "complete_json")):
            return None
        from ..dialogue import change  # noqa: PLC0415

        return lambda acts, said: change.ask_with(ctx.adapter.complete_json, acts, said)

    aheads: dict[int, Any] = {}

    def _recommender():
        """의무 조항·건명 AI 추천(dialogue/recommend): 실제 AI 모델이 있을 때만. 목록 밖 답은 코드가 버린다.
        미리 계산(dialogue/ahead, 2026-12-14)을 거쳐 부른다: 같은 입력의 추천을 뒤에서 미리 돌렸으면 그 결과를 바로 쓴다."""
        st = ctx.adapter.status()
        if not ctx.settings.recommend or not (st.available and st.kind == "llm" and hasattr(ctx.adapter, "complete_json")):
            return None
        from ..dialogue import ahead  # noqa: PLC0415
        if id(ctx.adapter) not in aheads:
            aheads.clear()
            aheads[id(ctx.adapter)] = ahead.Ahead(ctx.adapter)
        return aheads[id(ctx.adapter)]

    def _plan_ahead(db, case_id: str, step: int, msgs) -> None:
        """1단계를 마칠 때와 2단계 동안: 앞으로 물을 추천을 뒤에서 미리 돌린다(사용자가 읽고 답하는 시간을 씀)."""
        # 1단계는 문장 정리가 끝난 뒤(단계 정리 메시지)에만: 정리 요청보다 먼저 모델을 잡지 않게
        done1 = step == 1 and any(m.get("type") == "step_done" for m in msgs or [])
        if step != 2 and not done1:
            return
        rec = _recommender()
        if rec is None:
            return
        from ..dialogue import engine as dlg  # noqa: PLC0415
        try:
            dlg.plan_ahead(db, case_svc.get_case(db, case_id), rec)
        except Exception:  # noqa: BLE001 — 미리 계산은 보조 기능
            pass

    def _polisher():
        """혐의사실 문장 다듬기(dialogue/polish): 실제 AI 모델이 있을 때만. 검사는 polish.check(코드)."""
        st = ctx.adapter.status()
        if not ctx.settings.polish or not (st.available and st.kind == "llm" and hasattr(ctx.adapter, "complete_json")):
            return None
        from ..dialogue import polish  # noqa: PLC0415

        return lambda sentence: polish.ask_with(ctx.adapter.complete_json, sentence)

    def _reader(step: int = 0):
        """말 해석기(dialogue/interpret, P3): 한 번의 호출로 말을 조각으로 나눠 표시만 한다. 검증·판정은 엔진(코드).
        실제 AI 모델이 있을 때만, 설정 interpret가 'off'가 아닐 때만."""
        st = ctx.adapter.status()
        if ctx.settings.interpret == "off" or not (st.available and st.kind == "llm" and hasattr(ctx.adapter, "complete_json")):
            return None
        from ..dialogue import interpret  # noqa: PLC0415

        return lambda text, targets, turns: interpret.read_with(ctx.adapter.complete_json, text, targets, turns)

    def _dialogue_step(b: dict, c: dict) -> int:
        s = b.get("step", c["current_step"])
        if isinstance(s, bool) or not isinstance(s, int) or not 1 <= s <= 10:
            raise ApiError(422, "INVALID_STEP", "대화는 1~10단계에서 쓸 수 있어요.")
        return s

    @app.post("/v1/cases/{case_id}/dialogue/start")
    async def dialogue_start(request: Request, case_id: str):
        """대화 엔진(재설계): 단계 시작 안내와 첫 질문(단계마다 한 번)."""
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            from ..dialogue import engine as dlg  # noqa: PLC0415
            c = case_svc.get_case(ov.db, case_id)
            step = _dialogue_step(b, c)
            msgs = dlg.start_step(ov.db, c, step, request.state.rid, recommender=_recommender(), recommend_later=True)
            _plan_ahead(ov.db, case_id, step, msgs)
            return msgs, c["revision"]
        return await ctx.idem_off(request, ov, "dialogue.start", b, run, status=201)

    @app.post("/v1/cases/{case_id}/dialogue/messages")
    async def dialogue_message(request: Request, case_id: str):
        """대화 엔진(재설계): 사용자 문장을 바로 반영하고 다음 질문을 돌려준다."""
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            from ..dialogue import engine as dlg  # noqa: PLC0415
            c = case_svc.get_case(ov.db, case_id)
            step = _dialogue_step(b, c)
            case_svc.assert_revision(ov.db, case_id, b.get("expected_revision"))  # 바로 반영하므로 낡은 화면에서 보낸 답은 거절
            msgs = dlg.handle(ov.db, c, step, b.get("text", ""),
                              lambda text, case, slot: _extractor(case, text, slot), request.state.rid,
                              can_summarize=ctx.adapter.status().available and hasattr(ctx.adapter, "complete_json"),
                              router=_router(), placer=_placer(), reader=_reader(step),
                              read_all=ctx.settings.interpret == "always", read_wide=ctx.settings.interpret == "wide",
                              structurer=_structurer(), polisher=_polisher(), recommender=_recommender(), polish_later=True,
                              kinder=_kinder(), changer=_changer())
            _plan_ahead(ov.db, case_id, step, msgs)
            return msgs, case_svc.get_case(ov.db, case_id)["revision"]
        # 추출에 AI를 쓰면 다른 요청(문장 강조)이 모델을 쓰는 동안 기다릴 수 있다. 이벤트 루프를 막지 않게 작업 스레드에서 처리한다.
        return await run_in_threadpool(ctx.idem, request, ov, "dialogue.message", b, run, 201)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/polish")
    async def message_polish(request: Request, case_id: str, message_id: str):
        """1단계 마무리의 혐의사실 문장 정리(2026-12-11 사용자 요청): 화면이 '정리하고 있어요' 알림을 보인 뒤 이 요청을 보낸다.
        AI가 정리한 글(검사 통과분)을 반영하고 단계 정리 메시지를 붙인다. 같은 알림에 겹친 요청은 앞 요청 결과를 쓴다."""
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            from ..dialogue import engine as dlg  # noqa: PLC0415
            r = ov.db.q1("SELECT * FROM chat_messages WHERE id = ? AND case_id = ?", (message_id, case_id))
            if not r:
                raise not_found("메시지")
            c = case_svc.get_case(ov.db, case_id)
            msgs = dlg.polish_now(ov.db, c, r["step"], message_id, request.state.rid, _polisher())
            _plan_ahead(ov.db, case_id, r["step"], msgs)
            return msgs, case_svc.get_case(ov.db, case_id)["revision"]
        async with _hl_lock("polish", case_id, message_id):
            return await run_in_threadpool(ctx.idem, request, ov, "messages.polish", b, run, 201)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/recommend")
    async def message_recommend(request: Request, case_id: str, message_id: str):
        """2단계 추천 질문(2026-12-14 사용자 요청): 추천에 3초 이상 걸릴 것 같으면 엔진이 '추천하고 있어요' 알림을 먼저 보내고,
        화면이 기다림 화면을 보이며 이 요청으로 추천 질문을 받는다. 같은 알림에 겹친 요청은 앞 결과를 쓴다."""
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            from ..dialogue import engine as dlg  # noqa: PLC0415
            r = ov.db.q1("SELECT * FROM chat_messages WHERE id = ? AND case_id = ?", (message_id, case_id))
            if not r:
                raise not_found("메시지")
            c = case_svc.get_case(ov.db, case_id)
            msgs = dlg.recommend_now(ov.db, c, r["step"], message_id, request.state.rid, _recommender())
            return msgs, case_svc.get_case(ov.db, case_id)["revision"]
        async with _hl_lock("recommend", case_id, message_id):
            return await run_in_threadpool(ctx.idem, request, ov, "messages.recommend", b, run, 201)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/group")
    async def message_group(request: Request, case_id: str, message_id: str):
        """2단계 마지막 정리(2026-12-14 사용자 요청): 같은 징계건명의 사실을 한 항으로 묶고 단계 정리 메시지를 붙인다."""
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            from ..dialogue import engine as dlg  # noqa: PLC0415
            r = ov.db.q1("SELECT * FROM chat_messages WHERE id = ? AND case_id = ?", (message_id, case_id))
            if not r:
                raise not_found("메시지")
            c = case_svc.get_case(ov.db, case_id)
            msgs = dlg.group_now(ov.db, c, r["step"], message_id, request.state.rid)
            return msgs, case_svc.get_case(ov.db, case_id)["revision"]
        async with _hl_lock("group", case_id, message_id):
            return await run_in_threadpool(ctx.idem, request, ov, "messages.group", b, run, 201)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/undo")
    async def message_undo(request: Request, case_id: str, message_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            from ..dialogue import apply as dlg_apply  # noqa: PLC0415
            rev = dlg_apply.undo(ov.db, case_id, message_id, b.get("expected_revision"))
            c = case_svc.get_case(ov.db, case_id)
            if b.get("step") is not None:  # 대화 화면에서 되돌리면 비게 된 칸을 다시 묻는다
                from ..dialogue import engine as dlg  # noqa: PLC0415
                dlg.reask(ov.db, c, _dialogue_step(b, c), request.state.rid, recommender=_recommender())
            return c, rev
        return await ctx.idem_off(request, ov, "messages.undo", b, run)

    hl_locks: dict[tuple[str, str, str], Any] = {}  # (작업, 사건, 메시지) → asyncio.Lock: 같은 답변에 모델을 두 번 돌리지 않는다

    def _hl_lock(kind: str, case_id: str, message_id: str):
        import asyncio  # noqa: PLC0415
        if len(hl_locks) > 256:  # 쓰지 않는 잠금은 정리
            for k in [k for k, v in hl_locks.items() if not v.locked()]:
                hl_locks.pop(k, None)
        return hl_locks.setdefault((kind, case_id, message_id), asyncio.Lock())

    def _cited_target(ov, case_id: str, message_id: str):
        r = ov.db.q1("SELECT * FROM chat_messages WHERE id = ? AND case_id = ?", (message_id, case_id))
        if not r:
            raise not_found("메시지")
        p = loads(r["payload_json"])
        if r["type"] != "answer" or p.get("kind") or p.get("status") != "cited":
            raise ApiError(422, "NOT_CITED_ANSWER", "근거를 찾은 답변에만 문장 강조를 할 수 있어요.")
        return r, p

    def _highlight_of(ov, case_id: str, message_id: str, step: int):
        for m in ov.db.q("SELECT * FROM chat_messages WHERE case_id = ? AND step = ? AND type = 'answer' ORDER BY rowid", (case_id, step)):
            p = loads(m["payload_json"])
            if p.get("kind") == "answer_highlight" and p.get("for") == message_id:
                return {"id": m["id"], "case_id": case_id, "step": step, "role": m["role"], "type": "answer_highlight", "payload": p,
                        "request_id": m["request_id"], "created_at": m["created_at"]}
        return None

    def _qa_inputs(ov, case_id: str, p: dict):
        """모델에 넘길 질문: 사용자가 한 말 그대로. 이어 묻기로 합쳐 찾았으면 앞 질문을 따로 넘긴다(합친 검색어는 넘기지 않음)."""
        from ..dialogue import plan as dplan  # noqa: PLC0415
        c = case_svc.get_case(ov.db, case_id)
        redact = [dplan.val(c["subject"], "name"), *[dplan.val(x["fields"], "alias") for x in c["parties"]]]
        prev = p.get("follow_up_of") if p.get("search_question") else None
        return p.get("question", ""), prev, p.get("sources") or [], [x for x in redact if x]

    @app.post("/v1/cases/{case_id}/messages/{message_id}/highlight")
    async def message_highlight(request: Request, case_id: str, message_id: str):
        """근거 인용 답변에서 질문에 답하는 원문 문장 고르기(계획 5, RAG 생성 단계 — 원문 강조형). 같은 답변에는 하나만 만든다.
        모델 호출은 오래 걸리므로 별도 스레드에서 하고, DB 기록은 여기서 한다. 같은 답변에 대한 요청이 겹치면 앞 요청이 끝나길 기다려
        그 결과를 돌려준다(모델을 두 번 돌리지 않음). AI 설명은 강조를 먼저 보이도록 별도 요청(/explain)으로 만든다(2026-12-02)."""
        from ..dialogue import engine as dlg  # noqa: PLC0415
        from ..dialogue import qa  # noqa: PLC0415
        from ..inference import explainer  # noqa: PLC0415
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        async with _hl_lock("highlight", case_id, message_id):
            r, p = _cited_target(ov, case_id, message_id)
            res = None
            if _highlight_of(ov, case_id, message_id, r["step"]) is None:
                q_text, prev, srcs, red = _qa_inputs(ov, case_id, p)
                if p.get("reference_only"):  # 교재만 찾은 답: 문장 강조 없이 AI 설명만 만든다(2026-12-09)
                    res = {"state": "skipped", "picks": []}
                    if ctx.adapter.status().available and hasattr(ctx.adapter, "complete_json"):
                        # 답 없는 질문 거르기(2026-12-16 실측): 교재 대목에 질문에 답하는 문장이 없다고 AI가 판단하면
                        # 대목을 접고 설명을 만들지 않는다. 문장 강조는 예전처럼 만들지 않는다(실패하면 예전대로 보인다).
                        got = await run_in_threadpool(qa.select, ctx.adapter, q_text, srcs, red, prev)
                        if got.get("state") == "not_found":
                            res = {"state": "not_found", "picks": [], "reference_hidden": True}
                elif ctx.adapter.status().available and hasattr(ctx.adapter, "complete_json"):
                    res = await run_in_threadpool(qa.select, ctx.adapter, q_text, srcs, red, prev)
                else:
                    res = {"state": "failed", "picks": [], "reason": "AI를 쓸 수 없음"}
                if not res.get("reference_hidden") and not ctx.ai_off and await run_in_threadpool(explainer.get) is not None:  # AI 설명은 /explain에서 만든다(화면은 '설명 정리 중…')
                    res = {**res, "explanation": {"state": "pending", "notice": explainer.NOTICE}}

            def run():
                r2, _p = _cited_target(ov, case_id, message_id)
                ex = _highlight_of(ov, case_id, message_id, r2["step"])
                if ex:
                    return ex, None
                c = case_svc.get_case(ov.db, case_id)
                return dlg._msg(ov.db, c, r2["step"], "assistant", "answer_highlight", {"for": message_id, **(res or {"state": "failed", "picks": []}), "notice": qa.NOTICE},
                                request.state.rid), None  # noqa: SLF001
            return ctx.idem(request, ov, "messages.highlight", b, run)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/explain")
    async def message_explain(request: Request, case_id: str, message_id: str):
        """AI 설명(A.X 4.0 Light, 사용자 결정 2026-12-01): 문장 강조가 나온 뒤 따로 만든다(2026-12-02, 강조를 먼저 보이게).
        문장 고르기와 같은 근거 목록을 쓴다(지시문은 다름, 2026-12-02 재평가). 결과는 강조 메시지에 덧붙인다.
        화면은 '원문 확인 필요' 표시와 함께 원문·강조 위에 보인다. 같은 답변에는 한 번만 만든다."""
        from ..dialogue import qa  # noqa: PLC0415
        from ..inference import explainer  # noqa: PLC0415
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        retry = isinstance(b, dict) and b.get("retry") is True  # 멈춘 설명을 '다시 만들기'(2026-12-16)
        async with _hl_lock("explain", case_id, message_id):
            r, p = _cited_target(ov, case_id, message_id)
            hl = _highlight_of(ov, case_id, message_id, r["step"])
            if hl is None:
                raise ApiError(409, "HIGHLIGHT_FIRST", "문장 강조가 끝난 뒤 AI 설명을 만들 수 있어요.", retryable=True)
            e = None
            state = (hl["payload"].get("explanation") or {}).get("state")
            if state == "pending" or (retry and state == "cancelled"):
                ex = None if ctx.ai_off else await run_in_threadpool(explainer.get)  # 사용자가 AI를 껐으면 설명을 만들지 않는다
                if ex is None:
                    e = {"state": "failed", "text": "", "outside_numbers": []}
                else:
                    q_text, prev, srcs, red = _qa_inputs(ov, case_id, p)
                    srcs = qa.fit(ctx.adapter, q_text, srcs, red, prev)  # 문장 고르기와 같은 근거
                    stop = threading.Event()
                    _EXPLAINING[(case_id, message_id)] = stop
                    try:
                        e = await run_in_threadpool(ex.explain, q_text, srcs, red, prev, stop)
                    finally:
                        _EXPLAINING.pop((case_id, message_id), None)

            def run():
                r2, _p = _cited_target(ov, case_id, message_id)
                cur = _highlight_of(ov, case_id, message_id, r2["step"])
                if e is not None and (cur["payload"].get("explanation") or {}).get("state") in ("pending", "cancelled"):
                    pl = {**cur["payload"], "explanation": {**e, "notice": explainer.NOTICE}}
                    ov.db.x("UPDATE chat_messages SET payload_json = ? WHERE id = ?", (dumps(pl), cur["id"]))
                    cur = {**cur, "payload": pl}
                return cur, None
            return ctx.idem(request, ov, "messages.explain", b, run)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/explain/stream")
    async def message_explain_stream(request: Request, case_id: str, message_id: str):
        """AI 설명 문장 단위 검증 스트리밍(SSE, 2026-12-26 실험): 검증 통과 완결 문장을 즉시 `sentence` 이벤트로 송출하고,
        완료 시 기존 `/explain`과 동일한 최종 DB 저장 메시지를 `done` 이벤트로 보낸다. `/explain/cancel`과 중단 신호를 공유한다."""
        import asyncio  # noqa: PLC0415
        import json as _json  # noqa: PLC0415
        from fastapi.responses import StreamingResponse  # noqa: PLC0415
        from ..dialogue import qa  # noqa: PLC0415
        from ..inference import explainer  # noqa: PLC0415

        ov = ctx.session(request)
        b = await ctx.body_of(request)
        retry = isinstance(b, dict) and b.get("retry") is True
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[tuple[str, dict] | None] = asyncio.Queue()

        def emit(event: str, data: dict) -> None:
            loop.call_soon_threadsafe(q.put_nowait, (event, data))

        async def produce() -> None:
            try:
                async with _hl_lock("explain", case_id, message_id):
                    r, p = _cited_target(ov, case_id, message_id)
                    hl = _highlight_of(ov, case_id, message_id, r["step"])
                    if hl is None:
                        emit("error", {"code": "HIGHLIGHT_FIRST", "message": "문장 강조가 끝난 뒤 AI 설명을 만들 수 있어요."})
                        return
                    e = None
                    state = (hl["payload"].get("explanation") or {}).get("state")
                    if state == "pending" or (retry and state == "cancelled"):
                        ex = None if ctx.ai_off else await run_in_threadpool(explainer.get)
                        if ex is None:
                            e = {"state": "failed", "text": "", "outside_numbers": []}
                        else:
                            q_text, prev, srcs, red = _qa_inputs(ov, case_id, p)
                            srcs = qa.fit(ctx.adapter, q_text, srcs, red, prev)
                            stop = threading.Event()
                            _EXPLAINING[(case_id, message_id)] = stop
                            try:
                                e = await run_in_threadpool(
                                    lambda: ex.explain(q_text, srcs, red, prev, stop,
                                                       on_sentence=lambda s: emit("sentence", {"text": s})))
                            finally:
                                _EXPLAINING.pop((case_id, message_id), None)

                    def save():
                        r2, _p = _cited_target(ov, case_id, message_id)
                        cur = _highlight_of(ov, case_id, message_id, r2["step"])
                        if e is not None and (cur["payload"].get("explanation") or {}).get("state") in ("pending", "cancelled"):
                            pl = {**cur["payload"], "explanation": {**e, "notice": explainer.NOTICE}}
                            ov.db.x("UPDATE chat_messages SET payload_json = ? WHERE id = ?", (dumps(pl), cur["id"]))
                            cur = {**cur, "payload": pl}
                        return cur

                    emit("done", await run_in_threadpool(save))
            except Exception as exc:  # noqa: BLE001 — 사건 내용은 로그/이벤트에 노출하지 않음
                emit("error", {"code": type(exc).__name__, "message": "AI 설명 스트리밍 중 오류가 발생했어요."})
            finally:
                loop.call_soon_threadsafe(q.put_nowait, None)

        task = asyncio.create_task(produce())

        async def gen():
            try:
                while True:
                    item = await q.get()
                    if item is None:
                        break
                    ev, payload = item
                    yield f"event: {ev}\ndata: {_json.dumps(payload, ensure_ascii=False)}\n\n"
            finally:
                if not task.done():
                    stop = _EXPLAINING.get((case_id, message_id))
                    if stop is not None:
                        stop.set()

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/v1/cases/{case_id}/messages/{message_id}/explain/cancel")
    async def message_explain_cancel(request: Request, case_id: str, message_id: str):
        """만드는 중인 AI 설명을 멈춘다(2026-12-16). 모델은 다음 토큰에서 멈추고, 설명 요청은 '멈춤'으로 끝난다(원문·강조는 그대로).
        만드는 중이 아니면 아무것도 하지 않는다."""
        ctx.session(request)
        stop = _EXPLAINING.get((case_id, message_id))
        if stop is not None:
            stop.set()
        return _ok({"stopping": stop is not None}, request.state.rid)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/feedback")
    async def message_feedback(request: Request, case_id: str, message_id: str):
        """AI 설명 사용자 검증(2026-12-02 사용자 요청): 맞음/틀림과 바른 해석을 기록한다.
        save_note이면 바른 해석을 '검토된 해석' 메모로 저장해, 같은 조문이 찾아질 때 근거로 함께 보이고 AI 설명에도 쓰인다."""
        from ..retrieval import notes  # noqa: PLC0415
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        verdict = b.get("verdict")
        if verdict not in ("right", "wrong"):
            raise ApiError(400, "BAD_VERDICT", "판정은 맞음 또는 틀림이어야 해요.")
        note = (b.get("note") or "").strip()
        if b.get("save_note") and len(note) < 10:
            raise ApiError(400, "NOTE_TOO_SHORT", "해석 메모로 저장하려면 바른 해석을 10자 이상 적어 주세요.")

        def run():
            r, p = _cited_target(ov, case_id, message_id)
            hl = _highlight_of(ov, case_id, message_id, r["step"])
            ex = (hl or {}).get("payload", {}).get("explanation") or {}
            arts = [s["id"] for s in p.get("sources") or [] if s.get("doc_id") != notes.DOC_ID]
            fb = notes.add_feedback(ov.db, case_id, message_id, p.get("question", ""), ex.get("text") or "", verdict, note, arts)
            saved = None
            if b.get("save_note") and note:
                title = (b.get("note_title") or p.get("question") or "사용자 확인 해석").strip()
                saved = notes.add(ov.db, arts, title, note, f"사용자 확인 {now_utc()[:10]}(대화 중 AI 설명 검증)")
            if hl is not None:
                pl = {**hl["payload"], "explanation": {**ex, "feedback": {**fb, "note_id": saved["id"] if saved else None}}}
                ov.db.x("UPDATE chat_messages SET payload_json = ? WHERE id = ?", (dumps(pl), hl["id"]))
            return {"feedback": fb, "note": saved}, None
        return ctx.idem(request, ov, "messages.feedback", b, run)

    def _require_operator() -> None:
        if not ctx.settings.is_operator:
            raise ApiError(403, "OPERATOR_ONLY", "개발자·운영자만 쓸 수 있는 기능입니다.")

    @app.get("/v1/ai-review")
    async def ai_review(request: Request):
        """AI 설명 검증 기록과 해석 메모(설정 화면). 평가 세트·학습 자료로 쓸 수 있게 모은다."""
        from ..retrieval import notes  # noqa: PLC0415
        ov = ctx.session(request)
        _require_operator()
        return _ok({"feedback": notes.list_feedback(ov.db), "notes": notes.all_notes(ov.db, include_inactive=True)}, request.state.rid)

    @app.post("/v1/ai-review/notes/{note_id}/active")
    async def ai_note_active(request: Request, note_id: str):
        from ..retrieval import notes  # noqa: PLC0415
        ov = ctx.session(request)
        _require_operator()
        b = await ctx.body_of(request)

        def run():
            if not ov.db.q1("SELECT id FROM interpretation_notes WHERE id = ?", (note_id,)):
                raise not_found("해석 메모")
            notes.set_active(ov.db, note_id, bool(b.get("active")))
            return {"id": note_id, "active": bool(b.get("active"))}, None
        return ctx.idem(request, ov, "aiReview.noteActive", b, run)
