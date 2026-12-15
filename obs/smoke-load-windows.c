/* Isolated host load and discovery only; no active profile, audio or companion. */
#include <obs.h>
#include <util/bmem.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "check-filter-parity.h"
int main(int argc,char **argv) {
    if (argc!=3) return 2;
    if (!obs_startup("en-US",NULL,NULL)) return 3;
    obs_module_t *module=NULL;
    if (obs_open_module(&module,argv[1],argv[2])!=0 || !obs_init_module(module)) return 4;
    const char *id=NULL;
    int found=0;
    for(size_t i=0;obs_enum_source_types(i,&id);++i)
        if(!strcmp(id,"lan_interpreter_capture")) found=1;
    char *owner=obs_find_module_file(module,"native-runtime/windows-owner.exe");
    char *bootstrap=obs_find_module_file(module,"native-runtime/bootstrap/windows-runtime.ps1");
    int ready=found && owner && bootstrap;
    if (getenv("OBS_LAN_CHECK_FILTER_PARITY"))
        ready = lan_check_filter_parity(module) && ready;
    bfree(owner); bfree(bootstrap);
    if (ready) puts("Production libOBS plugin and thin resources loaded without starting a companion");
    obs_shutdown();
    return ready?0:5;
}
