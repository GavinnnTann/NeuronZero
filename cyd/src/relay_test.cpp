// relay_test.cpp - bring-up for the input relays KI1-KI9 alone.
//
// Built only by the `relaytest` env (pio run -e relaytest -t upload). Needs
// just the level shifter, the MCP23017 at 0x20 and the sink drivers: the
// digipots are not touched. Each relay pulls in on its own for a second,
// KI1 to KI9, then all nine together, then all off, and round again. The
// screen and the serial log say which one should be clicking.
#include <Arduino.h>
#include <TFT_eSPI.h>
#include <Wire.h>

#include "board.h"

constexpr int PIN_SDA = 22;     // CN1, as main.cpp
constexpr int PIN_SCL = 27;
constexpr uint32_t STEP_MS = 1000;

TFT_eSPI tft;

void show(const char *line, uint16_t bits, bool ok) {
    tft.fillScreen(TFT_BLACK);
    tft.setTextColor(ok ? TFT_GREEN : TFT_RED, TFT_BLACK);
    tft.drawString(line, 10, 10, 4);
    // KI1-KI9 as the 3x3 they are on the board, lit when energised.
    for (int i = 0; i < 9; i++) {
        int x = 40 + (i % 3) * 80, y = 60 + (i / 3) * 58;
        bool on = bits & (1u << i);
        tft.fillRoundRect(x, y, 70, 50, 6, on ? TFT_ORANGE : 0x2104);
        tft.setTextColor(on ? TFT_BLACK : TFT_LIGHTGREY);
        char label[5];
        snprintf(label, sizeof label, "KI%d", i + 1);
        tft.drawString(label, x + 16, y + 14, 4);
    }
}

// Log every address that ACKs, with SDA/SCL as wired and swapped, so a
// missing expander can be told apart from crossed wires or a dead bus.
void scan() {
    const int pins[2][2] = {{PIN_SDA, PIN_SCL}, {PIN_SCL, PIN_SDA}};
    for (auto &p : pins) {
        Wire.end();
        Wire.begin(p[0], p[1], 100000);
        Serial.printf("scan SDA=%d SCL=%d:", p[0], p[1]);
        int n = 0;
        for (uint8_t a = 1; a < 127; a++)
            if (board::probe(a)) { Serial.printf(" 0x%02X", a); n++; }
        Serial.println(n ? "" : " nothing");
    }
    Wire.end();
    Wire.begin(PIN_SDA, PIN_SCL, 100000);
}

bool connect() {
    if (!board::probe(board::ADDR_GPIO)) {
        scan();
        return false;
    }
    return board::configure();
}

void setup() {
    Serial.begin(115200);
    tft.init();
    tft.setRotation(1);
    Wire.begin(PIN_SDA, PIN_SCL, 100000);
    Serial.println("relay test: KI1-KI9 in turn");
}

void loop() {
    static int step = 0;                     // 0-8 one relay, 9 all, 10 none
    static bool up = false;
    if (!up) {
        up = connect();
        if (!up) {
            Serial.println("MCP23017 not answering at 0x20 - check shifter/SDA/SCL/power");
            show("no MCP23017 at 0x20", 0, false);
            delay(1000);
            return;
        }
        Serial.println("MCP23017 found, outputs configured");
    }

    uint16_t bits = step < 9 ? (1u << step) : step == 9 ? 0x1FF : 0;
    char line[32];
    if (step < 9) snprintf(line, sizeof line, "KI%d on", step + 1);
    else snprintf(line, sizeof line, step == 9 ? "all on" : "all off");

    bool ok = board::present(bits);
    if (!ok) up = false;                     // lost it: re-probe next time
    Serial.printf("%-8s bits=0x%03X %s\n", line, bits, ok ? "" : "I2C FAILED");
    show(line, bits, ok);

    step = (step + 1) % 11;
    delay(STEP_MS);
}
