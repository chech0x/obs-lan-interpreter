#ifdef _WIN32
#if defined(_WIN32) && defined(OBS_LAN_WINDOWS_DOCK)
#include "panel-windows.h"
#endif
#include <winsock2.h>
#include "windows-pcm-socket.h"
#include <windows.h>
#include <process.h>
#include <stdlib.h>
#pragma comment(lib,"ws2_32.lib")
#pragma comment(lib,"user32.lib")
#elif defined(__APPLE__)
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <spawn.h>
#include <sys/wait.h>
extern char **environ;
#include <pthread.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>
#endif
#include <obs-module.h>
#include <util/platform.h>
#ifdef __APPLE__
#include <util/threading.h>
#endif
#include <time.h>
#include "capture.h"
#if defined(__APPLE__) || defined(OBS_LAN_BUNDLED_COMPANION)
#include "whisper-catalog.h"
#endif
#include <stdatomic.h>
#include <string.h>
#include <stdio.h>

struct capture_state {
#ifdef _WIN32
    HANDLE pilot_stop;
    HANDLE pilot_thread;
#ifdef OBS_LAN_WINDOWS_DOCK
    bool panel_activation_notified;
#endif
#elif defined(__APPLE__)
    pthread_t pilot_thread;
    atomic_bool pilot_stop;
    bool pilot_started;
#endif
#if defined(__APPLE__) || defined(OBS_LAN_BUNDLED_COMPANION)
    char model_status[320];
    bool model_error;
#endif
#if defined(OBS_LAN_BUNDLED_COMPANION)
    const char *native_status;
    bool native_argos;
    const char *native_argos_status;
#endif
#ifdef _WIN32
    HANDLE pcm_wake;
#elif defined(__APPLE__)
    os_sem_t *pcm_wake;
#endif
#if defined(_WIN32) || defined(__APPLE__)
    atomic_bool pcm_posted;
#endif
    obs_source_t *source;
    float status_elapsed;
    bool status_active;
    atomic_uint write_pos;
    atomic_uint read_pos;
    uint32_t channels;
    uint32_t rate;
    struct lan_block blocks[LAN_CAPTURE_SLOTS];
};

OBS_DECLARE_MODULE()

#if defined(OBS_LAN_BUNDLED_COMPANION)
#include "native_macos.h"

static bool uses_native_pilot(void) {
    const char *flag = getenv("OBS_LAN_PILOT");
    return !flag || strcmp(flag, "1");
}

static bool start_native_pilot(void) {
    char *runtime = obs_module_file("native-runtime");
    bool started = lan_native_start(runtime);
    bfree(runtime);
    return started;
}

static bool native_qr_button(obs_properties_t *props, obs_property_t *button, void *opaque) {
    (void)props; (void)opaque;
    lan_native_qr();
    obs_property_set_description(button, lan_native_status());
    return true;
}

#ifdef OBS_LAN_THIN_COMPANION
static bool native_runtime_retry_button(obs_properties_t *props, obs_property_t *button, void *opaque) {
    (void)props; (void)button; (void)opaque;
    lan_native_retry_runtime();
    return false;
}
#endif

static bool native_voice_retry_button(obs_properties_t *props, obs_property_t *button, void *opaque) {
    (void)props; (void)button; (void)opaque;
    lan_native_retry_voice();
    return false;
}

static bool native_argos_prepare_button(obs_properties_t *props, obs_property_t *button, void *opaque) {
    (void)props; (void)button; (void)opaque;
    lan_native_argos_prepare();
    return false;
}

#ifdef OBS_LAN_MAC_DOCK
void lan_macos_panel_install(void);
void lan_macos_panel_remove(void);
void lan_macos_panel_request_open(void);
#endif

void obs_module_unload(void) {
#ifdef OBS_LAN_MAC_DOCK
    lan_macos_panel_remove();
#elif defined(_WIN32) && defined(OBS_LAN_WINDOWS_DOCK)
    lan_windows_panel_remove();
#endif
    lan_native_stop();
}
#endif

#if defined(_WIN32) || defined(__APPLE__)
static const char *pilot_setting_path(const char *name) {
#if defined(OBS_LAN_BUNDLED_COMPANION)
    if (uses_native_pilot()) return lan_native_path(name);
#endif
    return getenv(name);
}
#endif

static bool pilot_take(struct capture_state *q, struct lan_block *out) {
    unsigned r = atomic_load_explicit(&q->read_pos, memory_order_relaxed);
    unsigned w = atomic_load_explicit(&q->write_pos, memory_order_acquire);
    if (r == w) return false;
    *out = q->blocks[r % LAN_CAPTURE_SLOTS];
    atomic_store_explicit(&q->read_pos, r + 1, memory_order_release);
    return true;
}
#if defined(_WIN32) || defined(__APPLE__)
static bool pilot_post_pcm(struct capture_state *q) {
#ifdef _WIN32
    return ReleaseSemaphore(q->pcm_wake, 1, NULL) != 0;
#else
    return os_sem_post(q->pcm_wake) == 0;
#endif
}
/* One wake token is enough while the queue is draining. The mixer only posts;
 * it never waits. After consuming the token, the sender rechecks the ring. */
static void pilot_notify_pcm(struct capture_state *q) {
    if (q->pcm_wake && !atomic_exchange_explicit(&q->pcm_posted, true, memory_order_acq_rel)) {
        if (!pilot_post_pcm(q))
            atomic_store_explicit(&q->pcm_posted, false, memory_order_release);
    }
}
static void pilot_wait_pcm(struct capture_state *q) {
#ifdef _WIN32
    if (WaitForSingleObject(q->pcm_wake, INFINITE) == WAIT_OBJECT_0)
#else
    if (os_sem_wait(q->pcm_wake) == 0)
#endif
        atomic_exchange_explicit(&q->pcm_posted, false, memory_order_acq_rel);
}
#endif
#ifdef _WIN32
static int connect_guarded(SOCKET s, const struct sockaddr_in *address) {
    u_long mode = 1;
    if (ioctlsocket(s, FIONBIO, &mode) != 0) return -1;
    if (connect(s, (const struct sockaddr *)address, sizeof(*address)) == SOCKET_ERROR) {
        if (WSAGetLastError() != WSAEWOULDBLOCK) return -1;
        fd_set ready; FD_ZERO(&ready); FD_SET(s, &ready);
        struct timeval wait = {0, 100000};
        if (select(0, NULL, &ready, NULL, &wait) != 1) return -1;
        int err=0, count=sizeof(err);
        if (getsockopt(s,SOL_SOCKET,SO_ERROR,(char *)&err,&count)!=0 || err) return -1;
    }
    return 0; /* Keep the socket nonblocking when the connection succeeds. */
}
static unsigned __stdcall pilot_sender(void *opaque) {
    struct capture_state *q=opaque;
    WSADATA dll;
    if(WSAStartup(MAKEWORD(2,2),&dll)!=0)return 0;
    struct sockaddr_in addr={0};
    const char *override=getenv("OBS_LAN_PILOT_PCM_PORT");
    char *end=NULL;
    unsigned long port=override?strtoul(override,&end,10):8766;
    if (!port || port>65535 || (override && (end==override || *end))) { WSACleanup(); return 0; }
    addr.sin_family=AF_INET; addr.sin_addr.s_addr=htonl(INADDR_LOOPBACK);addr.sin_port=htons((unsigned short)port);
    struct lan_block buffer;
    bool pending = false;
    float mono[LAN_CAPTURE_BLOCK];
    while(WaitForSingleObject(q->pilot_stop,0)==WAIT_TIMEOUT) {
        SOCKET s=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);
        if(s==INVALID_SOCKET || connect_guarded(s,&addr)) {
            if(s!=INVALID_SOCKET)closesocket(s);
            pending=false;
            while(pilot_take(q,&buffer)){}
            WaitForSingleObject(q->pilot_stop,100);
            continue;
        }
        while(WaitForSingleObject(q->pilot_stop,0)==WAIT_TIMEOUT) {
            if(!pending && !pilot_take(q,&buffer)){pilot_wait_pcm(q);continue;}
            if(pcm_socket_finished(s)){pending=true;break;}
            pending=false;
            for(uint32_t i=0;i<buffer.frames;i++){
                float sample=0.;
                for(uint32_t ch=0;ch<buffer.channels;ch++)sample+=buffer.pcm[ch][i];
                mono[i]=sample/(float)buffer.channels;
            }
            const char *data=(const char *)mono;
            int left=(int)(buffer.frames*sizeof(float));
            const uint64_t deadline=os_gettime_ns()+120000000;
            while(left>0){
                int n=send(s,data,left,0);
                if(n>0){data+=n;left-=n;continue;}
                const uint64_t now=os_gettime_ns();
                if(n!=SOCKET_ERROR || WSAGetLastError()!=WSAEWOULDBLOCK || now>=deadline ||
                   WaitForSingleObject(q->pilot_stop,0)!=WAIT_TIMEOUT){left=-1;break;}
                fd_set ready; FD_ZERO(&ready); FD_SET(s,&ready);
                struct timeval wait={0,(long)((deadline-now+999)/1000)};
                if(select(0,NULL,&ready,NULL,&wait)!=1){left=-1;break;}
            }
            if(left<0)break;
        }
        closesocket(s);
    }
    WSACleanup();
    return 0;
}
#endif

#ifdef __APPLE__
static int connect_local(struct capture_state *q, unsigned short port) {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    int no_sigpipe = 1;
    if (setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &no_sigpipe, sizeof(no_sigpipe)) != 0 ||
        fcntl(fd, F_SETFL, O_NONBLOCK) != 0) { close(fd); return -1; }
    struct sockaddr_in a = {0};
    a.sin_family = AF_INET; a.sin_port = htons(port); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(fd, (struct sockaddr *)&a, sizeof(a)) != 0) {
        struct pollfd p = {fd, POLLOUT, 0};
        int err = 0;
        socklen_t size = sizeof(err);
        if (errno != EINPROGRESS || poll(&p, 1, 100) != 1 ||
            getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &size) != 0 || err ||
            atomic_load_explicit(&q->pilot_stop, memory_order_relaxed)) {
            close(fd); return -1;
        }
    }
    return fd;
}

static void *pilot_sender_macos(void *opaque) {
    struct capture_state *q = opaque;
    const char *s = getenv("OBS_LAN_PILOT_PCM_PORT");
    char *end = NULL;
    unsigned long p = s ? strtoul(s, &end, 10) : 8766;
    if (!p || p > 65535 || (s && (end == s || *end))) return NULL;
    struct lan_block buffer;
    float mono[LAN_CAPTURE_BLOCK];
    while (!atomic_load_explicit(&q->pilot_stop, memory_order_relaxed)) {
        int fd = connect_local(q, (unsigned short)p);
        if (fd < 0) {
            while (pilot_take(q, &buffer)) {
                if (atomic_load_explicit(&q->pilot_stop, memory_order_relaxed)) return NULL;
            }
            usleep(100000);
            continue;
        }
        bool ok = true;
        while (ok && !atomic_load_explicit(&q->pilot_stop, memory_order_relaxed)) {
            if (!pilot_take(q, &buffer)) { pilot_wait_pcm(q); continue; }
            for (uint32_t i = 0; i < buffer.frames; i++) {
                float sample = 0;
                for (uint32_t ch = 0; ch < buffer.channels; ch++) sample += buffer.pcm[ch][i];
                mono[i] = sample / (float)buffer.channels;
            }
            const char *data = (const char *)mono;
            size_t left = buffer.frames * sizeof(float);
            const uint64_t deadline = os_gettime_ns() + 120000000;
            while (left) {
                ssize_t n = send(fd, data, left, 0);
                if (n > 0) { data += n; left -= (size_t)n; continue; }
                const uint64_t now = os_gettime_ns();
                if (n == 0 || (errno != EAGAIN && errno != EWOULDBLOCK) || now >= deadline ||
                    atomic_load_explicit(&q->pilot_stop, memory_order_relaxed)) { ok = false; break; }
                struct pollfd f = {fd, POLLOUT, 0};
                if (poll(&f, 1, (int)((deadline-now+999999)/1000000)) != 1 ||
                    !(f.revents & POLLOUT)) { ok = false; break; }
            }
        }
        close(fd);
    }
    return NULL;
}
#endif

static bool pilot_started(const struct capture_state *q) {
#ifdef _WIN32
    return q && q->pilot_thread;
#elif defined(__APPLE__)
    return q && q->pilot_started;
#else
    (void)q;
    return false;
#endif
}
static const char *capture_name(void *type) { (void)type; return "LAN Interpreter Capture (lab)"; }

static void capture_defaults(obs_data_t *settings) {
    obs_data_set_default_string(settings, "source_language", "es");
    obs_data_set_default_string(settings, "target_language", "en");
#if defined(__APPLE__) || defined(OBS_LAN_BUNDLED_COMPANION)
    obs_data_set_default_string(settings, "whisper_model", "base");
#else
    obs_data_set_default_string(settings, "whisper_model", "small");
#endif
    obs_data_set_default_string(settings, "keywords", "");
    obs_data_set_default_string(settings, "fixed_lan_access", "radio-overlays");
#if defined(__APPLE__) || defined(OBS_LAN_BUNDLED_COMPANION)
    obs_data_set_default_string(settings, "translation_engine", "whisper");
#if defined(OBS_LAN_BUNDLED_COMPANION)
    obs_data_set_default_bool(settings, "experimental_silero", false);
    obs_data_set_default_bool(settings, "experimental_smart_turn", false);
#endif
#endif
}

static void capture_update(void *opaque, obs_data_t *settings) {
    (void)settings;
#if defined(_WIN32) || defined(__APPLE__)
    struct capture_state *q = opaque;
    const char *path = pilot_setting_path("OBS_LAN_PILOT_SETTINGS");
    if (!pilot_started(q) || !path || !*path) return;
    obs_data_t *data = obs_data_create();
    const char *keys[] = {"source_language", "target_language", "whisper_model", "keywords", "fixed_lan_access"
#if defined(__APPLE__) || defined(OBS_LAN_BUNDLED_COMPANION)
        , "translation_engine"
#endif
    };
    for (size_t i = 0; i < sizeof(keys)/sizeof(*keys); ++i)
        obs_data_set_string(data, keys[i], obs_data_get_string(settings, keys[i]));
#if defined(__APPLE__) || defined(OBS_LAN_BUNDLED_COMPANION)
    obs_data_set_int(data, "model_retry", obs_data_get_int(settings, "model_retry"));
#endif
#if defined(OBS_LAN_BUNDLED_COMPANION)
    obs_data_set_bool(data, "experimental_silero", obs_data_get_bool(settings, "experimental_silero"));
    obs_data_set_bool(data, "experimental_smart_turn", obs_data_get_bool(settings, "experimental_smart_turn"));
#endif
    if (!obs_data_save_json_safe(data, path, "tmp", NULL))
        blog(LOG_WARNING, "LAN Interpreter: could not save pilot settings");
    obs_data_release(data);
#else
    (void)opaque;
#endif
}

static bool radio_is_active(struct capture_state *q) {
#if defined(_WIN32) || defined(__APPLE__)
    const char *path = pilot_setting_path("OBS_LAN_PILOT_READY");
    if (!pilot_started(q) || !obs_source_enabled(q->source) || !path || !*path) return false;
    char *beat = os_quick_read_utf8_file(path);
    if (!beat) return false;
    char *end = NULL;
    long long seen = strtoll(beat, &end, 10);
    const long long now = (long long)time(NULL);
    bool fresh = end != beat && *end == '\0' && seen > 0 && seen <= now && now - seen <= 3;
    bfree(beat);
    return fresh;
#else
    (void)q;
    return false;
#endif
}

static const char *radio_label(bool active) {
    return active ? "\xF0\x9F\x9F\xA2 Radio activa" : "\xF0\x9F\x94\xB4 Radio inactiva";
}

static bool refresh_radio(obs_properties_t *props, obs_property_t *button, void *opaque) {
    (void)props;
    obs_property_set_description(button, radio_label(radio_is_active(opaque)));
    return true;
}

#if defined(__APPLE__) || defined(OBS_LAN_BUNDLED_COMPANION)
static bool model_label(struct capture_state *q, char *label, size_t cap) {
    const char *path = pilot_setting_path("OBS_LAN_PILOT_MODEL_STATE");
    snprintf(label, cap, "Whisper: esperando al motor local");
    if (!q || !pilot_started(q) || !path || !*path) return false;
    char *raw = os_quick_read_utf8_file(path);
    if (!raw) return false;
    obs_data_t *data = obs_data_create_from_json(raw);
    bfree(raw);
    if (!data) return false;
    const char *phase = obs_data_get_string(data, "state");
    const char *model = obs_data_get_string(data, "model");
    const char *active = obs_data_get_string(data, "active");
    long long bytes = obs_data_get_int(data, "bytes");
    long long total = obs_data_get_int(data, "total");
    bool error = !strcmp(phase, "error");
    if (!strcmp(phase, "downloading") && total > 0 && bytes >= 0 && bytes <= total &&
        total <= 2000000000LL) {
        int percent = (int)(bytes * 100 / total);
        char bar[40] = "";
        for (int i = 0; i < 10; ++i)
            strcat(bar, i < percent / 10 ? "\xE2\x96\x88" : "\xE2\x96\x91");
        snprintf(label, cap, "Descargando %.20s %s %d%% (%.0f / %.0f MB)  |  Activo: %.20s",
                 model, bar, percent, bytes / 1000000., total / 1000000., *active ? active : "-");
    } else {
        const char *display = !strcmp(phase, "validating") ? "Verificando" :
                              !strcmp(phase, "loading") ? "Cargando" :
                              !strcmp(phase, "ready") ? "Listo" : error ? "Error; reintenta" : "Esperando";
        snprintf(label, cap, "Whisper: %s %.20s  |  Activo: %.20s", display, model, *active ? active : "-");
    }
    obs_data_release(data);
    return error;
}

static bool retry_model(obs_properties_t *props, obs_property_t *button, void *opaque) {
    (void)props;
    (void)button;
    struct capture_state *q = opaque;
    if (!q || !pilot_started(q)) return false;
    obs_data_t *config = obs_source_get_settings(q->source);
    long long nonce = obs_data_get_int(config, "model_retry");
    obs_data_set_int(config, "model_retry", nonce >= 0 && nonce < 1000000000 ? nonce + 1 : 1);
    capture_update(q, config);
    obs_data_release(config);
    return false;
}
#endif
#if defined(_WIN32) || defined(__APPLE__)
#include "caption-links.h"
static bool caption_url(const char *mode,const char *suffix,bool mdns,char *out,size_t capacity){
    const char *settings=pilot_setting_path("OBS_LAN_PILOT_SETTINGS");
    if(!settings||!*settings)return false;
    char path[8192];
    int n=snprintf(path,sizeof path,"%s.captions",settings);
    if(n<0||n>=(int)sizeof path)return false;
    obs_data_t *data=obs_data_create_from_json_file(path);
    if(!data)return false;
    const char *origin=obs_data_get_string(data,mdns?"mdns_origin":"origin");
    const char *query=obs_data_get_string(data,"query");
    bool ok=caption_link_format(mode,suffix,mdns,origin,query,out,capacity);
    obs_data_release(data);
    return ok;
}

static bool put_caption_clipboard(const char *value){
#ifdef _WIN32
    const size_t size=strlen(value)+1;
    HGLOBAL data=GlobalAlloc(GMEM_MOVEABLE,size);
    if(!data)return false;
    char *slot=GlobalLock(data);
    if(!slot){GlobalFree(data);return false;}
    memcpy(slot,value,size);GlobalUnlock(data);
    HWND owner=GetActiveWindow();
    if(!owner)owner=GetForegroundWindow();
    DWORD owner_pid=0;
    if(owner)GetWindowThreadProcessId(owner,&owner_pid);
    if(!owner||owner_pid!=GetCurrentProcessId()||!OpenClipboard(owner)){GlobalFree(data);return false;}
    const bool ok=EmptyClipboard()&&SetClipboardData(CF_TEXT,data)!=NULL;
    CloseClipboard();
    if(!ok)GlobalFree(data);
    return ok;
#else
    // Trusted system binary; no shell interpolation and private input on stdin.
    int pair[2];
    if(pipe(pair))return false;
    posix_spawn_file_actions_t actions;
    if(posix_spawn_file_actions_init(&actions)){close(pair[0]);close(pair[1]);return false;}
    int err=posix_spawn_file_actions_adddup2(&actions,pair[0],STDIN_FILENO);
    if(!err)err=posix_spawn_file_actions_addclose(&actions,pair[1]);
    pid_t pid=0;
    char *const argv[]={"/usr/bin/pbcopy",NULL};
    if(!err)err=posix_spawn(&pid,argv[0],&actions,NULL,argv,environ);
    posix_spawn_file_actions_destroy(&actions);close(pair[0]);
    if(err){close(pair[1]);return false;}
    size_t length=strlen(value);
    /* Avoid SIGPIPE if the clipboard helper quits before consuming the URL. */
    if(fcntl(pair[1],F_SETNOSIGPIPE,1)<0){close(pair[1]);while(waitpid(pid,NULL,0)<0&&errno==EINTR){}return false;}
    ssize_t wrote=write(pair[1],value,length);close(pair[1]);
    int status=0;pid_t waited;
    do{waited=waitpid(pid,&status,0);}while(waited<0&&errno==EINTR);
    return wrote==(ssize_t)length&&waited==pid&&WIFEXITED(status)&&WEXITSTATUS(status)==0;
#endif
}
static bool copy_caption_link(obs_properties_t *props,obs_property_t *button,void *opaque){
    (void)props;
    struct capture_state *q=opaque;
    if(!q)return false;
    const char *name=obs_property_name(button);
    for(size_t i=0;i<sizeof caption_links/sizeof *caption_links;++i){
        const struct caption_link_row *row=&caption_links[i];
        if(strcmp(name,row->button))continue;
        obs_data_t *settings=obs_source_get_settings(q->source);
        char url[512];
        const bool ok=caption_url(obs_data_get_string(settings,"fixed_lan_access"),row->suffix,
                                  row->mdns,url,sizeof url)&&put_caption_clipboard(url);
        obs_data_release(settings);
        if(ok)obs_property_set_description(button,"Copiado");
        return ok;
    }
    return false;
}

static bool caption_link_rows(obs_properties_t *p,obs_property_t *unused,obs_data_t *settings){
    (void)unused;
    const char *mode=obs_data_get_string(settings,"fixed_lan_access");
    for(size_t i=0;i<sizeof caption_links/sizeof *caption_links;++i){
        const struct caption_link_row *row=&caption_links[i];
        obs_property_t *prop=obs_properties_get(p,row->id);
        obs_property_t *button=obs_properties_get(p,row->button);
        if(!prop||!button)continue;
        char url[512], display[600];
        const bool available=caption_url(mode,row->suffix,row->mdns,url,sizeof url);
        if(available)snprintf(display,sizeof display,"%s: %s",row->label,url);
        else snprintf(display,sizeof display,"%s: %s",row->label,row->mdns?
            "nombre local no disponible; puedes usar la IP":"inicia la radio y vuelve a abrir el filtro");
        obs_property_set_description(prop,display);
        obs_property_set_enabled(button,available);
    }
    return true;
}
#endif

static obs_properties_t *capture_properties(void *opaque) {
    obs_properties_t *p = obs_properties_create();
#if defined(_WIN32) || defined(__APPLE__)
    obs_property_t *access=obs_properties_add_list(p,"fixed_lan_access","Acceso local (red LAN)",
        OBS_COMBO_TYPE_LIST,OBS_COMBO_FORMAT_STRING);
    obs_property_list_add_string(access,"Radio + overlays sin clave (predeterminado)","radio-overlays");
    obs_property_list_add_string(access,"Solo overlays sin clave","overlays");
    obs_property_list_add_string(access,"Con clave","key");
    obs_property_set_modified_callback(access,caption_link_rows);
    obs_property_t *warn=obs_properties_add_text(p,"caption_access_warning",
        "Sin clave, cualquiera en la misma red puede acceder a los contenidos habilitados. Usa una red de confianza.",OBS_TEXT_INFO);
    obs_property_text_set_info_type(warn,OBS_TEXT_INFO_WARNING);
    for(size_t i=0;i<sizeof caption_links/sizeof *caption_links;++i){
        const struct caption_link_row *row=&caption_links[i];
        obs_properties_add_text(p,row->id,row->label,OBS_TEXT_INFO);
        obs_property_t *button=obs_properties_add_button(p,row->button,row->copy_label,copy_caption_link);
        obs_property_set_enabled(button,false);
    }
    struct capture_state *caption_state=opaque;
    if(caption_state){
        obs_data_t *saved=obs_source_get_settings(caption_state->source);
        caption_link_rows(p,NULL,saved);obs_data_release(saved);
    }
#endif

    obs_property_t *src = obs_properties_add_list(p, "source_language", "Idioma de origen",
        OBS_COMBO_TYPE_LIST, OBS_COMBO_FORMAT_STRING);
    obs_property_list_add_string(src, "Espa\xC3\xB1ol", "es");
    obs_property_list_add_string(src, "English", "en");
    obs_property_list_add_string(src, "Portugu\xC3\xAAs", "pt");
    obs_property_list_add_string(src, "Fran\xC3\xA7" "ais", "fr");
    obs_property_list_add_string(src, "Deutsch", "de");
    obs_property_list_add_string(src, "Italiano", "it");
    obs_property_list_add_string(src, "Autom\xC3\xA1tico", "auto");
    obs_property_t *dst = obs_properties_add_list(p, "target_language", "Idioma de destino",
        OBS_COMBO_TYPE_LIST, OBS_COMBO_FORMAT_STRING);
    obs_property_list_add_string(dst, "English", "en");
#ifdef _WIN32
    if (getenv("OBS_LAN_PILOT_ES_VOICE") && getenv("OBS_LAN_PILOT_ES_MODEL"))
        obs_property_list_add_string(dst, "Espa\xC3\xB1ol", "es");
#endif
    obs_property_set_long_description(dst, "English usa Whisper. Otros destinos requieren su traductor y voz local.");
    obs_property_t *keywords = obs_properties_add_text(p, "keywords", "Palabras clave (separadas por comas)", OBS_TEXT_DEFAULT);
    obs_property_set_long_description(keywords, "Ejemplo: ENFA, familia, Gracias al Se\xC3\xB1or. Son pistas, no sustituciones.");
    obs_property_t *model = obs_properties_add_list(p, "whisper_model", "Modelo de Whisper",
        OBS_COMBO_TYPE_LIST, OBS_COMBO_FORMAT_STRING);
#if defined(__APPLE__) || defined(OBS_LAN_BUNDLED_COMPANION)
    for (size_t i = 0; i < LAN_WHISPER_MODEL_COUNT; ++i)
        obs_property_list_add_string(model, lan_whisper_models[i].choice, lan_whisper_models[i].id);
    obs_property_set_long_description(model, "Descarga en segundo plano solo si falta el modelo. Originales, solo ingles y cuantizados.");
    obs_properties_add_text(p, "whisper_model_compatibility",
        "Turbo: usa Argos preparado con origen Espanol o usa origen Ingles. Los modelos .en requieren origen Ingles.",
        OBS_TEXT_INFO);
#elif defined(_WIN32)
    obs_property_list_add_string(model, "Tiny", "tiny");
    obs_property_list_add_string(model, "Base", "base");
    obs_property_list_add_string(model, "Small (recomendado)", "small");
    obs_property_list_add_string(model, "Medium", "medium");
    obs_property_list_add_string(model, "Large v3", "large-v3");
#endif
#if defined(__APPLE__) || defined(OBS_LAN_BUNDLED_COMPANION)
    char model_progress[320];
    bool model_error = model_label(opaque, model_progress, sizeof(model_progress));
    obs_properties_add_text(p, "model_progress", model_progress, OBS_TEXT_INFO);
    obs_property_t *retry = obs_properties_add_button(p, "retry_model", "Reintentar descarga o carga", retry_model);
    obs_property_set_visible(retry, model_error);
    obs_property_t *engine = obs_properties_add_list(p, "translation_engine", "Motor de traducci\xC3\xB3n",
        OBS_COMBO_TYPE_LIST, OBS_COMBO_FORMAT_STRING);
    obs_property_list_add_string(engine, "Whisper (desde audio)", "whisper");
    bool argos_ready = getenv("OBS_LAN_MAC_ARGOS") != NULL;
#if defined(OBS_LAN_BUNDLED_COMPANION)
    if (uses_native_pilot()) argos_ready = lan_native_argos();
#endif
    if (argos_ready) obs_property_list_add_string(engine, "Argos (texto ES -> EN)", "argos");
#endif
    obs_property_t *status = obs_properties_add_button(p, "radio_status",
        radio_label(radio_is_active(opaque)), refresh_radio);
    obs_property_set_long_description(status, "Estado del servicio de radio. Pulsa para comprobarlo de nuevo.");
#if defined(OBS_LAN_BUNDLED_COMPANION)
    if (uses_native_pilot()) {
        obs_properties_add_text(p, "native_radio_info", lan_native_status(), OBS_TEXT_INFO);
        char *silero = obs_module_file("native-runtime/filters/silero-vad.onnx");
        if (silero && os_file_exists(silero)) {
            obs_property_t *filter = obs_properties_add_bool(p, "experimental_silero", "Silero (experimental)");
            obs_property_set_long_description(filter, "Segunda deteccion de voz para la traduccion. No cambia el audio original ni separa voces de instrumentos.");
        }
        bfree(silero);
        char *smart=obs_module_file("native-runtime/smart-turn/smart-turn-v3.2-cpu.onnx");
        if (smart && os_file_exists(smart)) {
            obs_property_t *turn=obs_properties_add_bool(p,"experimental_smart_turn","Smart Turn (experimental, CPU)");
            obs_property_set_long_description(turn,"Prueba cortes tempranos. Si no hay un resultado a tiempo, mantiene el respaldo de 600 ms. No cambia el audio original.");
        }
        bfree(smart);
#ifdef OBS_LAN_THIN_COMPANION
        obs_property_t *runtime_retry = obs_properties_add_button(
            p, "retry_runtime", "Reintentar preparar el motor local", native_runtime_retry_button);
        obs_property_set_visible(runtime_retry, lan_native_runtime_error());
#endif
        obs_property_t *voice_retry = obs_properties_add_button(
            p, "retry_voice", "Reintentar preparar la voz inglesa", native_voice_retry_button);
        obs_property_set_visible(voice_retry, lan_native_voice_error());
        const char *argos_status = lan_native_argos_status();
        if (*argos_status)
            obs_properties_add_text(p, "native_argos_info", argos_status, OBS_TEXT_INFO);
        obs_property_t *prepare_argos = obs_properties_add_button(
            p, "prepare_argos", "Preparar Argos ES a EN", native_argos_prepare_button);
        obs_property_set_visible(prepare_argos, lan_native_argos_can_prepare());
        obs_property_t *qr = obs_properties_add_button(p, "radio_qr", "Abrir QR de escucha", native_qr_button);
        obs_property_set_long_description(qr, lan_native_status());
    }
#endif
    return p;
}

static void capture_tick(void *opaque, float seconds) {
#ifdef OBS_LAN_MAC_DOCK
    struct capture_state *activation=opaque;
    if (activation && pilot_started(activation) && obs_source_enabled(activation->source)
        && uses_native_pilot())
        lan_macos_panel_request_open(); /* Qt applies the request once on the main thread. */
#elif defined(_WIN32) && defined(OBS_LAN_WINDOWS_DOCK)
    struct capture_state *activation=opaque;
    if(activation&&!activation->panel_activation_notified&&pilot_started(activation)&&
       obs_source_enabled(activation->source)&&uses_native_pilot()){
        activation->panel_activation_notified=true;
        lan_windows_panel_request_open(); /* audio/video thread: atomic request only */
    }
#endif
    struct capture_state *q = opaque;
    q->status_elapsed += seconds;
    if (q->status_elapsed < 1.0f) return;
    q->status_elapsed = 0;
    bool active = radio_is_active(q);
    bool changed = active != q->status_active;
#if defined(OBS_LAN_BUNDLED_COMPANION)
    if (uses_native_pilot()) {
        const char *native_status = lan_native_status();
        bool argos_ready = lan_native_argos();
        changed |= !q->native_status || strcmp(q->native_status, native_status) || q->native_argos != argos_ready;
        const char *argos_status = lan_native_argos_status();
        changed |= !q->native_argos_status || strcmp(q->native_argos_status, argos_status);
        q->native_argos_status = argos_status;
        q->native_status = native_status;
        q->native_argos = argos_ready;
    }
#endif
    q->status_active = active;
#if defined(__APPLE__) || defined(OBS_LAN_BUNDLED_COMPANION)
    char label[sizeof(q->model_status)];
    bool error = model_label(q, label, sizeof(label));
    if (error != q->model_error || strcmp(label, q->model_status)) {
        q->model_error = error;
        snprintf(q->model_status, sizeof(q->model_status), "%s", label);
        changed = true;
    }
#endif
    if (changed) obs_source_update_properties(q->source);
}
static void *capture_create(obs_data_t *config, obs_source_t *source) {
    struct obs_audio_info config_audio;
    if (!obs_get_audio_info(&config_audio) || !config_audio.samples_per_sec) return NULL;
    uint32_t channels = (uint32_t)get_audio_channels(config_audio.speakers);
    if (!channels || channels > LAN_CAPTURE_PLANES) return NULL;
    struct capture_state *state = bzalloc(sizeof(*state));
    atomic_init(&state->write_pos, 0);
    atomic_init(&state->read_pos, 0);
#if defined(_WIN32) || defined(__APPLE__)
    atomic_init(&state->pcm_posted, false);
#endif
    state->source = source;
    state->channels = channels;
    state->rate = config_audio.samples_per_sec;
#ifdef _WIN32
    const char *flag=getenv("OBS_LAN_PILOT");
    bool available=flag && !strcmp(flag,"1");
#if defined(OBS_LAN_BUNDLED_COMPANION)
#ifdef OBS_LAN_NATIVE_WINDOWS_TEST
    const bool test_capture_only=getenv("OBS_LAN_NATIVE_CAPTURE_ONLY")!=NULL;
#else
    const bool test_capture_only=false;
#endif
    if (uses_native_pilot() && state->rate==48000 && !test_capture_only)
        available=start_native_pilot();
#endif
    if (available && state->rate==48000) {
        state->pilot_stop=CreateEventW(NULL,TRUE,FALSE,NULL);
        state->pcm_wake=CreateSemaphoreW(NULL,0,2,NULL);
        if (state->pilot_stop && state->pcm_wake)
            state->pilot_thread=(HANDLE)_beginthreadex(NULL,0,pilot_sender,state,0,NULL);
    }
#elif defined(__APPLE__)
    atomic_init(&state->pilot_stop, false);
    const char *flag = getenv("OBS_LAN_PILOT");
    bool available = flag && !strcmp(flag, "1");
#if defined(OBS_LAN_BUNDLED_COMPANION)
    if (uses_native_pilot() && state->rate == 48000 && !getenv("OBS_LAN_NATIVE_CAPTURE_ONLY"))
        available = start_native_pilot();
#endif
    if (available && state->rate == 48000 && os_sem_init(&state->pcm_wake, 0) == 0) {
        state->pilot_started = pthread_create(&state->pilot_thread, NULL, pilot_sender_macos, state) == 0;
    }
#endif
    capture_update(state, config);
    return state;
}
static void capture_destroy(void *opaque) {
    struct capture_state *state=opaque;
#ifdef _WIN32
    if(state->pilot_stop)SetEvent(state->pilot_stop);
    if(state->pilot_thread)pilot_post_pcm(state);
    if(state->pilot_thread){WaitForSingleObject(state->pilot_thread,INFINITE);CloseHandle(state->pilot_thread);}
    if(state->pilot_stop)CloseHandle(state->pilot_stop);
#elif defined(__APPLE__)
    if (state->pilot_started) {
        atomic_store_explicit(&state->pilot_stop, true, memory_order_relaxed);
        pilot_post_pcm(state);
        pthread_join(state->pilot_thread, NULL);
    }
#endif
#ifdef _WIN32
    if (state->pcm_wake) CloseHandle(state->pcm_wake);
#elif defined(__APPLE__)
    if (state->pcm_wake) os_sem_destroy(state->pcm_wake);
#endif
    bfree(state);
}
static struct obs_audio_data *capture_audio(void *state, struct obs_audio_data *audio) {
    struct capture_state *q = state;
    if (!audio) return NULL;
    uint32_t offset = 0;
    for (; offset < audio->frames;) {
        unsigned w = atomic_load_explicit(&q->write_pos, memory_order_relaxed);
        unsigned r = atomic_load_explicit(&q->read_pos, memory_order_acquire);
        if (w - r >= LAN_CAPTURE_SLOTS) break;
        struct lan_block *block = &q->blocks[w % LAN_CAPTURE_SLOTS];
        uint32_t frames = audio->frames - offset;
        if (frames > LAN_CAPTURE_BLOCK) frames = LAN_CAPTURE_BLOCK;
        block->frames = frames;
        block->channels = q->channels;
        block->rate = q->rate;
        block->timestamp = audio->timestamp + ((uint64_t)offset * 1000000000u) / q->rate;
        for (uint32_t ch = 0; ch < q->channels; ch++) {
            size_t count = frames * sizeof(float);
            if (audio->data[ch]) {
                const float *samples = (const float *)audio->data[ch];
                memcpy(block->pcm[ch], samples + offset, count);
            } else {
                memset(block->pcm[ch], 0, count);
            }
        }
        atomic_store_explicit(&q->write_pos, w + 1, memory_order_release);
        offset += frames;
    }
#if defined(_WIN32) || defined(__APPLE__)
    if (offset) pilot_notify_pcm(q);
#endif
    return audio;
}
static struct obs_source_info capture_filter = {
    .id = "lan_interpreter_capture",
    .type = OBS_SOURCE_TYPE_FILTER,
    .output_flags = OBS_SOURCE_AUDIO,
    .get_name = capture_name,
    .create = capture_create,
    .destroy = capture_destroy,
#if defined(_WIN32) || defined(__APPLE__)
    .get_defaults = capture_defaults,
    .get_properties = capture_properties,
    .update = capture_update,
    .video_tick = capture_tick,
#endif
    .filter_audio = capture_audio,
};
MODULE_EXPORT bool lan_capture_take(obs_source_t *filter, struct lan_block *out) {
    /* Exactly one consumer, holding a live source reference. */
    if (!filter || !out || strcmp(obs_source_get_id(filter), capture_filter.id)) return false;
    struct capture_state *q = obs_obj_get_data(filter);
    if (!q) return false;
    if(pilot_started(q))return false;
    return pilot_take(q,out);
}
bool obs_module_load(void) {
    obs_register_source(&capture_filter);
#ifdef OBS_LAN_MAC_DOCK
    lan_macos_panel_install();
#elif defined(_WIN32) && defined(OBS_LAN_WINDOWS_DOCK)
    lan_windows_panel_install();
#endif
    return true;
}
