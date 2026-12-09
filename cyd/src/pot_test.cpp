// pot_test.cpp - digipot and comparator bench test, driven from the screen.
//
// Built only by the `pottest` env (pio run -e pottest -t upload). Needs the
// three MCP4461s and MATCH; the MCP23017 may be absent - with it gone, KI1-KI9
// and so K1-K9 stay open, the weight wipers are unloaded, and only BC, BM and
// BF reach NODE. Six tabs:
//
//   MANUAL  pick a channel, set its code, read it back, meter the wiper
//   SWEEP   every channel through a set of codes; type in what the meter
//           reads, and RESULTS fits offset, gain and worst error per channel.
//           Readings are kept in flash; restart (tapped twice) clears them
//   COMP    BC = BM = BF = c, so NODE = AVCC*c/256; finds where MATCH turns
//           on and off, against the code VREF predicts
//   CAL     the measured AVCC and VREF the expected values are worked from,
//           kept in flash
//   SCAN    every address on the bus, as wired and with SDA/SCL swapped,
//           against the four the board should have
//   RELAY   KI1-KI9 through the MCP23017, by hand or cycling; each Kn
//           follows its KIn. Leaving the tab drops them all
//
// Every write, reading and result is also logged on serial (115200).
#include <Arduino.h>
#include <Preferences.h>
#include <TFT_eSPI.h>
#include <Wire.h>
#include <XPT2046_Touchscreen.h>

#include "board.h"

// --- pins and touch: as main.cpp -------------------------------------
constexpr int PIN_SDA = 22;
constexpr int PIN_SCL = 27;
constexpr int PIN_MATCH = 35;   // active low: K10 pulled in
constexpr int T_CLK = 25, T_MISO = 39, T_MOSI = 32, T_CS = 33, T_IRQ = 36;
constexpr int TS_X_MIN = 200, TS_X_MAX = 3700, TS_Y_MIN = 240, TS_Y_MAX = 3800;

constexpr uint16_t BG = TFT_BLACK, PANEL = 0x2124, EDGE = 0x4A69,
                   GREEN = 0x2E6A, RED = 0xE8E4, AMBER = 0xFD20,
                   CYAN = 0x2D7F, TEXT = 0xCE59;

TFT_eSPI tft;
SPIClass touchSpi(VSPI);
XPT2046_Touchscreen ts(T_CS, T_IRQ);
Preferences prefs;

// --- the twelve channels ----------------------------------------------
constexpr int N = 12;
const char *NAME[N] = {"W1", "W2", "W3", "W4", "W5", "W6",
                       "W7", "W8", "W9", "BC", "BM", "BF"};
// Where to put the red probe (black on AGND).
const char *PROBE[N] = {
    "K1 contact, wiper side", "K2 contact, wiper side",
    "K3 contact, wiper side", "K4 contact, wiper side",
    "K5 contact, wiper side", "K6 contact, wiper side",
    "K7 contact, wiper side", "K8 contact, wiper side",
    "K9 contact, wiper side", "U8A out (BUF_BC) or wiper",
    "R12, wiper end",         "R14, wiper end"};

uint16_t code[N];               // what each wiper was last sent
float avcc = 5.000f, vref = 2.500f;

float expected(uint16_t c) { return avcc * c / 256.0f; }
bool matchLit() { return digitalRead(PIN_MATCH) == LOW; }

bool writeCode(int ch, int c) {
    c = constrain(c, 0, 256);
    bool ok = board::writeWiper(ch / 4, ch % 4, c);
    if (ok) code[ch] = c;
    Serial.printf("write %s = %d %s\n", NAME[ch], c, ok ? "" : "FAILED");
    return ok;
}

int readBack(int ch) {
    uint16_t v;
    return board::readWiper(ch / 4, ch % 4, v) ? int(v) : -1;
}

void writeAll(int c) {
    for (int i = 0; i < N; i++) writeCode(i, c);
}

// --- buttons: rebuilt by every full redraw -----------------------------
struct Btn { int x, y, w, h, id; };
Btn btns[40];
int nBtn = 0;

void button(int id, int x, int y, int w, int h, const String &label,
            uint16_t fill = PANEL, uint16_t ink = TFT_WHITE) {
    if (nBtn < 40) btns[nBtn++] = {x, y, w, h, id};
    tft.fillRoundRect(x, y, w, h, 5, fill);
    tft.drawRoundRect(x, y, w, h, 5, EDGE);
    tft.setTextColor(ink, fill);
    tft.setTextDatum(MC_DATUM);
    tft.drawString(label, x + w / 2, y + h / 2 + 1, 2);
    tft.setTextDatum(TL_DATUM);
}

int buttonAt(int x, int y) {
    for (int i = 0; i < nBtn; i++)
        if (x >= btns[i].x && x < btns[i].x + btns[i].w &&
            y >= btns[i].y && y < btns[i].y + btns[i].h)
            return btns[i].id;
    return -1;
}

// Button ids. Tabs first, then each screen's own.
enum {
    T_MANUAL, T_SWEEP, T_COMP, T_CAL, T_SCAN, T_RELAY,
    M_PREV = 10, M_NEXT, M_M16, M_M1, M_P1, M_P16, M_TYPE, M_ALL,
    M_PRESET = 20,                       // 20-24: 0, 64, 128, 192, 256
    S_PREV = 30, S_ENTER, S_NEXT, S_RESTART, S_RESULTS, S_POINTS, S_SCOPE,
    S_BACK,
    C_RUN = 40, C_M1, C_P1, C_BELOW, C_ABOVE,
    K_ROOT = 50, K_DOT = 60, K_DEL, K_OK, K_CANCEL,  // 50-59: digits
    A_AVCC = 70, A_VREF, A_SAVE, A_RESET,
    R_KI = 80,                                       // 80-88: KI1-KI9
    R_ALLON = 90, R_ALLOFF, R_CYCLE,
    N_RESCAN = 95,
};

enum Tab { MANUAL, SWEEP, COMP, CAL, SCAN, RELAY } tab = MANUAL;

// --- keypad: a modal number entry --------------------------------------
enum KpFor { KP_NONE, KP_CODE, KP_SWEEP, KP_AVCC, KP_VREF } kpFor = KP_NONE;
String kpText, kpTitle;

void redraw();

void openKeypad(KpFor what, const String &title) {
    kpFor = what;
    kpTitle = title;
    kpText = "";
    redraw();
}

// --- MANUAL ------------------------------------------------------------
int sel = 0;

// --- SWEEP -------------------------------------------------------------
const uint16_t PTS3[] = {0, 128, 256};
const uint16_t PTS5[] = {0, 64, 128, 192, 256};
const uint16_t PTS9[] = {0, 32, 64, 96, 128, 160, 192, 224, 256};
int ptsMode = 1;                       // 0: 3 codes, 1: 5, 2: 9
bool scopeAll = true;                  // every channel, or just `sel`
int step = 0;
bool showResults = false;
// Volts, NAN until read, by code / 32: every code set is a subset of the
// 9-code one, so changing sets keeps what has been read. Kept in flash.
float meas[N][9];
bool restartArmed = false;             // restart wants a second tap
// The 5 kOhm MCP4461's zero- and full-scale error: up to ~6 LSB (calib.h).
constexpr float SPEC_LSB = 6.0f;

int nPts() { return ptsMode == 0 ? 3 : ptsMode == 1 ? 5 : 9; }
uint16_t ptCode(int k) {
    return ptsMode == 0 ? PTS3[k] : ptsMode == 1 ? PTS5[k] : PTS9[k];
}
float &reading(int ch, int k) { return meas[ch][ptCode(k) / 32]; }
int nSteps() { return (scopeAll ? N : 1) * nPts(); }
int stepCh(int s) { return scopeAll ? s / nPts() : sel; }
int stepPt(int s) { return s % nPts(); }

void saveMeas() { prefs.putBytes("meas", meas, sizeof meas); }

void clearMeas() {
    for (auto &row : meas)
        for (float &v : row) v = NAN;
    saveMeas();
}

void loadMeas() {
    if (prefs.getBytesLength("meas") != sizeof meas ||
        prefs.getBytes("meas", meas, sizeof meas) != sizeof meas)
        clearMeas();
}

void enterStep(int s) {
    step = constrain(s, 0, nSteps() - 1);
    writeCode(stepCh(step), ptCode(stepPt(step)));
}

// Fit V = a + b*code over all of a channel's readings, whichever code set
// took them. Offset is a, gain error is b against avcc/256, and the worst
// error is the largest reading's distance from ideal, in LSB.
struct Fit { int n; float offsetMv, gainPct, worstLsb; };

Fit fit(int ch) {
    Fit f{0, 0, 0, 0};
    float sx = 0, sy = 0, sxx = 0, sxy = 0, lsb = avcc / 256.0f;
    for (int s = 0; s < 9; s++) {
        float v = meas[ch][s];
        if (isnan(v)) continue;
        float x = s * 32;
        sx += x; sy += v; sxx += x * x; sxy += x * v;
        f.worstLsb = max(f.worstLsb, fabsf(v - expected(s * 32)) / lsb);
        f.n++;
    }
    if (f.n >= 2) {
        float b = (f.n * sxy - sx * sy) / (f.n * sxx - sx * sx);
        float a = (sy - b * sx) / f.n;
        f.offsetMv = a * 1000;
        f.gainPct = (b / lsb - 1) * 100;
    }
    return f;
}

// --- COMP --------------------------------------------------------------
int biasCode = 0;                      // BC = BM = BF
int onCode = -1, offCode = -1;         // where MATCH lit going up, went out going down

void setBias(int c) {
    biasCode = constrain(c, 0, 256);
    for (int ch = 9; ch < 12; ch++) writeCode(ch, biasCode);
}

float predicted() { return 256.0f * vref / avcc; }

// K10 operates in 4 ms and bounces about 1 ms; 15 ms is past both.
bool settledMatch() {
    delay(15);
    return matchLit();
}

void runComparator() {
    tft.fillRect(0, 52, 320, 18, BG);
    tft.setTextColor(AMBER, BG);
    tft.drawString("sweeping...", 10, 52, 2);
    for (int ch = 0; ch < 9; ch++) writeCode(ch, 0);  // unloaded anyway
    onCode = offCode = -1;
    setBias(0);
    delay(50);
    for (int c = 0; c <= 256 && onCode < 0; c++) {
        setBias(c);
        if (settledMatch()) onCode = c;
    }
    for (int c = 256; c >= 0 && offCode < 0; c--) {
        setBias(c);
        if (!settledMatch()) offCode = c;
    }
    Serial.printf("comparator: on at %d, off at %d, VREF predicts %.1f\n",
                  onCode, offCode, predicted());
    setBias(onCode >= 0 ? max(onCode - 8, 0) : 0);   // park it just below
}

// --- drawing -----------------------------------------------------------
void drawStatus() {
    static bool seen[3];
    for (int i = 0; i < 3; i++) seen[i] = board::probe(board::ADDR_POT[i]);
    tft.fillRect(0, 31, 320, 18, BG);
    int x = 6;
    for (int i = 0; i < 3; i++) {
        tft.setTextColor(seen[i] ? GREEN : RED, BG);
        x += tft.drawString(String("U") + (5 + i) + (seen[i] ? " ok " : " -- "),
                            x, 32, 2);
    }
    bool lit = matchLit();
    tft.setTextColor(lit ? GREEN : TEXT, BG);
    tft.drawString(lit ? "MATCH lit" : "MATCH off", 228, 32, 2);
}

void drawTabs() {
    const char *names[] = {"MAN", "SWEEP", "COMP", "CAL", "SCAN", "RELAY"};
    for (int i = 0; i < 6; i++)
        button(T_MANUAL + i, i * 53, 0, 53, 28, names[i],
               i == tab ? CYAN : PANEL, i == tab ? TFT_BLACK : TFT_WHITE);
}

void line(const String &s, int y, uint16_t ink = TFT_WHITE, int font = 2) {
    tft.setTextColor(ink, BG);
    tft.drawString(s, 10, y, font);
}

void drawManual() {
    button(M_PREV, 4, 52, 44, 34, "<");
    button(M_NEXT, 272, 52, 44, 34, ">");
    tft.setTextColor(TFT_WHITE, BG);
    tft.setTextDatum(TC_DATUM);
    tft.drawString(String(NAME[sel]) + "   U" + (5 + sel / 4) + " ch" + sel % 4,
                   160, 56, 4);
    tft.setTextDatum(TL_DATUM);

    int rb = readBack(sel);
    char buf[64];
    snprintf(buf, sizeof buf, "code %d   read back %d", code[sel], rb);
    line(buf, 92, rb == code[sel] ? TFT_WHITE : RED);
    snprintf(buf, sizeof buf, "expect %.3f V", expected(code[sel]));
    line(buf, 110, AMBER, 4);
    line(String("probe: ") + PROBE[sel], 138, TEXT);

    button(M_M16, 4, 160, 58, 34, "-16");
    button(M_M1, 66, 160, 58, 34, "-1");
    button(M_P1, 128, 160, 58, 34, "+1");
    button(M_P16, 190, 160, 58, 34, "+16");
    button(M_TYPE, 252, 160, 64, 34, "type");
    const char *pre[] = {"0", "64", "128", "192", "256"};
    for (int i = 0; i < 5; i++)
        button(M_PRESET + i, 4 + i * 52, 200, 48, 34, pre[i]);
    button(M_ALL, 266, 200, 50, 34, "ALL", PANEL, AMBER);
}

void drawSweepStep() {
    int ch = stepCh(step), k = stepPt(step);
    char buf[64];
    snprintf(buf, sizeof buf, "step %d / %d", step + 1, nSteps());
    line(buf, 52, TEXT);
    snprintf(buf, sizeof buf, "%s = %d", NAME[ch], ptCode(k));
    line(buf, 70, TFT_WHITE, 4);
    snprintf(buf, sizeof buf, "expect %.3f V", expected(ptCode(k)));
    tft.setTextColor(AMBER, BG);
    tft.drawString(buf, 150, 70, 4);
    line(String("probe: ") + PROBE[ch], 98, TEXT);
    float v = reading(ch, k);
    if (isnan(v)) {
        line("no reading yet", 116, TEXT);
    } else {
        float err = (v - expected(ptCode(k))) / (avcc / 256);
        snprintf(buf, sizeof buf, "read %.3f V   error %+.2f LSB", v, err);
        line(buf, 116, fabsf(err) <= SPEC_LSB ? GREEN : RED);
    }

    button(S_PREV, 4, 138, 76, 36, "< prev");
    button(S_ENTER, 84, 138, 152, 36, "enter reading", CYAN, TFT_BLACK);
    button(S_NEXT, 240, 138, 76, 36, "next >");
    const char *pts[] = {"3 codes", "5 codes", "9 codes"};
    button(S_POINTS, 4, 180, 100, 30, pts[ptsMode]);
    button(S_SCOPE, 108, 180, 104, 30,
           scopeAll ? "all channels" : String("only ") + NAME[sel]);
    button(S_RESTART, 216, 180, 100, 30,
           restartArmed ? "clear all?" : "restart", restartArmed ? RED : PANEL,
           restartArmed ? TFT_WHITE : AMBER);
    button(S_RESULTS, 4, 212, 312, 26, "results");
}

void drawResults() {
    line("ch  n   offset    gain    worst", 50, TEXT);
    for (int ch = 0; ch < N; ch++) {
        Fit f = fit(ch);
        char buf[64];
        if (f.n < 2)
            snprintf(buf, sizeof buf, "%-3s %d   -", NAME[ch], f.n);
        else
            snprintf(buf, sizeof buf, "%-3s %d  %+6.1f mV %+5.2f%%  %4.1f LSB",
                     NAME[ch], f.n, f.offsetMv, f.gainPct, f.worstLsb);
        line(buf, 66 + ch * 12, f.n < 2 ? EDGE : f.worstLsb <= SPEC_LSB ? GREEN : RED, 1);
    }
    button(S_BACK, 220, 212, 96, 26, "back");
}

void drawComp() {
    char buf[64];
    if (onCode < 0 && offCode < 0) {
        line("not run yet", 52, TEXT);
    } else {
        float lsbMv = avcc / 256 * 1000;
        snprintf(buf, sizeof buf, "on at %d, off at %d   (VREF: %.1f)",
                 onCode, offCode, predicted());
        line(buf, 52, onCode >= 0 && offCode >= 0 ? TFT_WHITE : RED);
        if (onCode >= 0 && offCode >= 0) {
            float mid = (onCode + offCode) / 2.0f;
            snprintf(buf, sizeof buf, "offset %+.1f mV   hysteresis %.1f mV",
                     (mid - predicted()) * lsbMv, (onCode - offCode) * lsbMv);
            line(buf, 70, TEXT);
        }
    }
    snprintf(buf, sizeof buf, "BC=BM=BF %d", biasCode);
    line(buf, 94, TFT_WHITE, 4);
    snprintf(buf, sizeof buf, "NODE %.3f V   VREF %.3f V", expected(biasCode), vref);
    line(buf, 122, AMBER);
    line("probe NODE (U9 +in) and VREF (U9 -in)", 140, TEXT);

    button(C_RUN, 4, 162, 312, 34, "run sweep 0-256", CYAN, TFT_BLACK);
    button(C_BELOW, 4, 202, 86, 34, "below");
    button(C_M1, 94, 202, 64, 34, "-1");
    button(C_P1, 162, 202, 64, 34, "+1");
    button(C_ABOVE, 230, 202, 86, 34, "above");
}

void drawCal() {
    line("Meter these to AGND, enter what it reads:", 54, TEXT);
    char buf[32];
    snprintf(buf, sizeof buf, "AVCC  %.3f V", avcc);
    button(A_AVCC, 4, 76, 312, 40, buf);
    snprintf(buf, sizeof buf, "VREF  %.3f V", vref);
    button(A_VREF, 4, 122, 312, 40, buf);
    line("AVCC: C12 +.  VREF: U8B out or VREF_DIV.", 168, TEXT);
    button(A_SAVE, 4, 196, 152, 38, "save", CYAN, TFT_BLACK);
    button(A_RESET, 164, 196, 152, 38, "defaults", PANEL, AMBER);
}

void drawKeypad() {
    tft.setTextColor(TEXT, BG);
    tft.drawString(kpTitle, 10, 4, 2);
    tft.fillRect(10, 24, 300, 32, PANEL);
    tft.setTextColor(TFT_WHITE, PANEL);
    tft.drawString(kpText + "_", 18, 28, 4);
    const char *keys = "789456123";
    for (int i = 0; i < 9; i++)
        button(K_ROOT + (keys[i] - '0'), 10 + (i % 3) * 72, 62 + (i / 3) * 44,
               68, 40, String(keys[i]));
    button(K_DOT, 10, 194, 68, 40, ".");
    button(K_ROOT, 82, 194, 68, 40, "0");
    button(K_DEL, 154, 194, 68, 40, "del");
    button(K_OK, 230, 62, 80, 84, "OK", CYAN, TFT_BLACK);
    button(K_CANCEL, 230, 150, 80, 84, "cancel", PANEL, AMBER);
}

// --- SCAN --------------------------------------------------------------
// The board's four, and what answered with each pin order.
const uint8_t EXPECT[] = {0x20, 0x2C, 0x2D, 0x2E};
const char *EXPECT_NAME[] = {"U3 MCP23017", "U5 pots W1-W4", "U6 pots W5-W8",
                             "U7 W9 BC BM BF"};
struct ScanResult { bool sdaHigh, sclHigh; uint8_t found[16]; int n; };
ScanResult scanWired, scanSwapped;
bool scanned = false;

ScanResult scanPins(int sda, int scl) {
    ScanResult r{};
    Wire.end();
    pinMode(sda, INPUT);
    pinMode(scl, INPUT);
    r.sdaHigh = digitalRead(sda);
    r.sclHigh = digitalRead(scl);
    Wire.begin(sda, scl, 100000);
    for (uint8_t a = 1; a < 127; a++)
        if (board::probe(a) && r.n < 16) r.found[r.n++] = a;
    Serial.printf("scan SDA=%d SCL=%d (%s/%s):", sda, scl,
                  r.sdaHigh ? "high" : "LOW", r.sclHigh ? "high" : "LOW");
    for (int i = 0; i < r.n; i++) Serial.printf(" 0x%02X", r.found[i]);
    Serial.println(r.n ? "" : " nothing");
    return r;
}

void runScan() {
    scanWired = scanPins(PIN_SDA, PIN_SCL);
    scanSwapped = scanPins(PIN_SCL, PIN_SDA);
    Wire.end();
    Wire.begin(PIN_SDA, PIN_SCL, 100000);     // back as wired
    scanned = true;
}

bool found(const ScanResult &r, uint8_t a) {
    for (int i = 0; i < r.n; i++)
        if (r.found[i] == a) return true;
    return false;
}

void drawScan() {
    if (!scanned) runScan();
    char buf[64];
    snprintf(buf, sizeof buf, "idle: SDA %s  SCL %s",
             scanWired.sdaHigh ? "high" : "LOW", scanWired.sclHigh ? "high" : "LOW");
    line(buf, 52, scanWired.sdaHigh && scanWired.sclHigh ? TEXT : RED);
    for (int i = 0; i < 4; i++) {
        bool ok = found(scanWired, EXPECT[i]);
        snprintf(buf, sizeof buf, "0x%02X  %-15s %s", EXPECT[i], EXPECT_NAME[i],
                 ok ? "ok" : "missing");
        line(buf, 72 + i * 18, ok ? GREEN : RED);
    }
    String extra;
    for (int i = 0; i < scanWired.n; i++) {
        bool expected = false;
        for (uint8_t a : EXPECT) expected |= scanWired.found[i] == a;
        if (!expected) extra += String(" 0x") + String(scanWired.found[i], HEX);
    }
    line(extra.length() ? "unexpected:" + extra : "nothing unexpected", 148,
         extra.length() ? AMBER : TEXT);
    line(scanSwapped.n ? String(scanSwapped.n) + " answer with SDA/SCL swapped"
                       : "none with SDA/SCL swapped",
         166, scanSwapped.n ? RED : TEXT);
    button(N_RESCAN, 4, 194, 312, 40, "rescan", CYAN, TFT_BLACK);
}

// --- RELAY -------------------------------------------------------------
uint16_t relayBits = 0;                // bit i: KI(i+1)
bool gpioUp = false, cycling = false;
int cycleStep = 0;                     // 0-8 one relay, 9 all, 10 none
uint32_t lastCycle = 0;

bool setRelays(uint16_t bits) {
    if (!gpioUp) gpioUp = board::probe(board::ADDR_GPIO) && board::configure();
    bool ok = gpioUp && board::present(bits);
    if (!ok) gpioUp = false;           // re-probe next time
    relayBits = ok ? bits : 0;
    Serial.printf("relays 0x%03X %s\n", bits, ok ? "" : "FAILED - no MCP23017");
    return ok;
}

void drawRelay() {
    bool up = gpioUp || board::probe(board::ADDR_GPIO);
    line(up ? "MCP23017 at 0x20" : "no MCP23017 at 0x20", 52, up ? GREEN : RED);
    for (int i = 0; i < 9; i++) {
        bool on = relayBits & (1u << i);
        button(R_KI + i, 4 + (i % 3) * 72, 72 + (i / 3) * 44, 68, 40,
               String("KI") + (i + 1), on ? AMBER : PANEL,
               on ? TFT_BLACK : TFT_WHITE);
    }
    button(R_ALLON, 224, 72, 92, 40, "all on");
    button(R_ALLOFF, 224, 116, 92, 40, "all off");
    button(R_CYCLE, 224, 160, 92, 40, cycling ? "stop" : "cycle",
           cycling ? AMBER : PANEL, cycling ? TFT_BLACK : TFT_WHITE);
    line("Kn follows KIn: wiper n joins NODE", 210, TEXT);
}

void cycleTick() {
    uint16_t bits = cycleStep < 9 ? (1u << cycleStep) : cycleStep == 9 ? 0x1FF : 0;
    setRelays(bits);
    cycleStep = (cycleStep + 1) % 11;
    redraw();
}

void redraw() {
    nBtn = 0;
    tft.fillScreen(BG);
    if (kpFor != KP_NONE) {
        drawKeypad();
        return;
    }
    drawTabs();
    drawStatus();
    if (tab == MANUAL) drawManual();
    else if (tab == SWEEP) showResults ? drawResults() : drawSweepStep();
    else if (tab == COMP) drawComp();
    else if (tab == CAL) drawCal();
    else if (tab == SCAN) drawScan();
    else drawRelay();
}

// --- actions -----------------------------------------------------------
void keypadDone(bool ok) {
    KpFor what = kpFor;
    kpFor = KP_NONE;
    if (ok && kpText.length()) {
        float v = kpText.toFloat();
        if (what == KP_CODE) {
            writeCode(sel, int(v));
        } else if (what == KP_SWEEP) {
            int ch = stepCh(step), k = stepPt(step);
            reading(ch, k) = v;
            saveMeas();
            Serial.printf("reading,%s,%d,%.4f,%.4f\n", NAME[ch], ptCode(k), v,
                          expected(ptCode(k)));
            if (step < nSteps() - 1) enterStep(step + 1);
        } else if (what == KP_AVCC && v > 3 && v < 6) {
            avcc = v;
        } else if (what == KP_VREF && v > 0.5f && v < 5) {
            vref = v;
        }
    }
    redraw();
}

void act(int id) {
    if (kpFor != KP_NONE) {
        if (id >= K_ROOT && id < K_ROOT + 10 && kpText.length() < 8)
            kpText += char('0' + id - K_ROOT);
        else if (id == K_DOT && kpText.indexOf('.') < 0 && kpFor != KP_CODE)
            kpText += '.';
        else if (id == K_DEL && kpText.length())
            kpText.remove(kpText.length() - 1);
        else if (id == K_OK || id == K_CANCEL)
            return keypadDone(id == K_OK);
        redraw();
        return;
    }
    if (id != S_RESTART) restartArmed = false;
    switch (id) {
    case T_MANUAL: case T_SWEEP: case T_COMP: case T_CAL: case T_SCAN:
    case T_RELAY:
        if (tab == RELAY && id != T_RELAY) {   // weights off NODE again
            cycling = false;
            if (relayBits) setRelays(0);
        }
        tab = Tab(id - T_MANUAL);
        if (tab == SCAN) runScan();
        if (tab == SWEEP && !showResults) enterStep(step);
        if (tab == COMP) setBias(biasCode);
        break;
    case M_PREV: sel = (sel + N - 1) % N; break;
    case M_NEXT: sel = (sel + 1) % N; break;
    case M_M16: writeCode(sel, code[sel] - 16); break;
    case M_M1: writeCode(sel, code[sel] - 1); break;
    case M_P1: writeCode(sel, code[sel] + 1); break;
    case M_P16: writeCode(sel, code[sel] + 16); break;
    case M_TYPE: return openKeypad(KP_CODE, String(NAME[sel]) + " code, 0-256");
    case M_ALL: writeAll(code[sel]); break;
    case S_PREV: enterStep(step - 1); break;
    case S_NEXT: enterStep(step + 1); break;
    case S_ENTER: {
        int ch = stepCh(step);
        return openKeypad(KP_SWEEP, String("meter at ") + NAME[ch] + " = " +
                                        ptCode(stepPt(step)) + ", volts");
    }
    case S_POINTS: {                     // readings stay; same channel
        int ch = stepCh(step);
        ptsMode = (ptsMode + 1) % 3;
        enterStep(scopeAll ? ch * nPts() : 0);
        break;
    }
    case S_SCOPE: scopeAll = !scopeAll; enterStep(0); break;
    case S_RESTART:
        if (!restartArmed) { restartArmed = true; break; }
        restartArmed = false;
        clearMeas();
        enterStep(0);
        break;
    case S_RESULTS: {
        showResults = true;
        Serial.println("fit,ch,n,offset_mV,gain_pct,worst_LSB");
        for (int ch = 0; ch < N; ch++) {
            Fit f = fit(ch);
            if (f.n >= 2)
                Serial.printf("fit,%s,%d,%.2f,%.3f,%.2f\n", NAME[ch], f.n,
                              f.offsetMv, f.gainPct, f.worstLsb);
        }
        break;
    }
    case S_BACK: showResults = false; enterStep(step); break;
    case C_RUN: runComparator(); break;
    case C_M1: setBias(biasCode - 1); break;
    case C_P1: setBias(biasCode + 1); break;
    case C_BELOW: setBias((onCode >= 0 ? onCode : int(predicted())) - 8); break;
    case C_ABOVE: setBias((onCode >= 0 ? onCode : int(predicted())) + 8); break;
    case N_RESCAN: runScan(); break;
    case R_ALLON: cycling = false; setRelays(0x1FF); break;
    case R_ALLOFF: cycling = false; setRelays(0); break;
    case R_CYCLE:
        cycling = !cycling;
        cycleStep = 0;
        if (!cycling) setRelays(0);
        break;
    case A_AVCC: return openKeypad(KP_AVCC, "measured AVCC, volts");
    case A_VREF: return openKeypad(KP_VREF, "measured VREF, volts");
    case A_SAVE:
        prefs.putFloat("avcc", avcc);
        prefs.putFloat("vref", vref);
        Serial.printf("saved AVCC %.4f VREF %.4f\n", avcc, vref);
        break;
    case A_RESET: avcc = 5.0f; vref = 2.5f; break;
    default:
        if (id >= M_PRESET && id < M_PRESET + 5)
            writeCode(sel, (id - M_PRESET) * 64);
        else if (id >= R_KI && id < R_KI + 9) {
            cycling = false;
            setRelays(relayBits ^ (1u << (id - R_KI)));
        }
        else return;
    }
    redraw();
}

bool touchPoint(int &x, int &y) {
    if (!ts.tirqTouched() || !ts.touched()) return false;
    TS_Point p = ts.getPoint();
    x = constrain(map(p.x, TS_X_MIN, TS_X_MAX, 0, 320), 0, 319);
    y = constrain(map(p.y, TS_Y_MIN, TS_Y_MAX, 0, 240), 0, 239);
    return true;
}

void setup() {
    Serial.begin(115200);
    pinMode(PIN_MATCH, INPUT);
    tft.init();
    tft.setRotation(1);
    touchSpi.begin(T_CLK, T_MISO, T_MOSI, T_CS);
    ts.begin(touchSpi);
    ts.setRotation(1);
    Wire.begin(PIN_SDA, PIN_SCL, 100000);

    prefs.begin("pottest");
    avcc = prefs.getFloat("avcc", 5.0f);
    vref = prefs.getFloat("vref", 2.5f);
    loadMeas();
    writeAll(0);            // NODE to 0 V: MATCH should go out
    Serial.printf("pot test: AVCC %.3f VREF %.3f\n", avcc, vref);
    redraw();
}

void loop() {
    static int pressed = -1;
    static bool wasDown = false;
    static uint32_t lastStatus = 0;
    int x, y;
    bool down = touchPoint(x, y);
    if (down && !wasDown) pressed = buttonAt(x, y);
    if (!down && wasDown && pressed >= 0) {   // acts on release
        act(pressed);
        pressed = -1;
    }
    wasDown = down;

    if (cycling && tab == RELAY && kpFor == KP_NONE &&
        millis() - lastCycle > 1000) {
        lastCycle = millis();
        cycleTick();
    }
    if (kpFor == KP_NONE && millis() - lastStatus > 250) {
        lastStatus = millis();
        drawStatus();
    }
    delay(10);
}
