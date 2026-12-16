"""Native Windows companion; OBS owns its whole process tree and stdin pipe."""
import argparse
import contextlib
import ctypes
from ctypes import wintypes
import msvcrt
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import threading

import qrcode

from native_voice import provision_voice
from native_argos import maintain, supported, verified
from argos_overlay import cached, publish
from supervise_macos import Links, local_transport_check, persisted_http_port, run, status, urls


def binding(ip, host, http, pcm, key, *, fixture=False):
    if not 1 <= pcm <= 65535 or pcm == http:
        raise ValueError("Invalid PCM port")
    if fixture:
        if ip != "127.0.0.1" or not 1 <= http <= 65535 or not re.fullmatch("[0-9a-f]{32}", key):
            raise ValueError("Fixture bindings must be on loopback")
        url = f"http://127.0.0.1:{http}/?key={key}"
        return Links(http, url, url)
    return urls(ip, host, http, key)


def ensure_free(ip, http, pcm):
    # The Rust kernel binds remain authoritative if a competitor races us.
    with contextlib.ExitStack() as stack:
        for address in ((ip, http), ("127.0.0.1", pcm)):
            bound = stack.enter_context(socket.socket())
            bound.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            bound.bind(address)


class Generation:
    """Keep the direct child and every one of its descendants in an exact job."""
    def __init__(self, argv, env, log):
        k = ctypes.WinDLL("kernel32", use_last_error=True)

        class Basic(ctypes.Structure):
            _fields_ = [("proc", ctypes.c_int64), ("job", ctypes.c_int64), ("flags", wintypes.DWORD),
                        ("min", ctypes.c_size_t), ("max", ctypes.c_size_t), ("active", wintypes.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("class_", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process", ctypes.c_size_t),
                        ("job", ctypes.c_size_t), ("peak", ctypes.c_size_t), ("peakjob", ctypes.c_size_t)]

        signatures = {
            "CreateJobObjectW": (wintypes.HANDLE, (ctypes.c_void_p,wintypes.LPCWSTR)),
            "SetInformationJobObject": (wintypes.BOOL,(wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD)),
            "AssignProcessToJobObject": (wintypes.BOOL,(wintypes.HANDLE,wintypes.HANDLE)),
            "CloseHandle": (wintypes.BOOL,(wintypes.HANDLE,)),
        }
        for name,(result,args) in signatures.items():
            fn = getattr(k,name)
            fn.restype,fn.argtypes=result,args
        self.api=k
        self.job=k.CreateJobObjectW(None,None)
        self.child=None
        info=Extended()
        info.basic.flags=0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        try:
            if not self.job or not k.SetInformationJobObject(self.job,9,ctypes.byref(info),ctypes.sizeof(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            self.child=subprocess.Popen(argv,env={**env,"OBS_LAN_PILOT_WINDOWS_GATE":"1"},
                                        stdin=subprocess.PIPE,stdout=log,stderr=log,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
            # The Rust process blocks on stdin before creating or binding anything.
            if not k.AssignProcessToJobObject(self.job,int(self.child._handle)):
                raise ctypes.WinError(ctypes.get_last_error())
            self.child.stdin.write(b"!")
            self.child.stdin.flush()
        except BaseException:
            self.stop()
            raise

    def poll(self):
        return self.child.poll()

    def stop(self):
        if self.child is not None:
            with contextlib.suppress(OSError):
                self.child.stdin.close()
            try:
                self.child.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                if self.job:
                    self.api.CloseHandle(self.job)
                    self.job=None
                # Fallback for a child whose job failed to attach before the gate.
                if self.child.poll() is None:
                    self.child.kill()
                self.child.wait(timeout=2)
        if self.job:
            self.api.CloseHandle(self.job)
            self.job=None


def argos_inputs(runtime, state, *, available=supported):
    lock = runtime / "bootstrap/windows-x64-argos-extra.lock"
    model = state / "argos-v1" / "argos-es-en-1.9"
    if lock.is_file():
        return model, state / "argos-overlay", lock
    return (model, None, None) if available() else None


def argos_monitor(work, inputs, stop, *, fixture=False):
    model, overlay, lock = inputs
    if fixture:
        (work/"fixture-argos-observer").touch()
    def report(directory, value):
        with contextlib.suppress(OSError):
            (directory/"argos-progress").unlink(missing_ok=True)
        status(directory, value, "argos")
    def progress(stage):
        try:
            raw = (stage/"progress").read_text(encoding="ascii")
            phase, _, n = raw.partition(":")
            messages = {"dependencies": "Verificando dependencias", "cache": "Revisando cache",
                        "checksum": "Verificando descarga", "extracting": "Extrayendo modelo",
                        "validating": "Validando modelo"}
            if phase in ("download-1", "download-2") and n.isascii() and n.isdecimal():
                percent = min(100, int(n) * 100 // 285208831)
                message = f"Descargando modelo: {percent}% (servidor {phase[-1]}/2)"
            else:
                message = messages.get(phase)
            if message:
                out = work/"argos-progress"
                previous = out.read_text(encoding="ascii") if out.exists() else ""
                if message != previous:
                    temp = work/"argos-progress.tmp"
                    temp.write_text(message, encoding="ascii")
                    os.replace(temp, out)
            return raw if message else None
        except (OSError, ValueError):
            return None
    def diagnostic(message):
        with (work/"argos.log").open("ab") as log:
            log.write((message+"\n").encode("ascii"))
    def prepared(path):
        if not verified(path):
            return False
        if overlay is not None:
            site = cached(overlay, lock)
            if site is None or stop.is_set():
                return False
            publish(work, site)
        return True
    def spawn(stage):
        script = Path(__file__).with_name("native_argos.py")
        bootstrap = (
            "import sys,runpy,pathlib; "
            "assert sys.stdin.buffer.read(1)==b'!'; path=sys.argv.pop(1); "
            "sys.path.insert(0,str(pathlib.Path(path).parent)); runpy.run_path(path,run_name='__main__')"
        )
        argv = [sys.executable,"-E","-s","-B","-c",bootstrap,script,model,stage]
        if overlay is not None:
            argv.extend(["--overlay",overlay,"--wheel-lock",lock])
        archive = (os.environ.get("ONLY_CI_ARGOS_ARCHIVE") if fixture else None)
        argv.extend(["--archive-cache", archive or model.parent.parent / "argos-archive"])
        with (work/"argos.log").open("ab") as log:
            task = Generation(argv,dict(os.environ),log)
        if fixture:
            (work/"argos-helper").write_text(str(task.child.pid),encoding="ascii")
        return task
    try:
        maintain(work,model,stop.is_set,spawn,lambda child:child.stop(),stop.wait,
                 report,validate=prepared,read_progress=progress,diagnostic=diagnostic)
    except (OSError, ValueError):
        report(work,"failed")


def live(args):
    work=args.run.resolve()
    runtime=args.runtime.resolve()
    base=work.parent
    stop=threading.Event()
    def monitor():
        with contextlib.suppress(OSError):
            while os.read(0,256):
                pass
        stop.set()
    threading.Thread(target=monitor,daemon=True).start()
    with (base/"native-radio.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            status(work,"occupied")
            return
        fixture=args.fixture
        http,pcm=(int(os.environ["ONLY_CI_HTTP"]),int(os.environ["OBS_LAN_PILOT_PCM_PORT"])) if fixture else (8765,8766)
        if not fixture:
            http=persisted_http_port(base, http)
        key=secrets.token_hex(16)
        host=socket.gethostname().split(".",1)[0]
        try:
            if fixture:
                ip="127.0.0.1"
            else:
                with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:
                    probe.connect(("192.0.2.1",9))  # Query route; sends no payload.
                    ip=probe.getsockname()[0]
            links=binding(ip,host,http,pcm,key,fixture=fixture)
        except (OSError,ValueError):
            status(work,"no-network")
            return
        try:
            ensure_free(ip,http,pcm)
        except OSError:
            status(work,"occupied")
            return
        voice_cache=base/"voice-ljspeech"
        def voice_child(stage):
            with (work/"voice.log").open("ab") as log:
                return subprocess.Popen([sys.executable,"-E","-s","-B",
                    Path(__file__).with_name("native_voice.py"),voice_cache,"--stage",stage],
                    stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                    creationflags=subprocess.CREATE_NO_WINDOW)
        def tracked_stop(child):
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=2)
        voice=provision_voice(work,voice_cache,stop.is_set,voice_child,tracked_stop,stop.wait,status)
        if not voice:
            return
        models=base/"models"
        models.mkdir(exist_ok=True)
        count=0
        def launch(argv, env, logname):
            nonlocal count
            if fixture:
                count+=1
                argv=list(argv)
                actual_worker=argv[3]
                argv[3]=Path(os.environ.get("ONLY_CI_WINDOWS_OBSERVER",
                                           Path(__file__).with_name("observe_speech.py")))
                env={**env,"ONLY_CI_WORKER_PID":str(work/f"worker-{count}"),
                     "ONLY_CI_WINDOWS_WORKER":str(actual_worker)}
            with (work/logname).open("ab") as log:
                radio=Generation(argv,env,log)
            if fixture:
                (work/f"radio-{count}").write_text(str(radio.child.pid),encoding="ascii")
                (work/"test-url").write_text(links.ip,encoding="ascii")
                if count==1:
                    def suspend_owned():
                        while radio.poll() is None and not stop.wait(.05):
                            if (work/"stop-owned").is_file():
                                # Fixture-only: suspend the live process represented by
                                # our exact open handle; its watchdog must retire the job.
                                api=ctypes.WinDLL("ntdll",use_last_error=True).NtSuspendProcess
                                api.argtypes=(wintypes.HANDLE,)
                                api.restype=wintypes.LONG
                                if api(int(radio.child._handle)) != 0:
                                    raise RuntimeError("Could not suspend the owned fixture")
                                (work/"suspended-owned").touch()
                                return
                    threading.Thread(target=suspend_owned,daemon=True).start()
            return radio
        optional=argos_inputs(runtime,base)
        if fixture:
            (work/"fixture-argos-provider").write_text(
                "overlay" if optional and optional[1] else "installed" if optional else "none")
        observer=None
        if optional:
            observer=threading.Thread(target=argos_monitor,args=(work,optional,stop),
                                      kwargs={"fixture":fixture},daemon=True)
            observer.start()
        def register_service():
            from zeroconf import Error, IPVersion, ServiceInfo, Zeroconf

            # Publish only the chosen LAN interface. The session key stays in
            # the private link and QR, never in multicast records.
            kind = "_http._tcp.local."
            service = ServiceInfo(kind, f"OBS LAN Interpreter ({host[:42]}).{kind}",
                                  server=f"{host}.local.", port=http,
                                  addresses=[socket.inet_aton(ip)], properties={"path": "/"})
            resources = contextlib.ExitStack()
            try:
                zc = Zeroconf(interfaces=[ip], ip_version=IPVersion.V4Only)
                resources.callback(zc.close)
                zc.register_service(service, allow_name_change=True)
                resources.callback(zc.unregister_service, service)
            except (OSError, Error) as error:
                resources.close()
                print(f"mDNS registration failed: {type(error).__name__}", file=sys.stderr, flush=True)
                return None
            return resources.close

        try:
            run(work,host,ip,key,optional[0] if optional else None,runtime/"pilot.exe",Path(sys.executable),
                Path(__file__).with_name("worker_macos.py"),models,voice,stop.is_set,launch,
                local_transport_check,lambda radio: radio.stop(),lambda url, path: qrcode.make(url).save(path),
                os.startfile,stop.wait,pcm_wav=True,external_links=links,pcm_port=pcm,
                announce=not fixture,register_service=register_service,argos_dynamic=True, state_dir=None if fixture else base)
        finally:
            stop.set()
            if observer is not None:
                observer.join(timeout=4.5)
            (work/"argos-ready").unlink(missing_ok=True)
            (work/"argos-overlay").unlink(missing_ok=True)
            (work/"test-url").unlink(missing_ok=True)




if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",required=True,type=Path)
    p.add_argument("--runtime",required=True,type=Path)
    p.add_argument("--fixture",action="store_true")
    parsed=p.parse_args()
    live(parsed)
