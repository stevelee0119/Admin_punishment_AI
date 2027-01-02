"""인트라넷 업데이트 서버에 올릴 폴더 만들기·서명(2027-01-03 자동 업데이트 설계 7절). 발행 담당 PC에서 실행한다.

--site는 서버 폴더의 사본이다. 이 폴더를 고친 뒤 서버에 그대로 복사한다(latest.json은 맨 마지막).
새 판:       python -I scripts/publish_update.py --site D:/da-update --key D:/secure/da-update-2027.key --key-id prod-2027
               --setup <푼 설치본 폴더>/DisciplineAssistant-Setup-v0.1.530-x64.exe [--models <모델 폴더>] [--notes 바뀐점.txt]
             검색용 모델은 설치본 폴더의 models에서 찾는다. AI 모델은 --models로 그 폴더가 있는 곳(예: C:/ProgramData/DisciplineAssistant/models)을
             알려 주거나, 모든 PC에 이미 설치되어 있으면 --skip-llm. 서버에 이미 있는 모델은 다시 찾지 않는다.
자료만:      python -I scripts/publish_update.py --site … --key … --key-id … --content-only
거둬들이기:  python -I scripts/publish_update.py --site … --key … --key-id … --withdraw 0.1.529   (서버에 남은 이전 판을 가리키게 함)
검사만:      python -I scripts/publish_update.py --site … --verify
서버가 큰 파일을 받지 못하면 --part-size <MB>로 나눈다(보통은 나누지 않음).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I로 실행해도 옆의 모듈을 찾게
import content_bundle as CB  # noqa: E402
from signing import load_private  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TRUSTED = ROOT / "packages/content/trusted_keys.json"
MODEL_FOLDERS = {"embed": "e5", "rerank": "rerank", "llm": "ax4"}  # 역할 → 저장소·예전 설치 폴더의 이름
MODEL_FILES = ("model-manifest.json", "NOTICE", "SOURCE_LICENSE", "SOURCE_README.md")
KEEP_APPS = 3  # 지금 판과 앞 판 둘(거둬들일 때 가리킬 판)
MB = 1024 * 1024
VERSION = re.compile(r"\d+\.\d+\.\d+")
WEB_CONFIG = """<?xml version="1.0" encoding="UTF-8"?>
<!-- IIS용: 파일 종류를 알려 주고 목록(latest.json)을 저장해 두지 않게 한다. 다른 웹 서버는 이 파일을 쓰지 않는다. -->
<configuration>
  <system.webServer>
    <staticContent>
      <remove fileExtension=".bin" />
      <mimeMap fileExtension=".bin" mimeType="application/octet-stream" />
      <remove fileExtension=".json" />
      <mimeMap fileExtension=".json" mimeType="application/json" />
    </staticContent>
  </system.webServer>
  <location path="latest.json">
    <system.webServer>
      <httpProtocol><customHeaders><add name="Cache-Control" value="no-store" /></customHeaders></httpProtocol>
    </system.webServer>
  </location>
</configuration>
"""


def pins() -> dict:
    """이 저장소의 프로그램이 쓰는 모델 {역할: {model_id, sha256}}."""
    d = json.loads((ROOT / "packages/content/models.json").read_text(encoding="utf-8"))
    return {r: d[r] for r in MODEL_FOLDERS}


def _num(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def _sha(p: Path) -> str:
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class Site:
    """서버 폴더 사본. 새로 쓴 파일을 기억해 무엇을 올릴지 알려 준다."""

    def __init__(self, root: Path, part_size: int | None):
        self.root, self.cut, self.written = root, part_size, []
        latest = root / "latest.json"
        self.feed = json.loads(json.loads(latest.read_text(encoding="utf-8"))["payload"]) if latest.exists() else None

    def put(self, src: Path | bytes, rel: str, name: str) -> dict:
        """파일 하나를 서버 이름(rel + .bin)으로 넣고 목록의 파일 항목을 돌려준다."""
        size = len(src) if isinstance(src, bytes) else src.stat().st_size
        cut = self.cut or size
        n = -(-size // cut)
        parts, whole = [], hashlib.sha256()
        for i in range(n):
            path = f"{rel}.bin" if n == 1 else f"{rel}.{i + 1:03d}.bin"
            parts.append({"path": path, **self._copy(src, i * cut, min(cut, size - i * cut), self.root / path, whole)})
        return {"name": name, "size": size, "sha256": whole.hexdigest(), "parts": parts}

    def _copy(self, src: Path | bytes, start: int, size: int, dest: Path, whole) -> dict:
        dest.parent.mkdir(parents=True, exist_ok=True)
        one, tmp, left = hashlib.sha256(), dest.with_name(dest.name + ".tmp"), size
        with (io.BytesIO(src) if isinstance(src, bytes) else src.open("rb")) as fin, tmp.open("wb") as out:
            fin.seek(start)
            while left:
                buf = fin.read(min(16 * MB, left))
                if not buf:
                    raise SystemExit(f"파일을 끝까지 읽지 못했습니다: {src}")
                one.update(buf), whole.update(buf), out.write(buf)
                left -= len(buf)
        if dest.exists() and dest.stat().st_size == size and _sha(dest) == one.hexdigest():
            tmp.unlink()  # 서버에 이미 있는 것과 같다
        else:
            os.replace(tmp, dest)
            self.written.append(dest.relative_to(self.root).as_posix())
        return {"size": size, "sha256": one.hexdigest()}

    def write(self, rel: str, text: str) -> None:
        p = self.root / rel
        if p.exists() and p.read_text(encoding="utf-8") == text:
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, p)
        self.written.append(rel)

    def kept(self) -> dict[str, dict]:
        """서버에 남은 판 {버전: {"app", "models"}}."""
        return {p.parent.name: json.loads(p.read_text(encoding="utf-8")) for p in self.root.glob("app/*/entry.json")}


def _release_version(setup: Path, said: str | None) -> str:
    """설치 파일의 버전. 설치본 폴더의 release-unsigned.json과 내용이 같은지도 본다."""
    listed = setup.with_name("release-unsigned.json")
    if not listed.exists():
        if not said:
            raise SystemExit("release-unsigned.json이 설치 파일 옆에 없습니다. 설치본 zip을 푼 폴더의 파일을 가리키거나 --version을 적어 주세요.")
        return said
    m = json.loads(listed.read_text(encoding="utf-8-sig"))["manifest"]
    if not any(f["name"] == setup.name and f["sha256"] == _sha(setup) for f in m["files"]):
        raise SystemExit(f"설치 파일이 release-unsigned.json에 적힌 것과 다릅니다: {setup.name}")
    if said and said != m["app_version"]:
        raise SystemExit(f"--version {said}이 설치 파일의 버전 {m['app_version']}과 다릅니다.")
    return m["app_version"]


def _find_model(role: str, pin: str, roots: list[Path]) -> Path | None:
    for d in (r / name for r in roots for name in (f"{role}-{pin[:12]}", MODEL_FOLDERS[role])):
        f = d / "model-manifest.json"
        if f.exists():
            m = json.loads(f.read_text(encoding="utf-8-sig"))
            if (d / m["file"]).is_file() and _sha(d / m["file"]) == pin:
                return d
    return None


def _models(site: Site, roots: list[Path], skip_llm: bool) -> dict:
    """역할별 모델 항목. 서버에 이미 있는 것은 그대로 쓴다."""
    known = {m["sha256"]: m for e in site.kept().values() for m in e["models"].values()}
    out = {}
    for role, pin in pins().items():
        sha = pin["sha256"]
        d = None if sha in known else _find_model(role, sha, roots)
        if sha in known:
            out[role] = known[sha]
        elif d:
            m = json.loads((d / "model-manifest.json").read_text(encoding="utf-8-sig"))
            out[role] = {"sha256": sha, "files": [site.put(d / f, f"models/{sha[:12]}/{f}", f) for f in (m["file"], *MODEL_FILES)]}
        elif not (role == "llm" and skip_llm):
            more = " 모든 PC에 이미 설치되어 있으면 --skip-llm으로 건너뛸 수 있습니다." if role == "llm" else ""
            raise SystemExit(f"{role} 모델({pin['model_id']}, 확인값 {sha[:12]}…)을 찾지 못했습니다. --models로 모델 폴더를 알려 주세요.{more}")
    return out


def _add_app(site: Site, a) -> dict:
    """새 판. 돌려줌: {"app", "models", "llm": 이 판이 쓰는 AI 모델의 확인값}"""
    version = _release_version(a.setup, a.version)
    if not VERSION.fullmatch(version):
        raise SystemExit(f"버전 꼴이 올바르지 않습니다: {version}")
    sha = _sha(a.setup)
    old = site.kept().get(version)
    if old and old["app"]["file"]["sha256"] != sha:
        raise SystemExit(f"{version}은 이미 다른 파일로 올린 번호입니다. 번호를 올린 새 판으로 올려 주세요.")
    newest = max(site.kept(), key=_num, default=None)
    if newest and _num(version) < _num(newest):
        raise SystemExit(f"서버에 더 새 판({newest})이 있습니다. 이전 판으로 되돌리려면 --withdraw를 쓰세요.")
    notes = [x.strip() for x in a.notes.read_text(encoding="utf-8-sig").splitlines() if x.strip()] if a.notes else []
    models = _models(site, a.models or [a.setup.parent / "models"], a.skip_llm)
    llm = pins()["llm"]["sha256"]
    before = site.kept()[newest].get("llm") if newest else None
    if before and before != llm and "llm" not in models:
        raise SystemExit("앞 판과 AI 모델이 달라졌습니다. 모델을 함께 올리지 않으면 업데이트한 PC의 AI가 꺼집니다. --skip-llm을 빼고 --models로 새 모델 폴더를 알려 주세요.")
    return {"app": {"version": version, "notes": notes, "file": site.put(a.setup, f"app/{version}/setup", "setup.exe")}, "models": models, "llm": llm}


def _content(site: Site, key, key_id: str) -> dict:
    """저장소의 자료 묶음. 서버의 것과 번호·서명 키가 같으면 그대로 쓴다."""
    data = CB.signed(CB.CONTENT, key, key_id)
    info = CB.read_info(CB.CONTENT)
    now = (site.feed or {}).get("content")
    if now and (_num(now["version"]) > _num(info["version"]) or (now["version"] == info["version"] and now["key"] == key_id)):
        return now
    rel = f"content/{info['version']}-{hashlib.sha256(data).hexdigest()[:8]}"
    return {"version": info["version"], "min_app_version": info["min_app_version"], "key": key_id, "file": site.put(data, rel, f"{info['version']}.daup")}


def _key(a) -> object:
    """등록된 키인지 확인하고 연다. 등록되지 않은 키로 서명하면 모든 PC가 거절한다."""
    listed = json.loads(TRUSTED.read_text(encoding="utf-8"))["keys"].get(a.key_id)
    key = load_private(a.key)
    if listed != base64.b64encode(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode():
        raise SystemExit(f"키 '{a.key_id}'는 packages/content/trusted_keys.json에 등록된 공개키와 맞지 않습니다. 등록한 설치본을 쓰는 PC만 업데이트를 받습니다.")
    return key


def _publish(site: Site, body: dict, key, key_id: str) -> None:
    now = datetime.now(timezone.utc)
    # 순번은 날짜·시각에서 만든다. 서버 폴더 사본을 잃어도 앞 목록보다 작아지지 않는다.
    seq = max((site.feed or {}).get("sequence", 0) + 1, int(now.strftime("%Y%m%d%H%M")))
    feed = {"type": "update-feed", "format": 1, "sequence": seq, "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), **body}
    payload = json.dumps(feed, ensure_ascii=False)
    text = json.dumps({"payload": payload, "signing_key_id": key_id, "signature": base64.b64encode(key.sign(payload.encode("utf-8"))).decode()}, ensure_ascii=False)
    problems = verify(site.root, text)
    if problems:
        raise SystemExit("만든 폴더를 검사하니 문제가 있어 latest.json을 바꾸지 않았습니다:\n- " + "\n- ".join(problems))
    gone = _clean(site, feed)
    site.write("web.config", WEB_CONFIG)
    site.write("latest.json", text)
    print(f"프로그램 {feed['app']['version']}, 자료 {feed['content']['version']}, 순번 {seq}")
    for g in gone:
        print(f"latest.json을 올린 뒤 서버에서 지워도 되는 것: {g}")
    print("서버에 올릴 것(이 차례로):")
    for w in site.written[:-1]:
        print(f"  {w}")
    print("  latest.json  ← 나머지를 모두 올린 뒤 맨 마지막에 올리세요")


def _clean(site: Site, feed: dict) -> list[str]:
    """사본에서 오래된 판·자료와 아무 판도 쓰지 않는 모델을 지운다. 이 명령이 만든 이름만 지운다."""
    kept = site.kept()
    keep = {feed["app"]["version"], *sorted(kept, key=_num)[-KEEP_APPS:]}
    used = {m["sha256"][:12] for v in keep for m in kept[v]["models"].values()}
    files = {Path(p["path"]).name for p in feed["content"]["file"]["parts"]}
    gone = [site.root / "app" / v for v in kept if v not in keep]
    gone += [d for d in site.root.glob("models/*") if re.fullmatch(r"[0-9a-f]{12}", d.name) and d.name not in used]
    gone += [f for f in site.root.glob("content/*.bin") if f.name not in files]
    for g in gone:
        shutil.rmtree(g) if g.is_dir() else g.unlink()
    return [g.relative_to(site.root).as_posix() for g in gone]


def _check_file(root: Path, f: dict) -> list[str]:
    whole, out = hashlib.sha256(), []
    for p in f["parts"]:
        at = root / p["path"]
        if not at.is_file() or at.stat().st_size != p["size"] or _sha(at) != p["sha256"]:
            out.append(f"파일이 없거나 목록과 다릅니다: {p['path']}")
            continue
        with at.open("rb") as fh:
            while buf := fh.read(16 * MB):
                whole.update(buf)
    return out or ([] if whole.hexdigest() == f["sha256"] else [f"조각을 합친 내용이 목록과 다릅니다: {f['name']}"])


def verify(root: Path, text: str) -> list[str]:
    """목록의 서명과 목록에 적힌 모든 파일을 확인한다."""
    t = json.loads(text)
    pub = json.loads(TRUSTED.read_text(encoding="utf-8"))["keys"].get(t["signing_key_id"])
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(pub or "")).verify(base64.b64decode(t["signature"]), t["payload"].encode("utf-8"))
    except (InvalidSignature, ValueError):
        return ["latest.json의 서명이 맞지 않거나 등록되지 않은 키로 서명했습니다."]
    feed = json.loads(t["payload"])
    files = [feed["app"]["file"], feed["content"]["file"], *(f for m in feed["models"].values() for f in m["files"])]
    return [x for f in files for x in _check_file(root, f)]


def _body(site: Site, a, key) -> dict:
    """목록에 적을 프로그램·모델·자료."""
    if a.setup:
        entry = _add_app(site, a)
        site.write(f"app/{entry['app']['version']}/entry.json", json.dumps(entry, ensure_ascii=False))
        return {"app": entry["app"], "models": entry["models"], "content": _content(site, key, a.key_id)}
    if not site.feed:
        raise SystemExit("--site에 latest.json이 없습니다. 처음에는 --setup으로 새 판을 올려 주세요.")
    body = {k: site.feed[k] for k in ("app", "models", "content")}
    if a.content_only:
        body["content"] = _content(site, key, a.key_id)
        if body["content"] == site.feed["content"]:
            raise SystemExit(f"서버의 자료({site.feed['content']['version']})보다 새 자료가 없습니다.")
        return body
    entry = site.kept().get(a.withdraw)
    if not entry:
        raise SystemExit(f"서버 폴더에 {a.withdraw} 판이 없습니다. 남아 있는 판: {', '.join(sorted(site.kept(), key=_num))}")
    return {**body, "app": entry["app"], "models": entry["models"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", type=Path, required=True)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--setup", type=Path)
    what.add_argument("--content-only", action="store_true")
    what.add_argument("--withdraw", metavar="버전")
    what.add_argument("--verify", action="store_true")
    ap.add_argument("--key", type=Path)
    ap.add_argument("--key-id")
    ap.add_argument("--version")
    ap.add_argument("--models", type=Path, action="append")
    ap.add_argument("--skip-llm", action="store_true")
    ap.add_argument("--notes", type=Path)
    ap.add_argument("--part-size", type=int, metavar="MB")
    a = ap.parse_args(argv)
    if a.verify:
        latest = a.site / "latest.json"
        problems = verify(a.site, latest.read_text(encoding="utf-8")) if latest.exists() else [f"latest.json이 없습니다: {a.site}"]
        print("검증 통과" if not problems else "검증 실패:\n- " + "\n- ".join(problems))
        return 1 if problems else 0
    if not a.key or not a.key_id:
        ap.error("--key와 --key-id가 필요합니다.")
    key = _key(a)
    site = Site(a.site, a.part_size * MB if a.part_size else None)
    _publish(site, _body(site, a, key), key, a.key_id)
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):  # Windows 콘솔(cp1252 등)에서도 한글을 낸다
        _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
