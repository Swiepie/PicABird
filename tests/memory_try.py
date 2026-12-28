"""Temporary: which way gives the memory back on this computer."""
import ctypes, gc, os, re, subprocess, sys, time
import numpy as np
import onnxruntime as ort
from picabird import recognise, spot
from tests.memory_check import memory

def regions(title):
    if sys.platform == "darwin":
        text = subprocess.check_output(["vmmap", "--summary", str(os.getpid())], text=True)
        print(title, *[l for l in text.splitlines() if re.search(r"footprint|MALLOC|VM_ALLOC|mapped|REGION|VIRTUAL|zone|Zone", l)], sep="\n   ")

way = sys.argv[1]
options = ort.SessionOptions()
if "noarena" in way:
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
if "noprepack" in way:
    options.add_session_config_entry("session.disable_prepacking", "1")
if "one" in way:
    options.intra_op_num_threads = 1
feeds = [(spot.MODEL, 384), (recognise.FOLDER / "birder.onnx", 336)]
line = [f"start {memory():.0f}"]
for turn in range(2):
    sessions = [ort.InferenceSession(path, options, providers=["CPUExecutionProvider"]) for path, _ in feeds]
    line.append(f"open {memory():.0f}")
    begin = time.monotonic()
    for _ in range(6):
        for one, (_, size) in zip(sessions, feeds):
            one.run(None, {one.get_inputs()[0].name: np.random.rand(1, 3, size, size).astype("float32")})
    line.append(f"ran {memory():.0f} ({time.monotonic() - begin:.1f} s)")
    del sessions, one
    gc.collect()
    line.append(f"closed {memory():.0f}")
    if sys.platform == "darwin":
        lib = ctypes.CDLL(None)
        lib.malloc_zone_pressure_relief.restype = ctypes.c_size_t
        lib.malloc_zone_pressure_relief.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        line.append(f"relief {lib.malloc_zone_pressure_relief(None, 0) / 2**20:.0f} -> {memory():.0f}")
    elif sys.platform == "win32":
        ctypes.CDLL("ucrtbase")._heapmin()
        line.append(f"heapmin {memory():.0f}")
    time.sleep(5)
    line.append(f"5 s {memory():.0f}")
print(f"TRY {way}:", ", ".join(line), flush=True)
regions(way)
