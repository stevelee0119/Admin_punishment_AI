"""릴리스는 main에 병합한 커밋으로만(2027-01-02 사용자 지시): 게시 전에 CI가 막는지 확인한다.

PR #3이 main에 병합되지 않은 채 그 브랜치에서 pilot.427이 릴리스되어, 다른 작업이 옛 main에서 갈라져 나간 일을 막는다.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/check_release_source.py"
CI = (ROOT / ".github/workflows/ci.yml").read_text("utf-8")


def _git(cwd, *a) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *a],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def clone(tmp_path):
    """main에 커밋 하나, 병합하지 않은 브랜치에 커밋 하나 있는 저장소를 내려받은 것. 둘의 커밋 번호도 준다."""
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    _git(src, "init", "-q", "-b", "main")
    _git(src, "commit", "-q", "--allow-empty", "-m", "a")
    on_main = _git(src, "rev-parse", "HEAD")
    _git(src, "switch", "-q", "-c", "feature")
    _git(src, "commit", "-q", "--allow-empty", "-m", "b")
    off_main = _git(src, "rev-parse", "HEAD")
    _git(tmp_path, "clone", "-q", str(src), str(dst))
    return src, dst, on_main, off_main


def _check(cwd, *args):
    return subprocess.run([sys.executable, "-X", "utf8", "-I", str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")


def test_a_commit_on_main_may_be_released(clone):
    _src, dst, on_main, _off = clone
    r = _check(dst, on_main)
    assert r.returncode == 0, r.stdout + r.stderr


def test_an_unmerged_commit_is_refused_with_the_reason(clone):
    _src, dst, _on, off_main = clone
    r = _check(dst, off_main)
    assert r.returncode == 1
    assert "main" in r.stdout and "병합" in r.stdout and off_main[:7] in r.stdout


def test_the_same_commit_passes_after_the_merge(clone):
    src, dst, _on, off_main = clone
    _git(src, "switch", "-q", "main")
    _git(src, "merge", "-q", "--no-ff", "-m", "m", "feature")
    _git(dst, "fetch", "-q")
    assert _check(dst, off_main).returncode == 0


def test_it_refuses_when_main_or_the_commit_is_unknown(clone):
    """확인할 수 없으면 통과시키지 않는다."""
    _src, dst, on_main, _off = clone
    assert _check(dst, "0" * 40).returncode == 1
    _git(dst, "remote", "remove", "origin")
    assert _check(dst, on_main).returncode == 1


# ---- CI 연결 ----
def _jobs() -> dict[str, str]:
    body = CI.split("\njobs:\n", 1)[1]
    parts = re.split(r"(?m)^  ([a-z][\w-]*):\n", body)
    return dict(zip(parts[1::2], parts[2::2]))


def _needs(job: str) -> set[str]:
    m = re.search(r"(?m)^    needs: (.+)$", job)
    return set(re.findall(r"[\w-]+", m.group(1))) if m else set()


def test_every_job_that_publishes_waits_for_the_check():
    jobs = _jobs()
    publishing = [n for n, b in jobs.items() if "gh release create" in b]
    assert {"explain-model", "windows-package"} <= set(publishing)
    for n in publishing:
        assert "release-source" in _needs(jobs[n]), n


def test_the_long_build_does_not_start_before_the_check():
    """설치본을 다 만든 뒤가 아니라 시작할 때 막는다."""
    jobs = _jobs()
    for n in ("windows", "explain-model", "embed-model", "rerank-model", "windows-package"):
        assert "release-source" in _needs(jobs[n]), n
    assert not _needs(jobs["linux"]) and not _needs(jobs["e2e"])


def test_the_check_covers_every_way_to_publish():
    """게시 조건에 쓰인 갈래(버전 태그·[release]·수동 실행의 release·모델 릴리스)가 검사 조건에도 모두 있다."""
    jobs = _jobs()
    gate = jobs["release-source"]
    assert "fetch-depth: 0" in gate and "scripts/check_release_source.py" in gate
    assert not re.search(r"(?m)^    if:", gate)  # 작업 전체를 건너뛰면 뒤의 작업도 건너뛴다: 조건은 검사 단계에만
    for way in ("startsWith(github.ref, 'refs/tags/v')", "'[release]'", "inputs.release", "inputs.model_bundle"):
        assert way in gate, way
