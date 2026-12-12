/* Standalone scratch prototype; not linked into any release. */
#if defined(__APPLE__) && !defined(_DARWIN_C_SOURCE)
#define _DARWIN_C_SOURCE 1
#endif
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

static bool path(char *out, const char *root, const char *name) {
    int n = snprintf(out, PATH_MAX, "%s/%s", root, name);
    return n > 0 && n < PATH_MAX;
}

static bool closed(int milliseconds) {
    struct pollfd owner = {STDIN_FILENO, POLLIN, 0};
    int result;
    do result = poll(&owner, 1, milliseconds); while (result < 0 && errno == EINTR);
    /* Owner never writes bytes; any activity on its sole pipe means cancel. */
    return result != 0;
}

static void state(const char *run, const char *message) {
    char final[PATH_MAX], temp[PATH_MAX];
    if (!path(final, run, "runtime.json") || !path(temp, run, "runtime.new")) return;
    int fd = open(temp, O_CREAT | O_WRONLY | O_TRUNC | O_NOFOLLOW, 0600);
    if (fd < 0) return;
    dprintf(fd, "{\"state\":\"%s\"}\n", message);
    close(fd);
    rename(temp, final);
}

static bool reaped(pid_t child, bool *success) {
    int status = 0;
    pid_t res = waitpid(child, &status, WNOHANG);
    *success = res == child && WIFEXITED(status) && WEXITSTATUS(status) == 0;
    return res == child || (res < 0 && errno == ECHILD);
}

static void stop(pid_t child) {
    bool ignored = false;
    if (reaped(child, &ignored)) return;
    /* The shell owns a dedicated process group for curl, tar and pip. */
    kill(-child, SIGTERM);
    for (int i = 0; i < 15; ++i) {
        if (reaped(child, &ignored)) return;
        const struct timespec slice = {0, 100000000};
        nanosleep(&slice, NULL);
    }
    kill(-child, SIGKILL);
    while (waitpid(child, NULL, 0) < 0 && errno == EINTR) {}
}

static int prepare(const char *script, const char *cache, const char *receipt) {
    pid_t child = -1;
    posix_spawnattr_t attrs;
    posix_spawn_file_actions_t actions;
    if (posix_spawnattr_init(&attrs)) return 1;
    if (posix_spawn_file_actions_init(&actions)) {
        posix_spawnattr_destroy(&attrs);
        return 1;
    }
    int result = posix_spawnattr_setflags(&attrs, POSIX_SPAWN_SETPGROUP);
    if (!result) result = posix_spawnattr_setpgroup(&attrs, 0);
    if (!result) result = posix_spawn_file_actions_addopen(
        &actions, STDOUT_FILENO, receipt, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0600);
    if (!result) result = posix_spawn_file_actions_addopen(
        &actions, STDIN_FILENO, "/dev/null", O_RDONLY, 0);
    char *const argv[] = {"/bin/sh", (char *)script, (char *)cache, NULL};
    if (!result && !closed(0)) result = posix_spawn(&child, "/bin/sh", &actions, &attrs, argv, environ);
    posix_spawnattr_destroy(&attrs);
    posix_spawn_file_actions_destroy(&actions);
    if (result || child < 0) return 1;

    struct timespec start, now;
    clock_gettime(CLOCK_MONOTONIC, &start);
    while (!closed(100)) {
        bool success = false;
        if (reaped(child, &success)) return success ? 0 : 1;
        clock_gettime(CLOCK_MONOTONIC, &now);
        if (now.tv_sec - start.tv_sec >= 300) break;
    }
    stop(child);
    return 1;
}

static bool read_python(const char *receipt, const char *cache, char *output) {
    char line[PATH_MAX], owned[PATH_MAX];
    FILE *f = fopen(receipt, "r");
    if (!f) return false;
    bool complete = fgets(line, sizeof(line), f) && strchr(line, '\n') && fgetc(f) == EOF;
    fclose(f);
    if (!complete) return false;
    *strchr(line, '\n') = 0;
    if (!realpath(cache, owned) || !realpath(line, output)) return false;
    size_t n = strlen(owned);
    return !strncmp(output, owned, n) && output[n] == '/' && access(output, X_OK) == 0;
}

static int claim_cache(const char *cache) {
    struct stat info;
    if (mkdir(cache, 0700) && errno != EEXIST) return -1;
    if (lstat(cache, &info) || !S_ISDIR(info.st_mode) || info.st_uid != getuid() ||
        (info.st_mode & 0077)) return -1;
    char lock_path[PATH_MAX];
    if (!path(lock_path, cache, ".prepare.lock")) return -1;
    int fd = open(lock_path, O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) return -1;
    struct flock lock = {.l_type = F_WRLCK, .l_whence = SEEK_SET};
    while (!closed(0)) {
        if (fcntl(fd, F_SETLK, &lock) == 0) return fd;
        if (errno != EAGAIN && errno != EACCES && errno != EINTR) break;
        if (closed(100)) break;
    }
    close(fd);
    return -1;
}

int main(int argc, char **argv) {
    /* <bundled bootstrap script> <private cache> <session run> <resources-native-runtime> */
    if (argc != 5) return 2;
    umask(0077);
    const char *script = argv[1], *cache = argv[2], *run = argv[3], *runtime = argv[4];
    char receipt[PATH_MAX], retry[PATH_MAX], helper[PATH_MAX], python[PATH_MAX];
    if (!path(receipt, run, "bootstrap.receipt") || !path(retry, run, "retry-runtime") ||
        !path(helper, runtime, "scripts/supervise_macos.py")) return 2;
    while (!closed(0)) {
        state(run, "preparing-runtime");
        int cache_lock = claim_cache(cache);
        bool prepared = cache_lock >= 0 && !closed(0) && !prepare(script, cache, receipt) &&
                        read_python(receipt, cache, python);
        if (cache_lock >= 0) close(cache_lock);
        if (prepared) {
            if (closed(0)) break;
            state(run, "ready");
            execl(python, python, "-E", "-s", "-B", helper, "--run", run,
                  "--runtime", runtime, (char *)NULL);
        }
        if (closed(0)) break;
        state(run, "runtime-error");
        while (!closed(200)) {
            if (unlink(retry) == 0) break;
        }
    }
    state(run, "stopped");
    return 0;
}
