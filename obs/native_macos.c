/* Keep Darwin's POSIX extensions visible under the fixture's strict C flags. */
#if defined(__APPLE__) && !defined(_DARWIN_C_SOURCE)
#define _DARWIN_C_SOURCE 1
#endif

#include "native_macos.h"
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pid_t child = -1;
static int writer = -1;
static char run[PATH_MAX], settings[PATH_MAX], beat[PATH_MAX], model[PATH_MAX];
static char radio[PATH_MAX], show[PATH_MAX], native_log[PATH_MAX], argos[PATH_MAX];
static char voice_retry[PATH_MAX], argos_request[PATH_MAX], argos_state[PATH_MAX];
static const char argos_available[] = "Argos ES a EN: opcional, descarga del modelo y sus dependencias";
static const char argos_failed[] = "Argos: no se pudo preparar; Whisper sigue activo";
static const char voice_error[] = "Radio: no se pudo preparar la voz inglesa";
#ifdef OBS_LAN_THIN_COMPANION
static char runtime_state[PATH_MAX], runtime_retry[PATH_MAX], runtime_cache[PATH_MAX];
static const char runtime_error[] = "Radio: no se pudo preparar el motor local";
#endif
static bool attempted;
static const char *error_status = NULL;

static bool join(char *out, size_t size, const char *dir, const char *name) {
    int n = snprintf(out, size, "%s/%s", dir, name);
    return n >= 0 && (size_t)n < size;
}

static bool ensure_private_dir(const char *name) {
    struct stat st;
    if (mkdir(name, 0700) && errno != EEXIST) return false;
    return !lstat(name, &st) && S_ISDIR(st.st_mode) &&
           st.st_uid == getuid() && !(st.st_mode & 0077);
}

static bool create_paths(void) {
    const char *home = getenv("HOME");
    char state[PATH_MAX];
    return home && home[0] == '/' &&
           join(state, sizeof(state), home, "Library/Application Support/OBS LAN Interpreter") &&
           ensure_private_dir(state) &&
           join(run, sizeof(run), state, "native.XXXXXXXX") && mkdtemp(run) &&
           join(settings, sizeof(settings), run, "settings.json") &&
           join(beat, sizeof(beat), run, "ready") &&
           join(model, sizeof(model), run, "model.json") &&
           join(radio, sizeof(radio), run, "radio.json") &&
           join(show, sizeof(show), run, "show-qr") &&
           join(native_log, sizeof(native_log), run, "native.log") &&
           join(argos, sizeof(argos), run, "argos-ready") &&
           join(voice_retry, sizeof(voice_retry), run, "retry-voice") &&
           join(argos_request, sizeof(argos_request), run, "prepare-argos") &&
           join(argos_state, sizeof(argos_state), run, "argos.json")
#ifdef OBS_LAN_THIN_COMPANION
           && join(runtime_state, sizeof(runtime_state), run, "runtime.json")
           && join(runtime_retry, sizeof(runtime_retry), run, "retry-runtime")
           && join(runtime_cache, sizeof(runtime_cache), state, "upstream-runtime")
#endif
           ;
}

bool lan_native_start(const char *runtime) {
    pthread_mutex_lock(&lock);
    if (attempted) {
        bool started = child > 0;
        pthread_mutex_unlock(&lock);
        return started;
    }
    attempted = true;
    char python[PATH_MAX], helper[PATH_MAX];
    int owner_pipe[2] = {-1, -1};
    if (!runtime || runtime[0] != '/' ||
#ifdef OBS_LAN_THIN_COMPANION
        !join(python, sizeof(python), runtime, "bootstrap-owner") ||
        !join(helper, sizeof(helper), runtime, "bootstrap/runtime-bootstrap.sh") ||
#else
        !join(python, sizeof(python), runtime, "python/bin/python3.12") ||
        !join(helper, sizeof(helper), runtime, "scripts/supervise_macos.py") ||
#endif
        access(python, X_OK) || access(helper, R_OK)) {
        error_status = "Radio: paquete local incompleto";
        goto failed;
    }
    if (!create_paths() || pipe(owner_pipe)) goto failed;
    if (fcntl(owner_pipe[0], F_SETFD, FD_CLOEXEC) < 0 ||
        fcntl(owner_pipe[1], F_SETFD, FD_CLOEXEC) < 0) goto failed;
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attrs;
    if (posix_spawn_file_actions_init(&actions)) goto failed;
    if (posix_spawnattr_init(&attrs)) {
        posix_spawn_file_actions_destroy(&actions);
        goto failed;
    }
    int setup = 0;
#ifdef POSIX_SPAWN_CLOEXEC_DEFAULT
    setup = posix_spawnattr_setflags(&attrs, POSIX_SPAWN_CLOEXEC_DEFAULT);
#endif
    if (!setup) setup = posix_spawn_file_actions_addopen(
        &actions, STDOUT_FILENO, native_log, O_WRONLY | O_CREAT | O_APPEND, 0600);
    if (!setup) setup = posix_spawn_file_actions_addopen(
        &actions, STDERR_FILENO, native_log, O_WRONLY | O_CREAT | O_APPEND, 0600);
    if (!setup) setup = posix_spawn_file_actions_adddup2(&actions, owner_pipe[0], STDIN_FILENO);
    if (!setup) setup = posix_spawn_file_actions_addclose(&actions, owner_pipe[1]);
#ifdef OBS_LAN_THIN_COMPANION
    char *const argv[] = {python, helper, runtime_cache, run, (char *)runtime, NULL};
#else
    char *const argv[] = {python, "-E", "-s", "-B", helper, "--run", run,
                          "--runtime", (char *)runtime, NULL};
#endif
    if (!setup) setup = posix_spawn(&child, python, &actions, &attrs, argv, environ);
    posix_spawnattr_destroy(&attrs);
    posix_spawn_file_actions_destroy(&actions);
    if (setup) { child = -1; goto failed; }
    close(owner_pipe[0]);
    writer = owner_pipe[1];  /* The helper sees EOF even if OBS exits unexpectedly. */
    pthread_mutex_unlock(&lock);
    return true;
failed:
    if (owner_pipe[0] >= 0) close(owner_pipe[0]);
    if (owner_pipe[1] >= 0) close(owner_pipe[1]);
    if (!error_status) error_status = "Radio: no arrancó el compañero local";
    pthread_mutex_unlock(&lock);
    return false;
}

const char *lan_native_path(const char *name) {
    if (!strcmp(name, "OBS_LAN_PILOT_SETTINGS")) return settings;
    if (!strcmp(name, "OBS_LAN_PILOT_READY")) return beat;
    if (!strcmp(name, "OBS_LAN_PILOT_MODEL_STATE")) return model;
    return NULL;
}

const char *lan_native_status(void) {
    if (error_status) return error_status;
    FILE *f = radio[0] ? fopen(radio, "r") : NULL;
    if (!f) {
#ifdef OBS_LAN_THIN_COMPANION
        FILE *bootstrap = runtime_state[0] ? fopen(runtime_state, "r") : NULL;
        if (bootstrap) {
            char state[128] = {0};
            (void)fgets(state, sizeof(state), bootstrap);
            fclose(bootstrap);
            if (strstr(state, "\"runtime-error\"")) return runtime_error;
            if (strstr(state, "\"stopped\"")) return "Radio: detenida";
        }
        return "Radio: preparando el motor local (primera vez requiere Internet)";
#else
        return "Radio: preparando compañero local";
#endif
    }
    char buf[128] = {0};
    (void)fgets(buf, sizeof(buf), f);
    fclose(f);
    if (strstr(buf, "\"ready\"")) return "Radio: QR disponible";
    if (strstr(buf, "\"recovering\"")) return "Radio: reconectando en el mismo enlace";
    if (strstr(buf, "\"occupied\"")) return "Radio: ya hay una instancia en uso";
    if (strstr(buf, "\"no-network\"")) return "Radio: falta una red local privada";
    if (strstr(buf, "\"preparing-voice\"")) return "Radio: preparando voz inglesa de Piper";
    if (strstr(buf, "\"voice-error\"")) return voice_error;
    if (strstr(buf, "\"unavailable\"")) return "Radio: no disponible; revisa puerto y motor";
    if (strstr(buf, "\"stopped\"")) return "Radio: detenida";
    return "Radio: iniciando";
}

#ifdef OBS_LAN_THIN_COMPANION
bool lan_native_runtime_error(void) {
    return lan_native_status() == runtime_error;
}

bool lan_native_retry_runtime(void) {
    if (!runtime_retry[0] || !lan_native_runtime_error()) return false;
    int fd = open(runtime_retry, O_CREAT | O_EXCL | O_WRONLY | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) return false;
    close(fd);
    return true;
}
#endif

bool lan_native_voice_error(void) {
    return lan_native_status() == voice_error;
}

bool lan_native_retry_voice(void) {
    if (!voice_retry[0] || !lan_native_voice_error()) return false;
    int fd = open(voice_retry, O_CREAT | O_EXCL | O_WRONLY | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) return false;
    close(fd);
    return true;
}

const char *lan_native_argos_status(void) {
    FILE *f = argos_state[0] ? fopen(argos_state, "r") : NULL;
    if (!f) return "";
    char buf[100] = {0};
    (void)fgets(buf, sizeof(buf), f);
    fclose(f);
    if (strstr(buf, "\"available\"")) return argos_available;
    if (strstr(buf, "\"failed\"")) return argos_failed;
    if (strstr(buf, "\"downloading\"")) return "Argos: preparando en segundo plano; Whisper sigue activo";
    if (strstr(buf, "\"ready\"")) return "Argos: listo. Solo para origen en español y destino en inglés.";
    if (strstr(buf, "\"unsupported\"")) return "Argos: dependencias opcionales no disponibles";
    return "";
}

bool lan_native_argos_can_prepare(void) {
    const char *state = lan_native_argos_status();
    return state == argos_available || state == argos_failed;
}

bool lan_native_argos_prepare(void) {
    if (!argos_request[0] || !lan_native_argos_can_prepare()) return false;
    int fd = open(argos_request, O_CREAT | O_EXCL | O_WRONLY | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) return false;
    close(fd);
    return true;
}

bool lan_native_argos(void) {
    return argos[0] && access(argos, R_OK) == 0;
}

bool lan_native_qr(void) {
    if (!show[0] || strcmp(lan_native_status(), "Radio: QR disponible")) return false;
    int fd = open(show, O_CREAT | O_WRONLY | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) return false;
    close(fd);
    return true;
}

bool lan_macos_private_dir(char *out, size_t size) {
    /* Never wait behind native startup/shutdown on the GUI thread. */
    if (!out || !size || pthread_mutex_trylock(&lock)) return false;
    const size_t needed = strlen(run) + 1;
    bool ok = child > 0 && run[0] && needed <= size;
    if (ok) memcpy(out, run, needed);
    pthread_mutex_unlock(&lock);
    return ok;
}

void lan_native_stop(void) {
    pthread_mutex_lock(&lock);
    if (writer >= 0) { close(writer); writer = -1; }
    if (child > 0) {
        for (int i = 0; i < 130; ++i) {
            pid_t result = waitpid(child, NULL, WNOHANG);
            if (result == child || (result < 0 && errno == ECHILD)) {
                child = -1;
                break;
            }
            if (i == 109) kill(child, SIGTERM); /* only exact, unreaped child */
            const struct timespec slice = {0, 50000000};
            nanosleep(&slice, NULL);
        }
        if (child > 0) {
            kill(child, SIGKILL);
            while (waitpid(child, NULL, 0) < 0 && errno == EINTR) {}
            child = -1;
        }
    }
    pthread_mutex_unlock(&lock);
}
