#ifndef OBS_LAN_WHISPER_CATALOG_H
#define OBS_LAN_WHISPER_CATALOG_H

/* UI mirror of the pinned assets in pilot/mac_assets.py; parity tested in CI. */
struct lan_whisper_model {
    const char *id;
    const char *name;
    const char *choice;
};
static const struct lan_whisper_model lan_whisper_models[] = {
    {"tiny", "Tiny", "Tiny (78 MB)"},
    {"base", "Base", "Base (148 MB)"},
    {"small", "Small", "Small (488 MB)"},
    {"medium", "Medium", "Medium (1.53 GB)"},
    {"large-v1", "Large v1", "Large v1 (3.09 GB)"},
    {"large-v2", "Large v2", "Large v2 (3.09 GB)"},
    {"large-v3", "Large v3", "Large v3 (3.10 GB)"},
    {"large-v3-turbo", "Large v3 Turbo", "Large v3 Turbo (1.62 GB; requiere Argos para ES -> EN)"},
    {"tiny.en", "Tiny.en", "Tiny.en (78 MB; solo ingles)"},
    {"base.en", "Base.en", "Base.en (148 MB; solo ingles)"},
    {"small.en", "Small.en", "Small.en (488 MB; solo ingles)"},
    {"medium.en", "Medium.en", "Medium.en (1.53 GB; solo ingles)"},
    {"small-q5_1", "Small Q5", "Small Q5 (190 MB)"},
    {"medium-q5_0", "Medium Q5", "Medium Q5 (539 MB; experimental)"},
    {"large-v3-q5_0", "Large v3 Q5", "Large v3 Q5 (1.08 GB)"},
};
#define LAN_WHISPER_MODEL_COUNT (sizeof(lan_whisper_models) / sizeof(lan_whisper_models[0]))

#endif
