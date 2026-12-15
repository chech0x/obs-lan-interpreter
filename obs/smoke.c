#include <obs.h>
#include "capture.h"
#if defined(_WIN32) || defined(__APPLE__)
#include "whisper-catalog.h"
#include "check-filter-parity.h"
#endif
#include <util/platform.h>
#include <util/bmem.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef bool (*take_fn)(obs_source_t *, struct lan_block *);
static int seen;
static float passthrough;
static void observe(void *opaque, obs_source_t *source, const struct audio_data *a, bool muted) {
    (void)opaque; (void)source;
    if (!muted && a->frames && a->data[0]) {
        seen++;
        passthrough = ((const float *)a->data[0])[0];
    }
}
static const char *test_name(void *x) { (void)x; return "Synthetic 48k stereo"; }
static void *test_create(obs_data_t *d, obs_source_t *s) { (void)d; return s; }
static void test_destroy(void *x) { (void)x; }
static struct obs_source_info input_info = {
    .id = "lan_interpreter_test_input",
    .type = OBS_SOURCE_TYPE_INPUT,
    .output_flags = OBS_SOURCE_AUDIO,
    .get_name = test_name,
    .create = test_create,
    .destroy = test_destroy,
};
int main(int argc, char **argv) {
    struct obs_audio_info audio = {48000, SPEAKERS_STEREO};
    if (!obs_startup("en-US", NULL, NULL) || !obs_reset_audio(&audio)) return 2;
    obs_module_t *module = NULL;
    if (argc != 3 && argc != 4) return 1;
    if (obs_open_module(&module, argv[1], argv[2]) != 0 || !obs_init_module(module)) return 3;
    if (argc == 4) {
        char *discovered = obs_find_module_file(module, "native-runtime");
        bool correct = discovered && !strcmp(discovered, argv[3]);
        bfree(discovered);
        if (!correct) return 16;
        puts("OBS discovered native-runtime through the extracted module resources");
        if (getenv("OBS_LAN_CHECK_FILTER_PARITY") && !lan_check_filter_parity(module)) {
            obs_shutdown();
            return 17;
        }
    }
    take_fn take = (take_fn)os_dlsym(obs_get_module_lib(module), "lan_capture_take");
    if (!take) return 4;
    obs_register_source(&input_info);
    obs_source_t *source = obs_source_create("lan_interpreter_test_input", "Source", NULL, NULL);
    obs_source_t *filter = obs_source_create("lan_interpreter_capture", "Filter", NULL, NULL);
    if (!source || !filter) return 5;
#if defined(_WIN32) || defined(__APPLE__)
    obs_properties_t *properties = obs_source_properties(filter);
    obs_data_t *settings = obs_source_get_settings(filter);
#ifdef __APPLE__
    const char *default_model = "base";
#else
    const char *default_model = getenv("OBS_LAN_NATIVE_CAPTURE_ONLY") ? "base" : "small";
#endif
    bool props_ok = properties &&
        obs_property_get_type(obs_properties_get(properties, "source_language")) == OBS_PROPERTY_LIST &&
        obs_property_get_type(obs_properties_get(properties, "target_language")) == OBS_PROPERTY_LIST &&
        obs_property_get_type(obs_properties_get(properties, "whisper_model")) == OBS_PROPERTY_LIST &&
        obs_property_get_type(obs_properties_get(properties, "keywords")) == OBS_PROPERTY_TEXT &&
        obs_property_get_type(obs_properties_get(properties, "radio_status")) == OBS_PROPERTY_BUTTON &&
        obs_property_list_item_count(obs_properties_get(properties, "fixed_lan_access")) == 3 &&
        obs_properties_get(properties, "copy_original_caption_mdns") &&
        obs_properties_get(properties, "copy_translated_caption_mdns") &&
        obs_property_get_type(obs_properties_get(properties, "copy_original_caption_mdns")) == OBS_PROPERTY_BUTTON &&
        obs_property_get_type(obs_properties_get(properties, "copy_translated_caption_mdns")) == OBS_PROPERTY_BUTTON &&
        obs_property_get_type(obs_properties_get(properties, "copy_original_caption")) == OBS_PROPERTY_BUTTON &&
        obs_property_get_type(obs_properties_get(properties, "copy_translated_caption")) == OBS_PROPERTY_BUTTON &&
        !strcmp(obs_data_get_string(settings, "fixed_lan_access"), "radio-overlays") &&
        strstr(obs_property_description(obs_properties_get(properties, "radio_status")), "inactiva") &&
        !strcmp(obs_data_get_string(settings, "source_language"), "es") &&
        !strcmp(obs_data_get_string(settings, "target_language"), "en") &&
        !strcmp(obs_data_get_string(settings, "whisper_model"), default_model);
    if (props_ok && (argc == 4 || obs_properties_get(properties, "whisper_model_compatibility"))) {
        obs_property_t *model = obs_properties_get(properties, "whisper_model");
        props_ok = obs_property_list_item_count(model) == LAN_WHISPER_MODEL_COUNT;
        for (size_t i = 0; props_ok && i < LAN_WHISPER_MODEL_COUNT; ++i) {
            const char *value = obs_property_list_item_string(model, i);
            props_ok = value && !strcmp(value, lan_whisper_models[i].id);
        }
    }
    if (properties) obs_properties_destroy(properties);
    obs_data_release(settings);
    printf("properties_and_defaults=%d\n", props_ok);
#else
    /* Capture-only macOS builds do not advertise unavailable speech settings. */
    obs_properties_t *properties = obs_source_properties(filter);
    bool props_ok = !properties;
    if (properties) obs_properties_destroy(properties);
#endif
    obs_source_filter_add(source, filter);
    obs_source_add_audio_capture_callback(source, observe, NULL);
    float left[480], right[480];
    for (size_t i = 0; i < 480; i++) { left[i] = 0.125f; right[i] = -0.25f; }
    struct obs_source_audio frame = {
        .data = {(const uint8_t *)left, (const uint8_t *)right},
        .frames = 480, .speakers = SPEAKERS_STEREO,
        .format = AUDIO_FORMAT_FLOAT_PLANAR, .samples_per_sec = 48000,
        .timestamp = os_gettime_ns(),
    };
    obs_source_output_audio(source, &frame);
    struct lan_block block = {0};
    bool recorded = take(filter, &block);
    bool samples_ok = recorded && block.frames == 480 && block.channels == 2 && block.rate == 48000 &&
        block.pcm[0][0] == 0.125f && block.pcm[1][479] == -0.25f;
    for (unsigned i = 0; samples_ok && i < block.frames; i++)
        samples_ok = block.pcm[0][i] == left[i] && block.pcm[1][i] == right[i];
    samples_ok = samples_ok && block.timestamp != 0;
    bool original_ok = seen == 1 && passthrough == 0.125f;
    bool drained = !take(filter, &block);
    /* With a stalled reader the queue must stay bounded and all original frames pass. */
    for (unsigned i = 0; i < 16; i++) {
        frame.timestamp += 10000000;
        obs_source_output_audio(source, &frame);
    }
    unsigned count = 0;
    while (count <= 16 && take(filter, &block)) count++;
    bool bounded = count == LAN_CAPTURE_SLOTS && seen == 17;
    frame.timestamp += 10000000;
    obs_source_output_audio(source, &frame);
    bool resumed = take(filter, &block) && block.frames == 480 &&
        block.pcm[0][0] == 0.125f && seen == 18;
    printf("capture=%d samples=%d original=%d drained=%d queued=%u passthrough_blocks=%d\n",
           recorded, samples_ok, original_ok, drained, count, seen);
    printf("resumed=%d\n", resumed);
    obs_source_remove_audio_capture_callback(source, observe, NULL);
    obs_source_filter_remove(source, filter);
    obs_source_release(filter);
    obs_source_release(source);
    obs_shutdown();
    return (props_ok && samples_ok && original_ok && drained && bounded && resumed) ? 0 : 10;
}
