#include "caption-links.h"
#include <assert.h>

int main(void)
{
    const char *key="key=0123456789abcdef0123456789abcdef";
    char actual[512], expected[512];
    for (size_t i=0;i<4;++i) {
        const struct caption_link_row *row=&caption_links[i];
        const bool mdns=i%2==0;
        const char *path=i<2?"/captions/original":"/captions/translated";
        const char *origin=mdns?"http://fixture.local:8877":"http://192.168.1.5:8877";
        assert(row->mdns==mdns && !strcmp(row->suffix,path));
        assert(caption_link_format("radio-overlays",path,mdns,origin,key,actual,sizeof actual));
        snprintf(expected,sizeof expected,"%s%s",origin,path);
        assert(!strcmp(actual,expected));
        assert(caption_link_format("overlays",path,mdns,origin,key,actual,sizeof actual));
        assert(!strcmp(actual,expected));
        assert(caption_link_format("key",path,mdns,origin,key,actual,sizeof actual));
        snprintf(expected,sizeof expected,"%s%s?%s",origin,path,key);
        assert(!strcmp(actual,expected));
        assert(!caption_link_format("key",path,!mdns,origin,key,actual,sizeof actual));
    }
    assert(!caption_link_format("key","/captions/original",true,"",key,actual,sizeof actual));
    assert(!caption_link_format("key","/captions/original",true,"http://-bad.local:8765",key,actual,sizeof actual));
    assert(!caption_link_format("key","/captions/original",true,"http://bad.local:65536",key,actual,sizeof actual));
    assert(caption_link_format("overlays","/",false,"http://192.168.1.5:8877",key,actual,sizeof actual));
    assert(!strcmp(actual,"http://192.168.1.5:8877/?key=0123456789abcdef0123456789abcdef"));
    return 0;
}
