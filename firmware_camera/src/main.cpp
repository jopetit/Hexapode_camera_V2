#include <Arduino.h>
#include <esp_camera.h>
#include "camera_config.hpp"

static bool ready = false;
static uint32_t total = 0, valid = 0, errors = 0;
static const char* failure = "";
static esp_err_t initError = ESP_OK;

void setup() {
    Serial.begin(115200);
    const uint32_t start = millis();
    while (!Serial && millis() - start < 5000) delay(10);
    Serial.println("\nHEXAPODE CAMERA V2 - v0.1.0");
    Serial.printf("PSRAM: %lu bytes, free: %lu bytes\n", (unsigned long)ESP.getPsramSize(), (unsigned long)ESP.getFreePsram());
    if (!psramFound()) { failure = "PSRAM not detected"; return; }
    camera_config_t config = makeCameraConfig();
    initError = esp_camera_init(&config);
    if (initError != ESP_OK) { failure = "Camera initialization failed"; return; }
    ready = true;
    Serial.println("Camera initialized");
}

void loop() {
    if (!ready) {
        Serial.printf("ERROR: %s (0x%X)\n", failure, (unsigned)initError);
        delay(2000);
        return;
    }
    ++total;
    const uint32_t start = millis();
    camera_fb_t* fb = esp_camera_fb_get();
    const uint32_t elapsed = millis() - start;
    if (!fb) {
        ++errors;
        Serial.printf("Frame %lu: capture FAILED | errors=%lu\n", (unsigned long)total, (unsigned long)errors);
    } else {
        const bool jpeg = fb->buf && fb->len >= 4 && fb->format == PIXFORMAT_JPEG && fb->buf[0] == 0xFF && fb->buf[1] == 0xD8 && fb->buf[fb->len-2] == 0xFF && fb->buf[fb->len-1] == 0xD9;
        const bool ok = jpeg && fb->width == 320 && fb->height == 240;
        if (ok) ++valid; else ++errors;
        sensor_t* sensor = esp_camera_sensor_get();
        Serial.printf("Frame %lu | PID=0x%04X | %ux%u | %lu bytes | %lu ms | JPEG=%s | valid=%lu errors=%lu\n", (unsigned long)total, sensor ? (unsigned)sensor->id.PID : 0, (unsigned)fb->width, (unsigned)fb->height, (unsigned long)fb->len, (unsigned long)elapsed, ok ? "OK" : "INVALID", (unsigned long)valid, (unsigned long)errors);
        esp_camera_fb_return(fb);
    }
    delay(1000);
}
