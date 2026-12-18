"""실행 프로필과 데이터 디렉터리 설정.

development 프로필에서만 개발용 Mock AI·개발용 예시 서식을 허용한다(PRD §14).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


OPEN_COPIES = "hangul-open"


@dataclass(frozen=True)
class Settings:
    profile: str
    data_dir: Path
    auto_lock_minutes: int = 15
    model_manifest: Path | None = None
    # AI 모델을 찾는 곳(model-manifest.json 경로들, load_settings가 채움). 시작할 때 모델이 없었으면 요청이 올 때 여기를 다시 찾는다
    # (2026-12-07: 설치 마지막 화면이 프로그램을 먼저 켜고 모델은 그 뒤에 설치되는 경우). 직접 만든 설정(시험)·직접 지정·개발 Mock은 빈 값.
    model_search: tuple[Path, ...] = ()
    operator_flag: bool = False
    # 말 해석기(dialogue/interpret): 'off' 쓰지 않음 · 'rules' 규칙이 확신하지 못하는 말만 · 'wide' 겉모양이 단순하지 않은 말은 모두
    # (규칙 결과에 더하기만 함) · 'always' 모든 말.
    # 기본은 'wide'(2026-12-08 사용자 결정, 실제 모델 실측 뒤): 규칙만보다 나빠진 사례 없이 놓침·잘못 저장이 줄었다.
    # 예전 방식으로 돌리려면 환경 변수 DA_INTERPRET=off. 기록: docs/eval/2026-12-08-넓게읽기/README.md
    interpret: str = "wide"
    # 행위 답의 AI 구조 해석(dialogue/structure, 2026-12-07 'AI 적극 활용'): 나누기·일시 역할·끝맺음·비위사실 여부.
    # 실제 모델 평가(scripts/eval_acts.py) 뒤 기본으로 켰다. 끄려면 DA_STRUCTURE=0. AI 모델이 없으면 규칙 결과를 쓴다.
    structure: bool = True
    # 혐의사실 문장 다듬기(dialogue/polish, 2026-12-09): 1단계 마무리 때 규칙 문장을 AI가 다듬고 코드가 원문과 대조한다.
    # 검사에 걸리면 규칙 문장 그대로. 끄려면 DA_POLISH=0.
    polish: bool = True
    # 의무 조항·징계건명 AI 추천(dialogue/recommend, 2026-12-11 사용자 결정 '연결'): 2단계 질문에서 규칙 추천에 AI 추천을 합친다
    # (규칙 첫째 후보는 항상 남김, AI만 고른 후보는 'AI 추천 · 확인 필요'). 끄려면 DA_RECOMMEND=0(제27조 제1항 제4호 마지막 후보는 그대로).
    recommend: bool = True
    # 비위 유형 판정 보조(dialogue/kinds, 감사 6.2-2, 2026-12-12): 규칙이 요소 질문 틀이 있는 유형을 못 찾은 행위만 AI가 유형을 고른다.
    # 고른 유형은 질문을 고르는 데만 쓰고(값 자동 읽기 없음) 질문에 AI 판단임을 밝힌다. 끄려면 DA_KINDS=0.
    # 2회차 봉인 실측: 재현율 0.21→0.64·정밀도 0.43→0.53, 순이익 +2(사전 기준 +5 미달) — 사용자 결정(2026-12-12)으로 기본 켬.
    kinds: bool = True
    # 4단계 달라진 점 AI 해석(dialogue/change, 2026-12-13): 규칙이 못 읽은 말만, 검증한 구절만 반영. 끄기 DA_CHANGE=0
    change: bool = True
    # 칸 계약 1단계(dialogue/clause, 2026-12-10): 2~4단계에서 말을 코드가 마디로 나누고 AI는 마디마다 칸 번호만 고른다
    # (말 해석기 대신). 'targets'는 말 해석기를 그대로 쓰고 칸 목록만 넓힌다(갈림길 너머 질문·앞 질문). 기본은 끔('').
    # 켜려면 DA_SLOT_CONTRACT=clause|targets('1'은 clause). 기록: docs/eval/2026-12-10-AI호출실측-구조분석/README.md
    slot_contract: str = ""

    @property
    def is_development(self) -> bool:
        return self.profile == "development"

    @property
    def is_operator(self) -> bool:
        """개발자·운영자 화면(AI 설명 검토 등, 2026-12-04 사용자 결정: 일반 사용자에게 보이지 않음).
        개발 프로필이거나, 운영자가 실행 파일을 --operator 옵션(바로 가기 대상 끝)으로 열었을 때(main이 DA_OPERATOR=1 전달)."""
        return self.is_development or self.operator_flag

    @property
    def vault_dir(self) -> Path:
        return self.data_dir / "vault"

    @property
    def blobs_dir(self) -> Path:
        return self.vault_dir / "blobs"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def exports_dir(self) -> Path:
        # development 프로필 전용 내보내기 위치. 운영에서는 main이 발급한 capability 경로만 사용한다.
        return self.data_dir / "dev-exports"

    @property
    def open_copies_dir(self) -> Path:
        # '한글로 열기'용 사본(암호화 밖). 열 때마다 새 이름으로 쓰고 덮어쓰지 않는다. 정리는 documents/opencopies.py.
        return self.data_dir / OPEN_COPIES


INTERPRET_MODES = ("off", "rules", "wide", "always")


def _interpret_mode(v: str | None) -> str:
    return v if v in INTERPRET_MODES else Settings.interpret


def load_settings() -> Settings:
    profile = os.environ.get("DA_PROFILE", "production")
    if profile not in ("development", "production"):
        raise ValueError("DA_PROFILE must be development or production")
    default_dir = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "DisciplineAssistant"
    data_dir = Path(os.environ.get("DA_DATA_DIR", default_dir))
    manifest = os.environ.get("DA_MODEL_MANIFEST")
    search: tuple[Path, ...] = ()
    # 개발 Mock(DA_USE_MOCK=1)에서는 모델을 찾지 않는다(찾으면 A.X 4.4GB를 메모리에 올림, 2026-12-02 점검). 직접 지정한 경우만 연다.
    if not manifest and os.environ.get("DA_USE_MOCK") != "1":
        search = model_candidates()
        found = find_model_manifest(search)
        manifest = str(found) if found else None
    return Settings(profile=profile, data_dir=data_dir, model_manifest=Path(manifest) if manifest else None, model_search=search,
                    operator_flag=os.environ.get("DA_OPERATOR") == "1", interpret=_interpret_mode(os.environ.get("DA_INTERPRET")),
                    structure=os.environ.get("DA_STRUCTURE", "1" if Settings.structure else "0") == "1",
                    polish=os.environ.get("DA_POLISH", "1" if Settings.polish else "0") == "1",
                    recommend=os.environ.get("DA_RECOMMEND", "1" if Settings.recommend else "0") == "1",
                    kinds=os.environ.get("DA_KINDS", "1" if Settings.kinds else "0") == "1",
                    change=os.environ.get("DA_CHANGE", "1" if Settings.change else "0") == "1",
                    slot_contract={"1": "clause", "0": ""}.get(os.environ.get("DA_SLOT_CONTRACT", Settings.slot_contract),
                                                                os.environ.get("DA_SLOT_CONTRACT", Settings.slot_contract)))


def model_candidates() -> tuple[Path, ...]:
    """(2026-12-01 사용자 결정) AI 모델은 A.X 4.0 Light 하나. 설치 파일(NSIS 2GB 한도)에 넣지 못해 별도 모델 묶음으로 배포하며
    설치 폴더의 models/ax4 또는 C:/ProgramData/DisciplineAssistant/models/ax4에서 찾는다.
    데스크톱(Electron)이 설치 폴더 기준 위치를 DA_MODEL_CANDIDATES(경로 구분자로 이음)로 넘긴다 — 백엔드 실행 파일 위치로는
    설치 폴더를 알 수 없다(resources/backend 아래에 있음)."""
    import sys  # noqa: PLC0415
    out: list[Path] = [Path(p) for p in (os.environ.get("DA_MODEL_CANDIDATES") or "").split(os.pathsep) if p.strip()]
    roots = [Path(getattr(sys, "_MEIPASS", "")), Path(sys.executable).resolve().parent, Path(__file__).resolve().parents[2],
             Path(os.environ.get("ProgramData", "C:/ProgramData")) / "DisciplineAssistant"]
    out += [r / "models" / "ax4" / "model-manifest.json" for r in roots if str(r) not in ("", ".")]
    seen: list[Path] = []
    for p in out:
        if p not in seen:
            seen.append(p)
    return tuple(seen)


def find_model_manifest(candidates: tuple[Path, ...]) -> Path | None:
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None
