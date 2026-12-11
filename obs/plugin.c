#include <obs-module.h>
#include "capture.h"
#include <stdatomic.h>
#include <string.h>

struct capture_state {
    atomic_uint write_pos;
    atomic_uint read_pos;
    uint32_t channels;
    uint32_t rate;
    struct lan_block blocks[LAN_CAPTURE_SLOTS];
};

OBS_DECLARE_MODULE()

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
    return state;
}
static void capture_destroy(void *state) { bfree(state); }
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
    unsigned r = atomic_load_explicit(&q->read_pos, memory_order_relaxed);
    unsigned w = atomic_load_explicit(&q->write_pos, memory_order_acquire);
    if (r == w) return false;
    *out = q->blocks[r % LAN_CAPTURE_SLOTS];
    atomic_store_explicit(&q->read_pos, r + 1, memory_order_release);
    return true;
}
bool obs_module_load(void) {
    obs_register_source(&capture_filter);
    return true;
}
