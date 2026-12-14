#include <Arduino.h>
#include <esp_camera.h>
#include "camera_config.hpp"
static bool ready = false;
static uint32_t seq = 0;
static bool active = false;
static char command[40];
static size_t used = 0;
static uint32_t crc32(const uint8_t* p, size_t n) {
    uint32_t c = 0xffffffffu;
    while(n--) { c ^= *p++; for(int i=0;i<8;i++) c=(c>>1)^((c&1)?0xedb88320u:0); }
    return ~c;
}
static void put32(uint8_t* p, uint32_t v) { for(int i=0;i<4;i++) p[i]=uint8_t(v>>(8*i)); }
static bool sendAll(const uint8_t* p, size_t n) {
    uint32_t last=millis();
    while(n && Serial) {
        size_t chunk = n > 1024 ? 1024 : n;
        int available = Serial.availableForWrite();
        if (available <= 0) { if (millis()-last>1000) return false; delay(1); continue; }
        if (chunk > size_t(available)) chunk = size_t(available);
        size_t k=Serial.write(p, chunk);
        if(k) { p+=k; n-=k; last=millis(); }
        else { if(millis()-last>2000) return false; delay(1); }
    }
    return n==0;
}
void setup() {
    Serial.begin(115200);
    if(!psramFound()) return;
    camera_config_t cfg=makeCameraConfig();
    ready=esp_camera_init(&cfg)==ESP_OK;
}
static void capture() {
    uint8_t h[16]={'H','X','J','2'};
    put32(h+4,++seq);
    camera_fb_t* fb=ready?esp_camera_fb_get():nullptr;
    bool ok=fb && fb->buf && fb->len>=4 && fb->len<=262144 && fb->format==PIXFORMAT_JPEG && fb->width==320 && fb->height==240 && fb->buf[0]==255 && fb->buf[1]==216 && fb->buf[fb->len-2]==255 && fb->buf[fb->len-1]==217;
    put32(h+8,ok?fb->len:0); put32(h+12,ok?crc32(fb->buf,fb->len):0);
    if(sendAll(h,sizeof(h)) && ok) {
        if (!sendAll(fb->buf,fb->len)) active = false;
    }
    if(fb) esp_camera_fb_return(fb);
}

static void reply(const char* prefix, const char* token) {
    char line[64];
    int n = snprintf(line, sizeof(line), "%s %s\n", prefix, token);
    if(n > 0 && n < int(sizeof(line))) sendAll(reinterpret_cast<const uint8_t*>(line), n);
}
void loop() {
    if (!Serial) { active=false; used=0; delay(5); return; }
    if (!Serial.available()) { delay(1); return; }
    int c=Serial.read();
    if(c=='\n') {
        command[used]=0; used=0;
        if(strncmp(command,"HELLO ",6)==0 && strlen(command+6)==16) {
            active=ready; reply(ready?"READY":"ERROR",command+6);
        } else if(strncmp(command,"STOP ",5)==0) {
            active=false; reply("IDLE",command+5);
        } else if(strcmp(command,"C")==0 && active) capture();
    } else if(c=='\r') {} else if(c>=32 && c<=126 && used<sizeof(command)-1) command[used++]=char(c);
    else used=0;
}
