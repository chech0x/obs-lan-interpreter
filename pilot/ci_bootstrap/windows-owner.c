/* Windows x64 thin first-run launcher; the OBS-owned Job contains every child. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdbool.h>
#include <wchar.h>
#include <stdint.h>
#include <string.h>
#define CAP 2048
#define TEXTCAP 8192

static bool join(WCHAR *out, const WCHAR *dir, const WCHAR *leaf) {
    return _snwprintf_s(out,CAP,_TRUNCATE,L"%ls\\%ls",dir,leaf)>=0;
}
static bool gone(void) {
    return !PeekNamedPipe(GetStdHandle(STD_INPUT_HANDLE),NULL,0,NULL,NULL,NULL);
}
static int wait_child(HANDLE child, DWORD timeout, bool cancel) {
    ULONGLONG deadline=GetTickCount64()+timeout;
    bool stopped=false;
    DWORD wait;
    do {
        wait=WaitForSingleObject(child,100);
        if (wait!=WAIT_TIMEOUT) break;
        if (cancel && gone()) stopped=true;
    } while (!stopped && GetTickCount64()<deadline);
    if (wait!=WAIT_OBJECT_0) {
        TerminateProcess(child,1);
        WaitForSingleObject(child,1500);
        return stopped?2:3;
    }
    DWORD code;
    return GetExitCodeProcess(child,&code) && code==0?0:4;
}
static bool spawn(const WCHAR *app, WCHAR *cmd, const WCHAR *root, HANDLE in, HANDLE out, HANDLE err,
                  PROCESS_INFORMATION *p) {
    SIZE_T n=0;
    InitializeProcThreadAttributeList(NULL,1,0,&n);
    PPROC_THREAD_ATTRIBUTE_LIST attrs=HeapAlloc(GetProcessHeap(),0,n);
    if (!attrs) return false;
    bool initialized=InitializeProcThreadAttributeList(attrs,1,0,&n);
    HANDLE handles[3]={in,out,err};
    SIZE_T used=out==err?2:3;
    STARTUPINFOEXW s={0};
    s.StartupInfo.cb=sizeof(s);
    s.StartupInfo.dwFlags=STARTF_USESTDHANDLES;
    s.StartupInfo.hStdInput=in;
    s.StartupInfo.hStdOutput=out;
    s.StartupInfo.hStdError=err;
    s.lpAttributeList=attrs;
    bool ok=initialized && UpdateProcThreadAttribute(attrs,0,PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                                      handles,used*sizeof(HANDLE),NULL,NULL) &&
        CreateProcessW(app,cmd,NULL,NULL,TRUE,EXTENDED_STARTUPINFO_PRESENT|CREATE_NO_WINDOW,
                       NULL,root,&s.StartupInfo,p);
    if (initialized) DeleteProcThreadAttributeList(attrs);
    HeapFree(GetProcessHeap(),0,attrs);
    if (ok) CloseHandle(p->hThread);
    return ok;
}
/* Captured stdout may contain exactly one UTF-8 executable path. */
static bool read_python(HANDLE read, WCHAR *path, const WCHAR *cache) {
    char bytes[TEXTCAP]; DWORD got=0, avail=0;
    if (!PeekNamedPipe(read,NULL,0,NULL,&avail,NULL) || !avail || avail>=sizeof(bytes) ||
        !ReadFile(read,bytes,avail,&got,NULL) || got!=avail || memchr(bytes,0,got)) return false;
    bytes[got]=0;
    while (got && (bytes[got-1]=='\r' || bytes[got-1]=='\n')) bytes[--got]=0;
    if (!got || strchr(bytes,'\r') || strchr(bytes,'\n') ||
        !MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,bytes,-1,path,CAP)) return false;
    WCHAR absolute[CAP];
    DWORD n=GetFullPathNameW(path,CAP,absolute,NULL);
    size_t prefix=wcslen(cache), len=wcslen(path);
    if (!n || n>=CAP || _wcsicmp(path,absolute) || len<=prefix+18 ||
        _wcsnicmp(path,cache,prefix) || path[prefix]!=L'\\' ||
        _wcsicmp(path+len-18,L"\\python\\python.exe")) return false;
    DWORD attr=GetFileAttributesW(path);
    return attr!=INVALID_FILE_ATTRIBUTES && !(attr&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT));
}
int wmain(int argc, WCHAR **argv) {
    const WCHAR *fixture_args=L"";
#ifdef OBS_LAN_NATIVE_WINDOWS_TEST
    if (argc==6 && !wcscmp(argv[5],L"--fixture")) fixture_args=L" --fixture";
    else if (argc!=5) return 2;
#else
    if (argc!=5) return 2;
#endif
    if (wcscmp(argv[1],L"--run") || wcscmp(argv[3],L"--runtime")) return 2;
    if (gone()) return 0;
    const WCHAR *run=argv[2], *root=argv[4];
    WCHAR sys[CAP], ps[CAP], launch[CAP], script[CAP], cache[CAP], status[CAP], python[CAP];
    WCHAR command[CAP*6], local[CAP], state[CAP];
    unsigned n=GetSystemDirectoryW(sys,CAP);
    DWORD env=GetEnvironmentVariableW(L"LOCALAPPDATA",local,CAP);
    if (!n || n>=CAP || !env || env>=CAP ||
        !join(state,local,L"OBS LAN Interpreter") || !join(cache,state,L"windows-runtime") ||
        !join(status,run,L"runtime.json") || !join(script,root,L"scripts\\supervise_windows.py") ||
        !join(launch,root,L"bootstrap\\windows-runtime.ps1") ||
        !join(ps,sys,L"WindowsPowerShell\\v1.0\\powershell.exe")) return 2;
    if (_snwprintf_s(command,CAP*6,_TRUNCATE,
             L"\"%ls\" -NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File \"%ls\" -CachePath \"%ls\" -StatusPath \"%ls\"",
             ps,launch,cache,status)<0) return 2;
    SECURITY_ATTRIBUTES inherit={sizeof(inherit),NULL,TRUE};
    HANDLE read=NULL, write=NULL, sink=INVALID_HANDLE_VALUE;
    HANDLE err=GetStdHandle(STD_ERROR_HANDLE);
    if (!CreatePipe(&read,&write,&inherit,16384) || !SetHandleInformation(read,HANDLE_FLAG_INHERIT,0)) return 2;
    sink=CreateFileW(L"NUL",GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE,&inherit,OPEN_EXISTING,0,NULL);
    PROCESS_INFORMATION prep={0};
    if (sink==INVALID_HANDLE_VALUE || !spawn(ps,command,root,sink,write,err,&prep)) {
        fputs("thin owner: cannot launch native runtime preparation\n",stderr);
        return 4;
    }
    CloseHandle(sink);
    int r=wait_child(prep.hProcess,420000,true);
    CloseHandle(prep.hProcess);
    bool verified=!r && read_python(read,python,cache);
    CloseHandle(write); CloseHandle(read);
    if (!verified) {
        if (r!=2) fputs("thin owner: native runtime preparation or path check failed\n",stderr);
        return r?r:4;
    }
    if (gone()) return 0;
    if (_snwprintf_s(command,CAP*6,_TRUNCATE,
        L"\"%ls\" -E -s -B \"%ls\" --run \"%ls\" --runtime \"%ls\"%ls",
        python,script,run,root,fixture_args)<0) return 2;
    PROCESS_INFORMATION worker={0};
    if (!spawn(python,command,root,GetStdHandle(STD_INPUT_HANDLE),GetStdHandle(STD_OUTPUT_HANDLE),err,&worker)) {
        fputs("thin owner: failed starting integrated supervisor\n",stderr);
        return 4;
    }
    DWORD rc=1;
    if (WaitForSingleObject(worker.hProcess,INFINITE)==WAIT_OBJECT_0)
        GetExitCodeProcess(worker.hProcess,&rc);
    CloseHandle(worker.hProcess);
    return (int)rc;
}
