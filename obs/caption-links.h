#ifndef OBS_LAN_CAPTION_LINKS_H
#define OBS_LAN_CAPTION_LINKS_H

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

struct caption_link_row {
    const char *id, *button, *label, *copy_label, *suffix;
    bool mdns;
};

static const struct caption_link_row caption_links[] = {
    {"original_caption_mdns_url", "copy_original_caption_mdns", "Original (.local)", "Copiar URL del original (.local)", "/captions/original", true},
    {"original_caption_url", "copy_original_caption", "Original (IP)", "Copiar URL del original (IP)", "/captions/original", false},
    {"translated_caption_mdns_url", "copy_translated_caption_mdns", "Traducido (.local)", "Copiar URL del traducido (.local)", "/captions/translated", true},
    {"translated_caption_url", "copy_translated_caption", "Traducido (IP)", "Copiar URL del traducido (IP)", "/captions/translated", false},
    {"fixed_listener_url", "copy_radio_listener", "Radio", "Copiar URL de la radio", "/", false},
};

static bool caption_link_format(const char *mode, const char *suffix, bool mdns,
                                const char *origin, const char *query, char *out, size_t capacity)
{
    if (strncmp(origin,"http://",7) || strncmp(query,"key=",4) ||
        strlen(query)!=36 || strspn(query+4,"0123456789abcdef")!=32)
        return false;
    const char *host=origin+7, *colon=strchr(host,':');
    if (!colon || colon==host)
        return false;
    const char *port=colon+1;
    const size_t len=strlen(port);
    if (!len || len>5 || strspn(port,"0123456789")!=len)
        return false;
    unsigned port_num=0;
    for (size_t i=0;i<len;++i) port_num=10*port_num+(unsigned)(port[i]-'0');
    if (!port_num || port_num>65535)
        return false;
    const size_t host_len=(size_t)(colon-host);
    if (mdns) {
        const char *label_chars="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-";
        if (host_len<7 || host_len>69 || memcmp(colon-6,".local",6) ||
            strspn(host,label_chars)!=host_len-6 || host[0]=='-' || colon[-7]=='-')
            return false;
    } else if (strspn(host,"0123456789.")!=host_len) {
        return false;
    }
    bool fixed=!strcmp(mode,"radio-overlays")||(!strcmp(mode,"overlays")&&strcmp(suffix,"/"));
    const int n=snprintf(out,capacity,"%s%s%s%s",origin,suffix,fixed?"":"?",fixed?"":query);
    return n>=0 && (size_t)n<capacity;
}
#endif
