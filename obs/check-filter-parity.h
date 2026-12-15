#ifndef LAN_CHECK_FILTER_PARITY_H
#define LAN_CHECK_FILTER_PARITY_H

#include <obs.h>
#include <util/bmem.h>
#include <stdio.h>

/* Shared UI contract: only put platform-independent controls here.
 * Exercise this on the extracted production module, not a fixture DLL. */
static bool lan_check_filter_parity(obs_module_t *module)
{
    static const struct {
        const char *id;
        enum obs_property_type type;
    } common[] = {
        {"experimental_silero", OBS_PROPERTY_BOOL},
        {"experimental_smart_turn", OBS_PROPERTY_BOOL},
    };
    obs_properties_t *props = obs_get_source_properties("lan_interpreter_capture");
    if (!props) {
        fputs("Filter parity: OBS did not expose Interpreter properties\n", stderr);
        return false;
    }
    bool pass = true;
    for (size_t i = 0; i < sizeof(common) / sizeof(common[0]); ++i) {
        obs_property_t *property = obs_properties_get(props, common[i].id);
        if (!property || obs_property_get_type(property) != common[i].type ||
            !obs_property_visible(property) || !obs_property_enabled(property)) {
            fprintf(stderr, "Filter parity: %s missing, hidden, disabled or wrong type\n", common[i].id);
            pass = false;
        }
    }
    char *model = obs_find_module_file(module, "native-runtime/filters/silero-vad.onnx");
    if (!model) {
        fputs("Filter parity: Silero model missing from the package\n", stderr);
        pass = false;
    }
    bfree(model);
    obs_properties_destroy(props);
    return pass;
}
#endif
