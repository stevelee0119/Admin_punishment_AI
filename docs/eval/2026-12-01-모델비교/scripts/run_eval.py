"""래퍼: 앱 코드를 고치지 않고 KananaAdapter를 지정 GGUF로 바꿔 평가 스크립트를 실행한다.
사용: python -I run_eval.py <gguf> <script.py> [args...]"""
import os, sys, runpy, threading, time
from pathlib import Path
ROOT = Path("/home/user/admin_punishment_ai")
sys.path.insert(0, str(ROOT / "backend")); sys.path.insert(0, str(ROOT / "scripts"))
gguf = sys.argv[1]; script = sys.argv[2]
from app.inference import kanana as K
from app.inference.base import AdapterStatus

class Patched(K.KananaAdapter):
    def __init__(self, manifest_path=None):
        from llama_cpp import Llama, LlamaRAMCache
        self.lock = threading.Lock(); self.warm = False; self.waiting = 0
        t = time.time()
        self._llm = Llama(model_path=gguf, n_ctx=2048, n_gpu_layers=0, n_threads=4, verbose=False)
        print(f"[wrapper] loaded {Path(gguf).name} in {time.time()-t:.1f}s", file=sys.stderr, flush=True)
        if os.environ.get("NO_RAMCACHE") != "1":
            self._llm.set_cache(LlamaRAMCache(capacity_bytes=512 * 1024 * 1024))
        self._status = AdapterStatus(True, Path(gguf).name, "kanana", None)
K.KananaAdapter = Patched
sys.argv = [script] + sys.argv[3:]
try:
    runpy.run_path(script, run_name="__main__")
except SystemExit as e:
    pass
finally:
    for l in open("/proc/self/status"):
        if l.startswith("VmHWM"): print("[wrapper] peak RSS", l.split(":")[1].strip(), file=sys.stderr, flush=True)
