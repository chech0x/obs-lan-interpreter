#ifndef LAN_INTERPRETER_PANEL_WINDOWS_H
#define LAN_INTERPRETER_PANEL_WINDOWS_H
#include <stdbool.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
void lan_windows_panel_install(void);
void lan_windows_panel_request_open(void);
void lan_windows_panel_remove(void);
bool lan_windows_private_dir(wchar_t *out, size_t cap);
#ifdef __cplusplus
}
class QWidget;
QWidget *lan_windows_make_dock();
void lan_windows_refresh_dock(QWidget *);
bool lan_windows_present_once(QWidget *,bool activated,bool &wasShown);
#endif
#endif
