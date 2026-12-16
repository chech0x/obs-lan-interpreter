"""Optional CUDA loading for CPython 3.12/Win64; the ordinary worker stays CPU-only."""
import ctypes
from dataclasses import dataclass
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys

EXTENSION = "_pywhispercpp.cp312-win_amd64.pyd"
MODULE = "_pywhispercpp"
CUDA = ("cudart64_12.dll", "cublas64_12.dll", "cublasLt64_12.dll")
_DLL_HANDLE = None


MANIFEST = "cuda-capabilities.json"
RECEIPT = "extension.sha256"
# Five CUDA architectures plus forward-compatible PTX take about 640 MiB unpacked.
MAX_CUDA_EXTENSION_BYTES = 768 * 1024 * 1024


@dataclass(frozen=True)
class CudaArtifact:
    path: Path
    abi_major: int
    sass: tuple[int, ...]
    ptx: tuple[int, ...]

    def choose_device(self, devices):
        devices = tuple(devices)
        for ordinal, arch in devices:
            if arch in self.sass:
                return ordinal
        for ordinal, arch in devices:
            if any(arch >= target for target in self.ptx):
                return ordinal
        return None


def _architectures(value):
    if not isinstance(value, list) or not all(
        isinstance(arch, str) and re.fullmatch(r"[1-9][0-9]{1,2}", arch)
        for arch in value
    ) or len(set(value)) != len(value):
        raise ValueError("Invalid CUDA architecture inventory")
    return tuple(map(int, value))


def validate_inventory(digest, receipt, manifest):
    if receipt.decode("ascii").strip() != digest + "  " + EXTENSION:
        raise ValueError("CUDA extension integrity check failed")
    config = json.loads(manifest)
    if not isinstance(config, dict) or set(config) != {
        "schema_version", "cuda_abi_major", "sass", "ptx", "extension_sha256"
    } or type(config["schema_version"]) is not int or config["schema_version"] != 1 or \
       type(config["cuda_abi_major"]) is not int or config["cuda_abi_major"] != 12 or \
       config["extension_sha256"] != digest:
        raise ValueError("Invalid CUDA capability receipt")
    sass, ptx = _architectures(config["sass"]), _architectures(config["ptx"])
    if not sass and not ptx:
        raise ValueError("CUDA build declares no supported architectures")
    return config["cuda_abi_major"], sass, ptx


def verified_extension(root):
    path, receipt, manifest = (root / name for name in (EXTENSION, RECEIPT, MANIFEST))
    for item in (root, path, receipt, manifest):
        st = item.lstat()
        if getattr(st, "st_file_attributes", 0) & 0x400 or item.is_symlink():
            raise ValueError("GPU resources must not be reparse points")
    for item, limit in ((path, MAX_CUDA_EXTENSION_BYTES), (receipt, 256), (manifest, 4096)):
        if not item.is_file() or not 0 < item.stat().st_size < limit:
            raise ValueError("Invalid CUDA extension inventory")
    with path.open("rb") as data:
        actual = hashlib.file_digest(data, "sha256").hexdigest()
    return CudaArtifact(path, *validate_inventory(actual, receipt.read_bytes(), manifest.read_bytes()))


def find_runtime(env, *, abi_major):
    """Look only in explicitly configured or canonical NVIDIA Toolkit directories."""
    configured = [env.get("OBS_LAN_CUDA_PATH"), env.get("CUDA_PATH")]
    configured.extend(env[key] for key in sorted(env) if key.startswith(f"CUDA_PATH_V{abi_major}_"))
    candidates = [Path(value) / "bin" for value in configured if value and Path(value).is_absolute()]
    program_files = env.get("ProgramW6432") or env.get("ProgramFiles")
    if program_files and Path(program_files).is_absolute():
        home = Path(program_files) / "NVIDIA GPU Computing Toolkit" / "CUDA"
        versions = []
        for path in home.glob(f"v{abi_major}.*"):
            match = re.fullmatch(rf"v{abi_major}\.(\d+)(?:\.(\d+))?", path.name)
            if match:
                versions.append((tuple(int(part or 0) for part in match.groups()), path))
        candidates.extend(path / "bin" for _, path in sorted(versions, reverse=True))
    for candidate in candidates:
        if all((candidate / dll).is_file() for dll in CUDA):
            return candidate
    raise FileNotFoundError(f"No configured NVIDIA CUDA {abi_major} runtime contains all required DLLs")


def cuda_devices(driver):
    for func,args in [
        (driver.cuInit, [ctypes.c_uint]),
        (driver.cuDeviceGetCount, [ctypes.POINTER(ctypes.c_int)]),
        (driver.cuDeviceGet, [ctypes.POINTER(ctypes.c_int),ctypes.c_int]),
        (driver.cuDeviceComputeCapability, [ctypes.POINTER(ctypes.c_int),ctypes.POINTER(ctypes.c_int),ctypes.c_int]),
    ]:
        func.argtypes,func.restype=args,ctypes.c_int
    devices=ctypes.c_int()
    if driver.cuInit(0) or driver.cuDeviceGetCount(ctypes.byref(devices)):
        raise RuntimeError("CUDA driver unavailable")
    for index in range(devices.value):
        device, major, minor = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
        if (driver.cuDeviceGet(ctypes.byref(device),index)==0 and
            driver.cuDeviceComputeCapability(ctypes.byref(major),ctypes.byref(minor),device.value)==0 and
            major.value > 0 and 0 <= minor.value <= 9):
            yield index, major.value * 10 + minor.value


def select(root, *, probe=False, report=lambda reason:None):
    """Select the verified extension before importing any existing CPU binding."""
    global _DLL_HANDLE
    if os.name!="nt" or (not probe and os.environ.get("OBS_LAN_WHISPER_GPU")!="cuda"):
        return None
    if MODULE in sys.modules or sys.version_info[:2]!=(3,12) or ctypes.sizeof(ctypes.c_void_p)!=8:
        print("Whisper CUDA unavailable at startup; using CPU",file=sys.stderr,flush=True)
        report("loader")
        return None
    try:
        reason = "backend"
        artifact = verified_extension(root)
        reason = "device"
        driver = ctypes.WinDLL("nvcuda.dll", winmode=0x800)  # Only from System32.
        device = artifact.choose_device(cuda_devices(driver))
        if device is None:
            raise RuntimeError("No NVIDIA GPU matches the CUDA artifact")
        reason = "libraries"
        toolkit = find_runtime(os.environ, abi_major=artifact.abi_major)
        reason = "loader"
        _DLL_HANDLE=os.add_dll_directory(str(toolkit))
        spec=importlib.util.spec_from_file_location(MODULE, artifact.path)
        if not spec or not spec.loader:
            raise ImportError("Could not resolve CUDA extension loader")
        dynamic=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dynamic)
        sys.modules[MODULE]=dynamic
        report("ready")
        return device
    except (OSError,ValueError,RuntimeError,ImportError,KeyError) as exc:
        if _DLL_HANDLE is not None:
            _DLL_HANDLE.close()
            _DLL_HANDLE=None
        report(reason)
        print(f"Whisper CUDA unavailable ({type(exc).__name__}); using CPU",file=sys.stderr,flush=True)
        return None


def create_model(weights, model_class, device, **params):
    if device is not None:
        try:
            import _pywhispercpp as binding
            lines=[]
            def note(level,message):
                # Keep the original upstream diagnostic, capture only backend evidence.
                text=str(message)
                if len(lines)<96 and "backend" in text:
                    lines.append(text)
                print(text,end="",file=sys.stderr,flush=True)
            binding.whisper_log_set(note)
            try:
                model=model_class(str(weights),context_params={"use_gpu":True,"gpu_device":device},**params)
            finally:
                binding.whisper_log_set(None)
            if any(re.search(r"using CUDA[0-9]+ backend", line) for line in lines):
                print("Whisper backend: CUDA verified",file=sys.stderr,flush=True)
                model.obs_active_backend = "cuda"
                return model
            del model
        except (RuntimeError,ValueError,OSError,ImportError,AttributeError) as exc:
            print(f"Whisper GPU model fallback ({type(exc).__name__})",file=sys.stderr,flush=True)
    print("Whisper backend: CPU",file=sys.stderr,flush=True)
    return model_class(str(weights),context_params={"use_gpu":False},**params)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "bootstrap/cuda-extension"
    raise SystemExit(0 if select(root, probe=True, report=print) is not None else 1)
