#ifndef LAN_NATIVE_MACOS_H
#define LAN_NATIVE_MACOS_H

#include <stdbool.h>

/* Apple Silicon-only, in the opt-in native bundle. */
bool lan_native_start(const char *runtime);
const char *lan_native_path(const char *name);
const char *lan_native_status(void);
bool lan_native_qr(void);
bool lan_native_argos(void);
const char *lan_native_argos_status(void);
bool lan_native_argos_can_prepare(void);
bool lan_native_argos_prepare(void);
bool lan_native_voice_error(void);
bool lan_native_retry_voice(void);
#ifdef OBS_LAN_THIN_COMPANION
bool lan_native_runtime_error(void);
bool lan_native_retry_runtime(void);
#endif
void lan_native_stop(void);

#endif
