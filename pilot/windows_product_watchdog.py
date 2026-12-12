"""Observe and retire only the exact radio launched by the external Windows test."""
import ctypes
from ctypes import wintypes
from pathlib import Path


class ProcessEntry(ctypes.Structure):
    _fields_=[("dwSize",wintypes.DWORD),("cntUsage",wintypes.DWORD),
              ("th32ProcessID",wintypes.DWORD),("th32DefaultHeapID",ctypes.c_size_t),
              ("th32ModuleID",wintypes.DWORD),("cntThreads",wintypes.DWORD),
              ("th32ParentProcessID",wintypes.DWORD),("pcPriClassBase",wintypes.LONG),
              ("dwFlags",wintypes.DWORD),("szExeFile",wintypes.WCHAR*260)]


class WindowsProcesses:
    def __init__(self):
        self.api=ctypes.WinDLL("kernel32",use_last_error=True)
        for name,restype,argtypes in (
            ("CreateToolhelp32Snapshot",wintypes.HANDLE,(wintypes.DWORD,wintypes.DWORD)),
            ("Process32FirstW",wintypes.BOOL,(wintypes.HANDLE,ctypes.POINTER(ProcessEntry))),
            ("Process32NextW",wintypes.BOOL,(wintypes.HANDLE,ctypes.POINTER(ProcessEntry))),
            ("OpenProcess",wintypes.HANDLE,(wintypes.DWORD,wintypes.BOOL,wintypes.DWORD)),
            ("QueryFullProcessImageNameW",wintypes.BOOL,(wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD))),
            ("TerminateProcess",wintypes.BOOL,(wintypes.HANDLE,wintypes.UINT)),
            ("WaitForSingleObject",wintypes.DWORD,(wintypes.HANDLE,wintypes.DWORD)),
            ("CloseHandle",wintypes.BOOL,(wintypes.HANDLE,)),
        ):
            f=getattr(self.api,name)
            f.restype,f.argtypes=restype,argtypes

    def own_targets(self, owner, binary):
        assert owner.poll() is None, "Owning fixture already stopped"
        snapshot=self.api.CreateToolhelp32Snapshot(2,0)
        if snapshot in (None,ctypes.c_void_p(-1).value):
            raise ctypes.WinError(ctypes.get_last_error())
        parents={}
        entries={}
        row=ProcessEntry()
        row.dwSize=ctypes.sizeof(row)
        try:
            more=self.api.Process32FirstW(snapshot,ctypes.byref(row))
            while more:
                pid=row.th32ProcessID
                parents[pid]=row.th32ParentProcessID
                entries[pid]=row.szExeFile.casefold()
                more=self.api.Process32NextW(snapshot,ctypes.byref(row))
        finally:
            self.api.CloseHandle(snapshot)
        result=[]
        for pid, name in entries.items():
            if name!=binary.name.casefold():
                continue
            node=pid
            seen=set()
            while node and node not in seen and node!=owner.pid:
                seen.add(node)
                node=parents.get(node)
            if node!=owner.pid:
                continue
            # A process named pilot may exist elsewhere. Match the package
            # path, not just the PID/name; use the same held handle to retire it.
            handle=self.api.OpenProcess(0x00101001,False,pid)  # synchronize + query + terminate
            if not handle:
                continue
            buf=ctypes.create_unicode_buffer(1024)
            size=wintypes.DWORD(len(buf))
            if self.api.QueryFullProcessImageNameW(handle,0,buf,ctypes.byref(size)) and Path(buf.value)==binary:
                result.append((pid,handle))
            else:
                self.api.CloseHandle(handle)
        return result

    def read_or_retire(self, owner, binary, *, retire=False):
        result=self.own_targets(owner,binary)
        try:
            if len(result)!=1:
                return None
            pid,handle=result[0]
            if self.api.WaitForSingleObject(handle,0)!=0x102:
                return None
            if retire:
                if owner.poll() is not None:
                    raise RuntimeError("Refusing to retire a process after its isolated owner exited")
                if not self.api.TerminateProcess(handle,81):
                    raise ctypes.WinError(ctypes.get_last_error())
                if self.api.WaitForSingleObject(handle,5000)!=0:
                    raise TimeoutError("Retired test radio leaked its process")
            return pid
        finally:
            for _,handle in result:
                self.api.CloseHandle(handle)
