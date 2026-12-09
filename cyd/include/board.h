// board.h - the host side of the relay board's connector.
//
// One I2C bus and one readback line, identical whether the other end is the
// relay board or the CMOD A7 that emulates it:
//
//   0x20        MCP23017: GPA0-GPA7 = pixels P0-P7, GPB0 = P8
//   0x2C-0x2E   MCP4461 x3: twelve wiper registers, W1-W9, BC, BM, BF
//   MATCH       low when the output relay K10 has pulled in
//
// The MCP4461 command format and addresses follow the datasheet as used in
// simulation_report.md 9.5 - confirm them against the part before trusting
// a physical board; the FPGA implements exactly this.
#pragma once
#include <Arduino.h>
#include <Wire.h>

#include "calib.h"
#include "neuron.h"

namespace board {

constexpr uint8_t ADDR_GPIO = 0x20;
constexpr uint8_t ADDR_POT[3] = {0x2C, 0x2D, 0x2E};
// Volatile wiper register of channels 0-3 on an MCP4461.
constexpr uint8_t WIPER_REG[4] = {0x00, 0x01, 0x06, 0x07};

// On the relay board, channels 1 and 2 of every pot are wired with AVCC on
// B and AGND on A - their pins run B, W, A where 0 and 3 run A, W, B - so
// their wipers fall as the code rises. Code c is sent as 256 - c, an exact
// mirror, and read back the same way. The CMOD A7 emulator models the pots
// as designed: build with -D POT_P1_P2_SWAPPED=0 for it.
#ifndef POT_P1_P2_SWAPPED
#define POT_P1_P2_SWAPPED 1
#endif
inline uint16_t wireCode(int ch, uint16_t c) {
    return POT_P1_P2_SWAPPED && (ch == 1 || ch == 2) ? 256 - c : c;
}

struct Status {
    bool gpio = false;
    bool pot[3] = {false, false, false};
    bool ok() const { return gpio && pot[0] && pot[1] && pot[2]; }
};

inline bool probe(uint8_t addr) {
    Wire.beginTransmission(addr);
    return Wire.endTransmission() == 0;
}

inline Status detect() {
    Status s;
    s.gpio = probe(ADDR_GPIO);
    for (int i = 0; i < 3; i++) s.pot[i] = probe(ADDR_POT[i]);
    return s;
}

// Make the nine pixel pins outputs, all dark. The MCP23017 powers up with
// every pin an input, so nothing reaches the relays until this runs.
inline bool configure() {
    Wire.beginTransmission(ADDR_GPIO);
    Wire.write(0x00);            // IODIRA, then IODIRB
    Wire.write(0x00);            // GPA0-GPA7 outputs
    Wire.write(0xFE);            // GPB0 output, GPB1-GPB7 inputs
    if (Wire.endTransmission() != 0) return false;
    Wire.beginTransmission(ADDR_GPIO);
    Wire.write(0x14);            // OLATA, then OLATB
    Wire.write(0x00);
    Wire.write(0x00);
    return Wire.endTransmission() == 0;
}

// Present a frame: bit i of pixels is P(i), P0 top-left in reading order.
// GPIOA and GPIOB go in one transaction, so all nine land together.
inline bool present(uint16_t pixels) {
    Wire.beginTransmission(ADDR_GPIO);
    Wire.write(0x12);            // GPIOA, then GPIOB
    Wire.write(uint8_t(pixels & 0xFF));
    Wire.write(uint8_t((pixels >> 8) & 0x01));
    return Wire.endTransmission() == 0;
}

// The board's calibration (calib.h): empty until connect has measured it,
// and then every program is corrected through it on the way to the pots.
inline calib::Cal &calibration() {
    static calib::Cal cal;
    return cal;
}

// Write the twelve wiper codes (0-256) exactly as given: one transaction
// per pot, four command/data pairs each. The calibration's own probes.
inline bool programRaw(const uint16_t codes[12]) {
    for (int chip = 0; chip < 3; chip++) {
        Wire.beginTransmission(ADDR_POT[chip]);
        for (int ch = 0; ch < 4; ch++) {
            uint16_t c = wireCode(ch, codes[chip * 4 + ch]);
            Wire.write(uint8_t((WIPER_REG[ch] << 4) | ((c >> 8) & 0x01)));
            Wire.write(uint8_t(c & 0xFF));
        }
        if (Wire.endTransmission() != 0) return false;
    }
    return true;
}

// Write a program: its codes corrected for this board's pots, so the node
// sums what the program was trained to.
inline bool program(const uint16_t codes[12]) {
    uint16_t fixed[12];
    calibration().apply(codes, fixed);
    return programRaw(fixed);
}

// Read one volatile wiper back: a read command, a repeated START, two bytes.
inline bool readWiper(int chip, int ch, uint16_t &value) {
    Wire.beginTransmission(ADDR_POT[chip]);
    Wire.write(uint8_t((WIPER_REG[ch] << 4) | 0x0C));
    if (Wire.endTransmission(false) != 0) return false;
    if (Wire.requestFrom(ADDR_POT[chip], uint8_t(2)) != 2) return false;
    uint8_t hi = Wire.read(), lo = Wire.read();
    value = wireCode(ch, uint16_t((hi & 0x01) << 8) | lo);
    return true;
}

// Write one wiper, as programRaw writes all twelve.
inline bool writeWiper(int chip, int ch, uint16_t c) {
    c = wireCode(ch, c);
    Wire.beginTransmission(ADDR_POT[chip]);
    Wire.write(uint8_t((WIPER_REG[ch] << 4) | ((c >> 8) & 0x01)));
    Wire.write(uint8_t(c & 0xFF));
    return Wire.endTransmission() == 0;
}

// Program and read back all twelve; returns how many read back correctly
// - against the corrected codes, which are what the pots were sent.
inline int programVerified(const uint16_t codes[12]) {
    uint16_t fixed[12];
    calibration().apply(codes, fixed);
    if (!programRaw(fixed)) return -1;
    int good = 0;
    for (int i = 0; i < 12; i++) {
        uint16_t v;
        if (readWiper(i / 4, i % 4, v) && v == fixed[i]) good++;
    }
    return good;
}

// The node the board's comparator reads, in wiper steps: the neuron's z.
using neuron::nodeSteps;

}  // namespace board
