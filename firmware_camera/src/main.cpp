#include <Arduino.h>
#include <esp_camera.h>
#include "camera_config.hpp"
static bool ready = false;
static uint32_t seq = 0;
static uint32_t crc32(const uint8_t* p, size_t n) {
    uint32_t c = 0xffffffffu;
    while(n--) { c ^= *p++; for(int i=0;i<8;i++) c=(c>>1)^((c&1)?0xedb88320u:0); }
    return ~c;
}
static void put32(uint8_t* p, uint32_t v) { for(int i=0;i<4;i++) p[i]=uint8_t(v>>(8*i)); }
static bool sendAll(const uint8_t* p, size_t n) {
    uint32_t last=millis();
    while(n && Serial) {
        size_t chunk = n > 64 ? 64 : n;
        size_t k=Serial.write(p, chunk);
        if(k) { p+=k; n-=k; last=millis(); Serial.flush(); delay(2); }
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
void loop() {
    if(!Serial || !Serial.available()) { delay(5); return; }
    if(Serial.read()!='C') return;
    uint8_t h[16]={'H','X','J','2'};
    put32(h+4,++seq);
    camera_fb_t* fb=ready?esp_camera_fb_get():nullptr;
    bool ok=fb && fb->buf && fb->len>=4 && fb->len<=262144 && fb->format==PIXFORMAT_JPEG && fb->width==320 && fb->height==240 && fb->buf[0]==255 && fb->buf[1]==216 && fb->buf[fb->len-2]==255 && fb->buf[fb->len-1]==217;
    put32(h+8,ok?fb->len:0); put32(h+12,ok?crc32(fb->buf,fb->len):0);
    if(sendAll(h,sizeof(h)) && ok) {
        const bool sent = sendAll(fb->buf,fb->len);
        Serial.flush();
        if(!sent) delay(100);
    }
    if(fb) esp_camera_fb_return(fb);
}
