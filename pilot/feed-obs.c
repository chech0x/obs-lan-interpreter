#include <obs.h>
#include <util/platform.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
static const float *expected;
static size_t expected_count;
static bool passed;
static const char *name(void *x){(void)x;return "Pilot prerecorded source";}
static void *create(obs_data_t *d,obs_source_t *s){(void)d;return s;}
static void destroy(void *x){(void)x;}
static struct obs_source_info source_info={.id="pilot_fixture",.type=OBS_SOURCE_TYPE_INPUT,.output_flags=OBS_SOURCE_AUDIO,.get_name=name,.create=create,.destroy=destroy};
static void verify(void *unused,obs_source_t *source,const struct audio_data *a,bool muted){
    (void)unused;(void)source;
    passed=!muted&&a->data[0]&&a->frames==expected_count&&!memcmp(a->data[0],expected,a->frames*sizeof(float));
}
static void output_frames(obs_source_t *src, const float *samples, size_t n, uint64_t timestamp,
                          uint64_t *nframes, unsigned *differences) {
    struct obs_source_audio audio = {.data={(const uint8_t *)samples},.frames=(uint32_t)n,
        .speakers=SPEAKERS_MONO,.format=AUDIO_FORMAT_FLOAT_PLANAR,.samples_per_sec=48000,
        .timestamp=timestamp};
    expected=samples; expected_count=n; passed=false; obs_source_output_audio(src,&audio);
    if (!passed) ++*differences;
    *nframes += n;
}

#ifdef OBS_LAN_FIXTURE_STAGED_FEED
static bool fixture_marker(const char *directory, const char *name) {
    char path[4096];
    int size = snprintf(path, sizeof(path), "%s/%s", directory, name);
    if (size < 0 || (size_t)size >= sizeof(path)) return false;
    FILE *marker = fopen(path, "rb");
    if (!marker) return false;
    fclose(marker);
    return true;
}

#ifdef __APPLE__
static void shutdown_barrier(void *unused) { (void)unused; }
#endif

static bool phase_ready(const char *directory, unsigned phase, obs_source_t *filter,
                        obs_source_t *src, uint64_t *next, uint64_t *nframes, unsigned *differences) {
    char marker[4096];
    int length = snprintf(marker, sizeof(marker), "%s/feed-%u", directory, phase);
    if (length < 0 || (size_t)length >= sizeof(marker)) return false;
    const uint64_t deadline = os_gettime_ns() + 620000000000ull;
    bool requested_argos = false;
    const bool keep_audio_clock = phase == 2 && fixture_marker(directory,"windows-product-budget");
    const float silence[480] = {0};
    uint64_t silent_blocks = 0;
    while (os_gettime_ns() < deadline) {
        if (!requested_argos && phase == 2 && fixture_marker(directory, "click-argos")) {
            obs_properties_t *props = obs_source_properties(filter);
            obs_property_t *button = props ? obs_properties_get(props, "prepare_argos") : NULL;
            if (button && obs_property_visible(button)) {
                obs_property_button_clicked(button, filter);
                requested_argos = true;
            }
            if (props) obs_properties_destroy(props);
        }
        FILE *f = fopen(marker, "rb");
        if (f) {
            fclose(f);
            if (keep_audio_clock)
                printf("OBS fixture delivered %llu contiguous silent blocks between engines\n", (unsigned long long)silent_blocks);
            return true;
        }
        if (keep_audio_clock) {
            output_frames(src,silence,480,*next,nframes,differences);
            ++silent_blocks;
            *next += 10000000ull;
            os_sleepto_ns(*next);
        } else {
            os_sleep_ms(50);
        }
    }
    return false;
}
#endif

int main(int argc,char **argv){
#if defined(_WIN32) && !defined(OBS_LAN_FIXTURE_STAGED_FEED)
    if(argc!=2)return 1;
    FILE *in=NULL;if(fopen_s(&in,argv[1],"rb")||!in)return 1;
    const char *module_path="./obs-lan-interpreter.dll", *resources=".";
#else
#ifdef OBS_LAN_FIXTURE_STAGED_FEED
    if(argc!=5)return 1;
#else
    if(argc!=4)return 1;
#endif
    FILE *in=fopen(argv[1],"rb");if(!in)return 1;
    const char *module_path=argv[2], *resources=argv[3];
#endif
    struct obs_audio_info ai={48000,SPEAKERS_MONO};
    if(!obs_startup("en-US",NULL,NULL)||!obs_reset_audio(&ai))return 2;
    obs_module_t *m=NULL;if(obs_open_module(&m,module_path,resources)||!obs_init_module(m))return 3;
    obs_register_source(&source_info);
    obs_source_t *src=obs_source_create("pilot_fixture","Fixture",NULL,NULL);
    obs_data_t *defaults=obs_data_create();
    const char *model_override=getenv("OBS_LAN_FIXTURE_MODEL");
    if (model_override) obs_data_set_string(defaults,"whisper_model",model_override);
    const char *engine_override=getenv("OBS_LAN_FIXTURE_ENGINE");
    if (engine_override) obs_data_set_string(defaults,"translation_engine",engine_override);
    if (getenv("OBS_LAN_FIXTURE_SPEECH_GATES")) {
        obs_data_set_bool(defaults,"experimental_silero",true);
        obs_data_set_bool(defaults,"experimental_smart_turn",true);
    }
#if defined(_WIN32) && defined(OBS_LAN_FIXTURE_STAGED_FEED)
    if (getenv("OBS_LAN_FIXTURE_REQUIRE_KEY"))
        obs_data_set_string(defaults, "fixed_lan_access", "key");
#endif
    obs_source_t *filter=obs_source_create("lan_interpreter_capture","Capture",defaults,NULL);
    obs_data_release(defaults);
    if(!src||!filter)return 4;
    if(getenv("OBS_LAN_PILOT_READY")){
        obs_properties_t *props=obs_source_properties(filter);
        obs_property_t *status=props?obs_properties_get(props,"radio_status"):NULL;
        bool active=status && strstr(obs_property_description(status),"Radio activa");
        if (engine_override && !strcmp(engine_override,"argos")) {
            obs_property_t *engine=props?obs_properties_get(props,"translation_engine"):NULL;
            bool argos=false;
            for (size_t i=0;engine && i<obs_property_list_item_count(engine);++i)
                if (!strcmp(obs_property_list_item_string(engine,i),"argos")) argos=true;
            if (!argos) { if(props)obs_properties_destroy(props); return 12; }
        }
        if(props)obs_properties_destroy(props);
        if(!active)return 11;
        printf("OBS radio status: active\n");
    }
#ifdef __APPLE__
    const char *ui = getenv("OBS_LAN_FIXTURE_MODEL_UI");
    if (ui) {
        if (setenv("OBS_LAN_PILOT_MODEL_STATE", ui, 1)) return 13;
        obs_properties_t *props = obs_source_properties(filter);
        obs_property_t *progress = props ? obs_properties_get(props, "model_progress") : NULL;
        const char *caption = progress ? obs_property_description(progress) : "";
        bool correct = progress && obs_property_get_type(progress) == OBS_PROPERTY_TEXT &&
            obs_property_text_type(progress) == OBS_TEXT_INFO &&
            strstr(caption, "60%") && strstr(caption, "60 / 100 MB") &&
            strstr(caption, "Activo: base") && strstr(caption, "\xE2\x96\x88");
        if (props) obs_properties_destroy(props);
        if (!correct) return 14;
        puts("OBS native properties: 60% byte bar and active Base while downloading Small");
    }
#endif
    if(getenv("OBS_LAN_PILOT_SETTINGS")){
        obs_data_t *config=obs_source_get_settings(filter);
        obs_data_set_string(config,"keywords","ENFA, familia");
        obs_source_update(filter,config);obs_data_release(config);
    }
#ifdef OBS_LAN_FIXTURE_STAGED_FEED
    const bool enable_late = fixture_marker(argv[4], "enable-late");
#elif defined(_WIN32)
    const bool enable_late = getenv("OBS_LAN_FIXTURE_ENABLE_LATE") != NULL;
#else
    const bool enable_late = false;
#endif
    if (enable_late) obs_source_set_enabled(filter, false);
    obs_source_filter_add(src,filter);obs_source_add_audio_capture_callback(src,verify,NULL);
    uint64_t nframes=0;
    unsigned differences=0;
    if (enable_late) {
        float quiet[480] = {0};
        uint64_t start = os_gettime_ns();
        for (unsigned block = 0; block < 1400; ++block) {
            uint64_t at = start + (uint64_t)block * 10000000ull;
            output_frames(src,quiet,480,at,&nframes,&differences);
            os_sleepto_ns(at + 10000000ull);
        }
        obs_source_set_enabled(filter, true);
        puts("OBS fixture: enabled filter after 14 seconds");
        fflush(stdout);
    }
    unsigned repeats = 1;
#ifdef OBS_LAN_FIXTURE_STAGED_FEED
    repeats = 2;
    uint64_t next = 0;
#endif
    float samples[480];
    for (unsigned phase = 1; phase <= repeats; ++phase) {
#ifdef OBS_LAN_FIXTURE_STAGED_FEED
        if (!phase_ready(argv[4], phase, filter, src, &next, &nframes, &differences)) return 17;
        obs_properties_t *live = obs_source_properties(filter);
        obs_property_t *ready = live ? obs_properties_get(live, "radio_status") : NULL;
        bool active = ready && strstr(obs_property_description(ready), "Radio activa");
        bool qr = live && obs_properties_get(live, "radio_qr");
        if (phase == 2 && fixture_marker(argv[4], "select-argos")) {
            obs_property_t *engine = live ? obs_properties_get(live, "translation_engine") : NULL;
            bool offered = false;
            for (size_t n = 0; engine && n < obs_property_list_item_count(engine); ++n)
                if (!strcmp("argos", obs_property_list_item_string(engine, n))) offered = true;
            if (!offered) {
                if (live) obs_properties_destroy(live);
                return 21;
            }
            obs_data_t *selected = obs_source_get_settings(filter);
            obs_data_set_string(selected, "translation_engine", "argos");
            obs_source_update(filter, selected);
            obs_data_release(selected);
            puts("OBS settings selected Argos ES to EN");
        }
        if (live) obs_properties_destroy(live);
        if (!active || !qr) return 19;
        rewind(in);
#endif
        uint64_t now = os_gettime_ns(), phase_frames = 0;
#ifdef OBS_LAN_FIXTURE_STAGED_FEED
        if (phase == 2 && fixture_marker(argv[4], "windows-product-budget")) now = next;
#endif
        size_t n;
        while((n=fread(samples,sizeof(float),480,in))>0){
            output_frames(src,samples,n,now+phase_frames*1000000000ull/48000,&nframes,&differences);
            phase_frames+=n;
            os_sleepto_ns(now+phase_frames*1000000000ull/48000);
        }
#ifdef OBS_LAN_FIXTURE_STAGED_FEED
        next = now+phase_frames*1000000000ull/48000;
        char done[4096];
        int length = snprintf(done, sizeof(done), "%s/fed-%u", argv[4], phase);
        if (length < 0 || (size_t)length >= sizeof(done)) return 18;
        FILE *f = fopen(done, "wb");
        if (!f) return 18;
        fclose(f);
#endif
    }
    bool acknowledged = true;
#ifdef OBS_LAN_FIXTURE_STAGED_FEED
    /* Closing libOBS closes the companion owner pipe. Keep it open after the
     * final PCM until the test listener validates the translated WAV, rather
     * than assuming the first Argos load fits inside the trailing silence. */
    const bool slow_intel_argos = fixture_marker(argv[4], "intel-argos-budget");
    const bool windows_product = fixture_marker(argv[4], "windows-product-budget");
    const uint64_t ack_deadline = os_gettime_ns() +
        (windows_product ? 110000000000ull : (slow_intel_argos ? 90000000000ull : 30000000000ull));
    while (!fixture_marker(argv[4], "packet-2") && os_gettime_ns() < ack_deadline)
        os_sleep_ms(25);
    acknowledged = fixture_marker(argv[4], "packet-2");
    if (!acknowledged)
        fputs("Final speech packet was not acknowledged before the fixture timeout\n", stderr);
#endif
    fclose(in);
    obs_source_remove_audio_capture_callback(src,verify,NULL);
    obs_source_filter_remove(src,filter);obs_source_release(filter);obs_source_release(src);
#if defined(__APPLE__) && defined(OBS_LAN_FIXTURE_STAGED_FEED)
    /* libOBS's own destroy barrier returns early when no video thread was started.
     * The audio-only feeder must drain active audio and queued destructions
     * before obs_shutdown frees registered types and unloads the module. */
    fputs("OBS fixture: draining audio and source destruction\n", stderr);
    obs_queue_task(OBS_TASK_AUDIO, shutdown_barrier, NULL, true);
    obs_queue_task(OBS_TASK_DESTROY, shutdown_barrier, NULL, true);
    fputs("OBS fixture: calling obs_shutdown\n", stderr);
#endif
    obs_shutdown();
#if defined(__APPLE__) && defined(OBS_LAN_FIXTURE_STAGED_FEED)
    fputs("OBS fixture: obs_shutdown returned\n", stderr);
#endif
    printf("OBS original verified: %llu frame(s), %u mismatched block(s)\n",(unsigned long long)nframes,differences);
    return !acknowledged ? 22 : nframes && !differences ? 0 : 10;
}
