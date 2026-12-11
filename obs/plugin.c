#ifdef _WIN32
#include <winsock2.h>
#include <windows.h>
#include <process.h>
#include <stdlib.h>
#pragma comment(lib,"ws2_32.lib")
#endif
#include <obs-module.h>
#include "capture.h"
#include <stdatomic.h>
#include <string.h>

struct capture_state {
#ifdef _WIN32
    HANDLE pilot_stop;
    HANDLE pilot_thread;
#endif
    atomic_uint write_pos;
    atomic_uint read_pos;
    uint32_t channels;
    uint32_t rate;
    struct lan_block blocks[LAN_CAPTURE_SLOTS];
};

OBS_DECLARE_MODULE()

static bool pilot_take(struct capture_state *q, struct lan_block *out) {
    unsigned r = atomic_load_explicit(&q->read_pos, memory_order_relaxed);
    unsigned w = atomic_load_explicit(&q->write_pos, memory_order_acquire);
    if (r == w) return false;
    *out = q->blocks[r % LAN_CAPTURE_SLOTS];
    atomic_store_explicit(&q->read_pos, r + 1, memory_order_release);
    return true;
}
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
    mode=0;
    if (ioctlsocket(s,FIONBIO,&mode)!=0) return -1;
    DWORD timeout=120;
    return setsockopt(s,SOL_SOCKET,SO_SNDTIMEO,(const char *)&timeout,sizeof(timeout));
}
static unsigned __stdcall pilot_sender(void *opaque) {
    struct capture_state *q=opaque;
    WSADATA dll;
    if(WSAStartup(MAKEWORD(2,2),&dll)!=0)return 0;
    struct sockaddr_in addr={0};
    addr.sin_family=AF_INET; addr.sin_addr.s_addr=htonl(INADDR_LOOPBACK);addr.sin_port=htons(8766);
    struct lan_block buffer;
    float mono[LAN_CAPTURE_BLOCK];
    while(WaitForSingleObject(q->pilot_stop,0)==WAIT_TIMEOUT) {
        SOCKET s=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);
        if(s==INVALID_SOCKET || connect_guarded(s,&addr)) {
            if(s!=INVALID_SOCKET)closesocket(s);
            while(pilot_take(q,&buffer)){}
            WaitForSingleObject(q->pilot_stop,100);
            continue;
        }
        while(WaitForSingleObject(q->pilot_stop,0)==WAIT_TIMEOUT) {
            if(!pilot_take(q,&buffer)){WaitForSingleObject(q->pilot_stop,8);continue;}
            for(uint32_t i=0;i<buffer.frames;i++){
                float sample=0.;
                for(uint32_t ch=0;ch<buffer.channels;ch++)sample+=buffer.pcm[ch][i];
                mono[i]=sample/(float)buffer.channels;
            }
            const char *data=(const char *)mono;
            int left=(int)(buffer.frames*sizeof(float));
            while(left>0){
                int n=send(s,data,left,0);
                if(n<=0){left=-1;break;}
                data+=n;left-=n;
            }
            if(left<0)break;
        }
        closesocket(s);
    }
    WSACleanup();
    return 0;
}
#endif

static const char *capture_name(void *type) { (void)type; return "LAN Interpreter Capture (lab)"; }
static void *capture_create(obs_data_t *config, obs_source_t *source) {
    (void)config; (void)source;
    struct obs_audio_info config_audio;
    if (!obs_get_audio_info(&config_audio) || !config_audio.samples_per_sec) return NULL;
    uint32_t channels = (uint32_t)get_audio_channels(config_audio.speakers);
    if (!channels || channels > LAN_CAPTURE_PLANES) return NULL;
    struct capture_state *state = bzalloc(sizeof(*state));
    atomic_init(&state->write_pos, 0);
    atomic_init(&state->read_pos, 0);
    state->channels = channels;
    state->rate = config_audio.samples_per_sec;
#ifdef _WIN32
    const char *flag=getenv("OBS_LAN_PILOT");
    if (flag && !strcmp(flag,"1") && state->rate==48000) {
        state->pilot_stop=CreateEventW(NULL,TRUE,FALSE,NULL);
        if (state->pilot_stop)
            state->pilot_thread=(HANDLE)_beginthreadex(NULL,0,pilot_sender,state,0,NULL);
    }
#endif
    return state;
}
static void capture_destroy(void *opaque) {
    struct capture_state *state=opaque;
#ifdef _WIN32
    if(state->pilot_stop)SetEvent(state->pilot_stop);
    if(state->pilot_thread){WaitForSingleObject(state->pilot_thread,INFINITE);CloseHandle(state->pilot_thread);}
    if(state->pilot_stop)CloseHandle(state->pilot_stop);
#endif
    bfree(state);
}
static struct obs_audio_data *capture_audio(void *state, struct obs_audio_data *audio) {
    struct capture_state *q = state;
    if (!audio) return NULL;
    for (uint32_t offset = 0; offset < audio->frames;) {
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
    return audio;
}
static struct obs_source_info capture_filter = {
    .id = "lan_interpreter_capture",
    .type = OBS_SOURCE_TYPE_FILTER,
    .output_flags = OBS_SOURCE_AUDIO,
    .get_name = capture_name,
    .create = capture_create,
    .destroy = capture_destroy,
    .filter_audio = capture_audio,
};
MODULE_EXPORT bool lan_capture_take(obs_source_t *filter, struct lan_block *out) {
    /* Exactly one consumer, holding a live source reference. */
    if (!filter || !out || strcmp(obs_source_get_id(filter), capture_filter.id)) return false;
    struct capture_state *q = obs_obj_get_data(filter);
    if (!q) return false;
#ifdef _WIN32
    if(q->pilot_thread)return false;
#endif
    return pilot_take(q,out);
}
bool obs_module_load(void) {
    obs_register_source(&capture_filter);
    return true;
}
