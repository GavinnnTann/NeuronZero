// i2c_scan.cpp - an I2C scanner on the CYD's screen.
//
// Built only by the `i2cscan` env (pio run -e i2cscan -t upload). Every two
// seconds it scans 0x01-0x7E with SDA/SCL as wired (22/27) and swapped, and
// draws both results, plus the idle level of each line - a line that reads
// low with nothing talking is shorted or has lost its pull-up.
#include <Arduino.h>
#include <TFT_eSPI.h>
#include <Wire.h>

constexpr int PIN_SDA = 22;     // CN1, as main.cpp
constexpr int PIN_SCL = 27;

TFT_eSPI tft;

const char *name(uint8_t a) {
    if (a >= 0x20 && a <= 0x27) return "MCP23017";
    if (a >= 0x2C && a <= 0x2F) return "MCP4461";
    return "";
}

// Scan one pin order; draw the result at row y. Returns devices found.
int scanAt(int sda, int scl, int y) {
    Wire.end();
    pinMode(sda, INPUT);
    pinMode(scl, INPUT);
    bool sdaHigh = digitalRead(sda), sclHigh = digitalRead(scl);
    Wire.begin(sda, scl, 100000);

    char line[48];
    snprintf(line, sizeof line, "SDA=%d %s  SCL=%d %s", sda,
             sdaHigh ? "high" : "LOW", scl, sclHigh ? "high" : "LOW");
    tft.setTextColor(sdaHigh && sclHigh ? TFT_LIGHTGREY : TFT_RED, TFT_BLACK);
    tft.drawString(line, 10, y, 2);
    Serial.printf("%s:", line);

    int n = 0;
    for (uint8_t a = 1; a < 127; a++) {
        Wire.beginTransmission(a);
        if (Wire.endTransmission() != 0) continue;
        snprintf(line, sizeof line, "0x%02X  %s", a, name(a));
        tft.setTextColor(TFT_GREEN, TFT_BLACK);
        if (n < 5) tft.drawString(line, 20, y + 20 + n * 18, 2);
        Serial.printf(" 0x%02X", a);
        n++;
    }
    if (n == 0) {
        tft.setTextColor(TFT_RED, TFT_BLACK);
        tft.drawString("no devices", 20, y + 20, 2);
    }
    Serial.println(n ? "" : " nothing");
    return n;
}

void setup() {
    Serial.begin(115200);
    tft.init();
    tft.setRotation(1);
}

void loop() {
    static uint32_t pass = 0;
    tft.fillScreen(TFT_BLACK);
    tft.setTextColor(TFT_WHITE, TFT_BLACK);
    char title[32];
    snprintf(title, sizeof title, "I2C scan #%lu", (unsigned long)++pass);
    tft.drawString(title, 10, 6, 4);

    tft.setTextColor(TFT_CYAN, TFT_BLACK);
    tft.drawString("as wired", 220, 40, 2);
    scanAt(PIN_SDA, PIN_SCL, 40);
    tft.setTextColor(TFT_CYAN, TFT_BLACK);
    tft.drawString("swapped", 220, 140, 2);
    scanAt(PIN_SCL, PIN_SDA, 140);
    delay(2000);
}
