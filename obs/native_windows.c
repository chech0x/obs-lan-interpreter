/* Private native Windows OBS companion. Only exact owned children enter the job. */
#include <windows.h>
#include <stdbool.h>
#include <wchar.h>
#include <stdio.h>
#include <string.h>
#include "native_macos.h" /* platform-neutral companion surface */

#define PATH_CAP 2048
static SRWLOCK lock = SRWLOCK_INIT;
static HANDLE child, writer, job;
static bool attempted;
static WCHAR run_dir[PATH_CAP], radio[PATH_CAP], qr[PATH_CAP], retry[PATH_CAP], runtime_status[PATH_CAP];
static WCHAR argos_state[PATH_CAP], argos_progress[PATH_CAP], argos_marker[PATH_CAP], argos_request[PATH_CAP];
static char setting[PATH_CAP*3], ready[PATH_CAP*3], model[PATH_CAP*3];
static const char *failure;
static const char argos_available[] = "Argos ES a EN: opcional, descarga del modelo y sus dependencias";
static const char argos_failed[] = "Argos: no se pudo preparar; Whisper sigue activo";
static const char voice_error[] = "Radio: no se pudo preparar la voz inglesa";

static bool join(WCHAR *out, const WCHAR *dir, const WCHAR *leaf) {
    return _snwprintf_s(out, PATH_CAP, _TRUNCATE, L"%ls\\%ls", dir, leaf) >= 0;
}
static bool private_directory(const WCHAR *path) {
    if (!CreateDirectoryW(path, NULL) && GetLastError() != ERROR_ALREADY_EXISTS) return false;
    DWORD a = GetFileAttributesW(path);
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY) &&
        !(a & FILE_ATTRIBUTE_REPARSE_POINT);
}
static bool utf_path(char *out, const WCHAR *root, const WCHAR *name) {
    WCHAR path[PATH_CAP];
    return join(path, root, name) &&
        WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, path, -1, out, PATH_CAP*3, NULL, NULL);
}

static bool paths(WCHAR *log) {
    WCHAR local[PATH_CAP], state[PATH_CAP], leaf[120];
    DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", local, PATH_CAP);
    if (!n || n >= PATH_CAP || !join(state, local, L"OBS LAN Interpreter") ||
        !private_directory(state)) return false;
    if (_snwprintf_s(leaf, 120, _TRUNCATE, L"native.%lu.%llu",
                    (unsigned long)GetCurrentProcessId(), (unsigned long long)GetTickCount64()) < 0 ||
        !join(run_dir, state, leaf) || !CreateDirectoryW(run_dir,NULL)) return false;
    return join(log,run_dir,L"native.log") && join(radio,run_dir,L"radio.json") &&
        join(qr,run_dir,L"show-qr") && join(retry,run_dir,L"retry-voice") &&
        join(runtime_status,run_dir,L"runtime.json") &&
        join(argos_state,run_dir,L"argos.json") && join(argos_progress,run_dir,L"argos-progress") &&
        join(argos_marker,run_dir,L"argos-ready") &&
        join(argos_request,run_dir,L"prepare-argos") &&
        utf_path(setting,run_dir,L"settings.json") && utf_path(ready,run_dir,L"ready") &&
        utf_path(model,run_dir,L"model.json");
}

bool lan_native_start(const char *runtime) {
    AcquireSRWLockExclusive(&lock);
    if (attempted) {
        bool started = child && WaitForSingleObject(child,0) == WAIT_TIMEOUT;
        ReleaseSRWLockExclusive(&lock);
        return started;
    }
    attempted = true;
    WCHAR root[PATH_CAP], program[PATH_CAP], script[PATH_CAP], owner[PATH_CAP], log[PATH_CAP], cmd[PATH_CAP*5];
    HANDLE log_file = INVALID_HANDLE_VALUE, reader = NULL;
    PPROC_THREAD_ATTRIBUTE_LIST attr = NULL;
    BOOL attrs_ready = FALSE;
    PROCESS_INFORMATION pi = {0};
    bool ok = false;
    if (!runtime || !MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,runtime,-1,root,PATH_CAP) ||
        !join(program,root,L"python\\python.exe") || !join(script,root,L"scripts\\supervise_windows.py") ||
        !join(owner,root,L"windows-owner.exe") || GetFileAttributesW(script)==INVALID_FILE_ATTRIBUTES) {
        failure="Radio: paquete local incompleto";
        goto cleanup;
    }
    bool thin=GetFileAttributesW(owner)!=INVALID_FILE_ATTRIBUTES;
    if (thin) wcscpy_s(program,PATH_CAP,owner);
    if (GetFileAttributesW(program)==INVALID_FILE_ATTRIBUTES) {
        failure="Radio: paquete local incompleto";
        goto cleanup;
    }
    if (!paths(log)) goto cleanup;
    SECURITY_ATTRIBUTES inherit={sizeof(inherit),NULL,TRUE};
    if (!CreatePipe(&reader,&writer,&inherit,0) || !SetHandleInformation(writer,HANDLE_FLAG_INHERIT,0)) goto cleanup;
    log_file=CreateFileW(log,FILE_APPEND_DATA,FILE_SHARE_READ|FILE_SHARE_WRITE,&inherit,OPEN_ALWAYS,FILE_ATTRIBUTE_NORMAL,NULL);
    if (log_file==INVALID_HANDLE_VALUE) goto cleanup;
    job=CreateJobObjectW(NULL,NULL);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits={0};
    limits.BasicLimitInformation.LimitFlags=JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!job || !SetInformationJobObject(job,JobObjectExtendedLimitInformation,&limits,sizeof(limits))) goto cleanup;
    SIZE_T bytes=0;
    InitializeProcThreadAttributeList(NULL,1,0,&bytes);
    attr=HeapAlloc(GetProcessHeap(),0,bytes);
    if (!attr || !InitializeProcThreadAttributeList(attr,1,0,&bytes)) goto cleanup;
    attrs_ready=TRUE;
    HANDLE inherited[2]={reader,log_file};
    if (!UpdateProcThreadAttribute(attr,0,PROC_THREAD_ATTRIBUTE_HANDLE_LIST,inherited,sizeof(inherited),NULL,NULL)) goto cleanup;
    STARTUPINFOEXW si={0};
    si.StartupInfo.cb=sizeof(si);
    si.StartupInfo.dwFlags=STARTF_USESTDHANDLES;
    si.StartupInfo.hStdInput=reader;
    si.StartupInfo.hStdOutput=log_file;
    si.StartupInfo.hStdError=log_file;
    si.lpAttributeList=attr;
    const WCHAR *pattern=thin?L"\"%ls\" --run \"%ls\" --runtime \"%ls\"":
        L"\"%ls\" -E -s -B \"%ls\" --run \"%ls\" --runtime \"%ls\"";
    int formatted=thin?_snwprintf_s(cmd,PATH_CAP*5,_TRUNCATE,pattern,program,run_dir,root):
        _snwprintf_s(cmd,PATH_CAP*5,_TRUNCATE,pattern,program,script,run_dir,root);
    if (formatted<0) goto cleanup;
#ifdef OBS_LAN_NATIVE_WINDOWS_TEST
    if (GetEnvironmentVariableW(L"ONLY_CI_HTTP",NULL,0) > 0 &&
        wcsncat_s(cmd,PATH_CAP*5,L" --fixture",_TRUNCATE)) goto cleanup;
#endif
    if (!CreateProcessW(program,cmd,NULL,NULL,TRUE,
                       EXTENDED_STARTUPINFO_PRESENT|CREATE_NO_WINDOW|CREATE_SUSPENDED,
                       NULL,root,&si.StartupInfo,&pi)) goto cleanup;
    if (!AssignProcessToJobObject(job,pi.hProcess) || ResumeThread(pi.hThread)==(DWORD)-1) goto cleanup;
    child=pi.hProcess;
    ok=true;
cleanup:
    if (pi.hThread) CloseHandle(pi.hThread);
    if (!ok && pi.hProcess) { TerminateProcess(pi.hProcess,1); CloseHandle(pi.hProcess); }
    if (attrs_ready) DeleteProcThreadAttributeList(attr);
    if (attr) HeapFree(GetProcessHeap(),0,attr);
    if (reader) CloseHandle(reader);
    if (log_file!=INVALID_HANDLE_VALUE) CloseHandle(log_file);
    if (!ok) {
        if (writer) { CloseHandle(writer); writer=NULL; }
        if (job) { CloseHandle(job); job=NULL; }
        if (!failure) failure="Radio: no se pudo iniciar el motor local";
    }
    ReleaseSRWLockExclusive(&lock);
    return ok;
}

#ifdef OBS_LAN_WINDOWS_DOCK
bool lan_windows_private_dir(wchar_t *out, size_t cap) {
    AcquireSRWLockShared(&lock);
    bool ok = out && cap && run_dir[0] && child &&
        WaitForSingleObject(child, 0) == WAIT_TIMEOUT && wcscpy_s(out, cap, run_dir) == 0;
    ReleaseSRWLockShared(&lock);
    return ok;
}
#endif

const char *lan_native_path(const char *name) {
    if (!strcmp(name,"OBS_LAN_PILOT_SETTINGS")) return setting;
    if (!strcmp(name,"OBS_LAN_PILOT_READY")) return ready;
    if (!strcmp(name,"OBS_LAN_PILOT_MODEL_STATE")) return model;
    return NULL;
}
const char *lan_native_status(void) {
    if (failure) return failure;
    FILE *f=radio[0] ? _wfopen(radio,L"rb") : NULL;
    if (!f) {
        f=runtime_status[0] ? _wfopen(runtime_status,L"rb") : NULL;
        if (!f) return "Radio: preparando motor local";
        char progress[512]={0};
        (void)fgets(progress,sizeof(progress),f);
        fclose(f);
        if (strstr(progress,"\"error\"")) return "Radio: fallo preparando motor local";
        if (strstr(progress,"\"downloading\"")) return "Radio: descargando componentes del motor local";
        if (strstr(progress,"\"verifying\"")) return "Radio: verificando componentes del motor local";
        if (strstr(progress,"\"installing\"")) return "Radio: instalando componentes del motor local";
        return "Radio: preparando motor local";
    }
    char buf[128]={0};
    (void)fgets(buf,sizeof(buf),f);
    fclose(f);
    if (strstr(buf,"\"ready\"")) return "Radio: QR disponible";
    if (strstr(buf,"\"recovering\"")) return "Radio: reconectando en el mismo enlace";
    if (strstr(buf,"\"voice-error\"")) return voice_error;
    if (strstr(buf,"\"preparing-voice\"")) return "Radio: preparando voz inglesa de Piper";
    if (strstr(buf,"\"occupied\"")) return "Radio: puerto ocupado; no se modifica el otro servicio";
    if (strstr(buf,"\"no-network\"")) return "Radio: falta una red local privada";
    if (strstr(buf,"\"unavailable\"")) return "Radio: no disponible";
    if (strstr(buf,"\"stopped\"")) return "Radio: detenida";
    return "Radio: iniciando";
}
static bool marker(const WCHAR *path) {
    HANDLE f=CreateFileW(path,GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
    if (f==INVALID_HANDLE_VALUE) return false;
    CloseHandle(f);
    return true;
}
bool lan_native_qr(void) {return qr[0] && !strcmp(lan_native_status(),"Radio: QR disponible") && marker(qr);}
bool lan_native_voice_error(void) {return lan_native_status()==voice_error;}
bool lan_native_retry_voice(void) {return retry[0] && lan_native_voice_error() && marker(retry);}
bool lan_native_argos(void) {
    DWORD attr = argos_marker[0] ? GetFileAttributesW(argos_marker) : INVALID_FILE_ATTRIBUTES;
    return attr != INVALID_FILE_ATTRIBUTES && !(attr & (FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT));
}
const char *lan_native_argos_status(void) {
    FILE *f=argos_state[0] ? _wfopen(argos_state,L"rb") : NULL;
    if (!f) return "";
    char buf[128]={0};
    (void)fgets(buf,sizeof(buf),f);
    fclose(f);
    if (strstr(buf,"\"available\"")) return argos_available;
    if (strstr(buf,"\"failed\"")) return argos_failed;
    if (strstr(buf,"\"downloading\"")) {
        static _Thread_local char detail[128];
        char phase[72] = {0};
        FILE *progress = argos_progress[0] ? _wfopen(argos_progress,L"rb") : NULL;
        if (progress) {
            (void)fgets(phase,sizeof(phase),progress);
            fclose(progress);
        }
        if (phase[0]) {
            snprintf(detail,sizeof(detail),"Argos: %s; Whisper sigue activo",phase);
            return detail;
        }
        return "Argos: preparando en segundo plano; Whisper sigue activo";
    }
    if (strstr(buf,"\"ready\"")) return "Argos: listo para traducir de español a inglés";
    if (strstr(buf,"\"unsupported\"")) return "Argos: dependencias opcionales no disponibles";
    return "";
}
bool lan_native_argos_can_prepare(void) {
    const char *state=lan_native_argos_status();
    return state==argos_available || state==argos_failed;
}
bool lan_native_argos_prepare(void) {
    return argos_request[0] && lan_native_argos_can_prepare() && marker(argos_request);
}
void lan_native_stop(void) {
    AcquireSRWLockExclusive(&lock);
    if (writer) { CloseHandle(writer); writer=NULL; }
    if (child) {
        if (WaitForSingleObject(child,4500)==WAIT_TIMEOUT && job) {
            TerminateJobObject(job,1);
            WaitForSingleObject(child,1500);
        }
        CloseHandle(child); child=NULL;
    }
    if (job) { CloseHandle(job); job=NULL; }
    ReleaseSRWLockExclusive(&lock);
}
