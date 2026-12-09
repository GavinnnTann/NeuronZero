// -------------------------------------------------------------------
// CYD host for the reprogrammable relay neuron
// -------------------------------------------------------------------
// Draw a digit, pick which digit the neuron should detect, press GO. The
// CYD reduces the drawing to nine bits exactly as the Python twin does,
// writes the chosen digit's twelve wiper codes to the board's pots, presents
// the nine bits through the board's MCP23017 and reads the verdict back on
// MATCH. The "board" is the relay board or the CMOD A7 that emulates it;
// the CYD cannot tell them apart, which is the point.
//
// Two ways to fill the nine inputs, switched with MODE - the same relays
// and pots either way, only the program and the reduction change:
//
//   3x3   the drawing itself: block mean of each third, cut at 0.12.
//         A perceptron on raw pixels.
//   FEAT  features.h: the strokes redrawn to fill a 240 px canvas, a 16 x 16
//         grid, nine measurements - a closed loop, which sides are open,
//         where the weight sits. Draw at any size.
//
// Screen (landscape, 320 x 240):
//
//   +------------------------+--------+
//   |                        |  MODE  |   MODE: the next screen (the order
//   |    drawing area        | 0 | 1  |   is under the demos), kept far
//   |    3x3: the grid       | 2 | 3  |   from GO so it is not hit by mistake
//   |    dashed              | 4 | 5  |   digit selector: tap to program
//   |    FEAT/SCAN: anywhere | 6 | 7  |   the board for that digit (SCAN:
//   |------------------------| 8 | 9  |   the scan, lit as it goes)
//   | FEAT/SCAN: input chips |CLR| GO |   GO: classify
//   | banner                 |   |    |   hold GO 1 s: 512-input self-test
//   +------------------------+--------+
//
// CNN, the screen the CYD starts on, reads a digit with a whole relay CNN
// (cnn.h, the network cnn_net.h): draw once, GO, and the CYD asks the
// board every question of every layer itself - about 1,100 for the 12 x 12
// network, ~50 s - drawing each layer's maps as they are answered. FREEZE
// holds the run where it is, the relays as they stand, so everyone can see
// what the board is being asked; FREEZE again carries on.
//
//   +------------------------+--------+
//   | input    conv1 (8)     |  MODE  |
//   |                        | layer, |
//   | conv2 (16)             | count  |
//   |                        | FREEZE |
//   | dense1 dense2 readout  |CLR| GO |
//   +------------------------+--------+
//
// SCAN, the next, is FEAT's screen with the digits
// turned into a readout: one neuron reads any digit. GO puts the drawing's
// nine features on the input relays and holds them there while the ten
// digit programs take turns on the pots, in SCAN_ORDER. Each is read back,
// then MATCH answers for it; its button turns green or red. More than one
// MATCH is settled by head-to-heads, programs trained on just the two
// digits (PAIR_PROGRAMS): the first match holds, each later one challenges
// it, and a loser's button stays amber. None is no digit. Holding GO runs
// the scan's self-test: every one of the 512 inputs through every question
// a scan would ask of it, board against model.
//
// SNAKE is a game on the same buttons: the relay neuron plays Snake
// on an 8 x 8 board (snake.h). For every move the CYD works out three facts
// about each way the snake could go - SAFE, GAIN, TIDY - and presents them
// as the nine inputs; then the board answers "does move a beat move b?",
// two questions per move, on MATCH.
//
//   +------------------------+--------+
//   |                        |  MODE  |   the next screen
//   |    8 x 8 board         | score  |
//   |    30 px cells         |AI |BAL |   who plays (AI or YOU: tap the
//   |                        |  L S R |   board to steer); the profile
//   |    YOU: tap where the  |SAFE ...|   the nine relay inputs, lit, and
//   |    head should go      |GAIN ...|   the move the board chose
//   |                        |TIDY ...|
//   |                        |questions   what the board was asked
//   |                        |RST|STRT|   RESET: new game (if it loops);
//   +------------------------+--------+  START / STOP: run or pause
//
// FLAPPY is another: the relay neuron plays Flappy Bird (flappy.h). Every
// frame the CYD measures nine facts about the bird and the pipe ahead,
// puts them on the inputs, and MATCH is the decision - lit, flap. The pots
// hold a trained program (flappy_programs.h), one per profile. The panel
// is the snake's: score, AI/YOU (YOU: tap the field to flap), the profile,
// the nine inputs lit under FLAP / wait, and whether the board has matched
// the model on every frame. Hold START for the 512-input self-test.
//
// Five more screens follow the games, each the same panel - MODE, a line
// of numbers, the nine inputs as the relays hold them, whether the board
// has matched the model, CLR and GO - with the drawing area their own:
//
//   LIFE   Conway's Game of Life on a 10 x 10 torus (life.h). Every cell of
//          every generation is decided by the board, two programs per
//          generation. Tap cells to edit; the profile picks a pattern.
//   CONV   a convolution layer (conv.h): draw anything, GO slides four 3x3
//          edge kernels over it and paints the four feature maps as the
//          board answers, patch by patch.
//   LEARN  the perceptron rule on the board (learn.h): every weight starts
//          at 0. AI teaches a concept from random patterns and plots the
//          mistakes; YOU set a pattern and tap YES or NO.
//   XOR    the one neuron run three times as a two-layer network
//          (xornet.h), against one layer, which cannot do it. Tap A and B,
//          or GO for the whole truth table.
//   TTT    noughts and crosses against the board (tictactoe.h): it ranks
//          the empty squares with a knockout of "does a beat b?".
//   FOUR   four in a row against the board (four.h): the same knockout
//          over the columns, on WIN, BLOCK, SAFE, THREE and the middle.
//          Tap a column, or 0-6 on the serial line.
//   MAZE   a maze the board floods (maze.h): a cell is reached when it is
//          open and a neighbour was, a generation at a time, then the
//          shortest path back. Tap cells to edit; the profile picks the kind.
//
// MODE runs CNN -> SCAN -> 3x3 -> FEAT -> SNAKE -> FLAPPY -> LIFE -> CONV
// -> LEARN -> XOR -> TTT -> FOUR -> MAZE and back to CNN.
//
// Between runs the board rests parked (restRelays): every input dark and
// every pot at code 0, so the summing node sits near 0 V, far under the
// comparator's 2.5 V. With the inputs dark alone, the node would be the
// last program's bias, and a bias a few steps from the threshold (Snake's
// is 8) leaves the comparator, which has no hysteresis, chattering K10.
// So every run loads its program as it starts.
//
// ALL STOP: hold MODE for a second, on any screen. Whatever runs stops and
// the board parks; a reading the PC is making stops too.
//
// FREEZE (z, or ?F from the PC; on CNN its own button): whatever runs holds
// where it is - the relays as they stand, the screen as it is - until FREEZE
// again. The page (web/) freezes with it.
//
// The serial monitor drives the same buttons: m = MODE, g = GO or START /
// STOP, n = CLR or RESET, a = AI/YOU, p = profile, 0-9 = digits; t = the
// self-test (a held GO), f = flap (YOU), s = ALL STOP, z = FREEZE,
// d = measure the threshold drift again.
//
// The page follows the CYD over the same serial line: every screen it
// shows (!M), every question it asks the board (!Q), and what each screen
// is doing (!G, and !N !C !E for a CNN reading) - see "The page follows".
//
// Wiring (see hardware_mapping.md): CN1 GPIO22 = SDA, GPIO27 = SCL,
// P3 GPIO35 = MATCH (input only; the board pulls it up), and GND.
// -------------------------------------------------------------------
#include <Arduino.h>
#include <SPI.h>
#include <TFT_eSPI.h>
#include <Wire.h>
#include <XPT2046_Touchscreen.h>
#include <qrcode.h>                 // Espressif's QR encoder, in the core

#include "board.h"
#include "cnn.h"
#include "conv.h"
#include "drift.h"
#include "features.h"
#include "flappy.h"
#include "flappy_programs.h"
#include "four.h"
#include "learn.h"
#include "life.h"
#include "maze.h"
#include "programs.h"
#include "snake.h"
#include "tictactoe.h"
#include "xornet.h"

// --- pins: ESP32-2432S028R, resistive touch --------------------------
constexpr int PIN_SDA = 22;     // CN1
constexpr int PIN_SCL = 27;     // CN1
constexpr int PIN_MATCH = 35;   // P3, input only, active low
constexpr int T_CLK = 25, T_MISO = 39, T_MOSI = 32, T_CS = 33, T_IRQ = 36;

// --- orientation and touch calibration --------------------------------
// Landscape with the matching touch rotation. If touches land mirrored,
// set both to 3. The raw ranges are this board's, as used in NexSwap.
constexpr uint8_t SCREEN_ROTATION = 1;
constexpr uint8_t TOUCH_ROTATION = 1;
constexpr int TS_X_MIN = 200, TS_X_MAX = 3700, TS_Y_MIN = 240, TS_Y_MAX = 3800;

// --- the 3x3 reduction: the Python twin's, pixel for pixel -------------
constexpr int DRAW = 240;              // drawing area, square
constexpr int CELL = DRAW / 3;         // 80
constexpr int BRUSH = 14;              // radius: ~28 px stroke, a fingertip
constexpr float INK_THRESHOLD = 0.12f; // block coverage that makes a pixel

// --- feature mode: the canvas stops above a strip of nine input chips ----
// The sensor redraws the strokes to fill its own canvas, so a shorter one
// here costs nothing.
constexpr int STRIP_Y = 199;           // canvas is 240 x 199 in FEAT
constexpr int CHIP_W = 26, CHIP_H = 15;

// --- SCAN: the order the ten programs are asked in. The first MATCH holds
// the answer and each later one challenges it in a head-to-head.
constexpr int SCAN_ORDER[10] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9};

// --- timing -------------------------------------------------------------
// The board needs three relay operate times (~12 ms) to answer; the gap
// lets every relay release between frames, as the simulation does.
constexpr uint32_t BLANK_MS = 30, SETTLE_MS = 40, LONG_PRESS_MS = 1000;
// Snake, SCAN and the calibration: new wiper codes flip the comparator at
// once, and MATCH is a contact on K10. It operates in 4 ms; releasing, the
// coil current decays through the driver's clamp diode first (~4.3 ms),
// then the contact moves (4 ms max) and bounces (~1 ms). So MATCH is read
// once it has been still for K10_QUIET_MS, but never before K10_FLOOR_MS:
// a contact that has not started to move looks as still as one that has
// arrived.
constexpr uint32_t K10_FLOOR_MS = 10, K10_QUIET_MS = 3, K10_TIMEOUT_MS = 40;
// SCAN holds each program's answer on its button this long before the next
// program goes in, so the sweep can be followed; 0 runs at the board's pace.
constexpr uint32_t SCAN_DWELL_MS = 150;
// Pause between moves: the relay board adds ~70 ms of its own when it plays.
constexpr uint32_t AI_TICK_MS = 150, YOU_TICK_MS = 400;
// Flappy: a frame every 50 ms. When the facts change, the input, weight
// and output ranks operate in series (~12 ms, ~14 ms to release) before
// MATCH is the answer.
constexpr uint32_t FLAPPY_FRAME_MS = 50, FLAPPY_SETTLE_MS = 24;
// The inputs' settling time for the other questions (the demos, the CNN,
// the drift and the PC's), or what ?T sets. With many inputs switching at
// once the board takes longer than Flappy's 24 ms to settle
// (docs/repeatability_report.md): clear-cut answers wrong, all but a few of
// them noes with SLOW_LIT or more inputs lit, were 7.7% at 24 ms, 3.3% at
// 48, 1.3% at 96.
uint32_t inputSettleMs = 48;
// A no with SLOW_LIT or more lit can be read again once the inputs have had
// slowSettleMs (24 ms with a second look at 96 gave 0.4%, at the same ~72 ms
// a question as 48 ms once). Off (0): the pause it puts in a run, a no held
// dark while the board settles, showed in the demos. ?T sets both. It does
// not ask the model: what decides is the answer, the inputs lit and how
// long ago they switched.
constexpr int SLOW_LIT = 5;
uint32_t slowSettleMs = 0;
uint32_t inputsAt = 0;                  // millis() when the inputs last changed
uint32_t lookedAgain = 0, turnedYes = 0;

// --- colours ------------------------------------------------------------
const uint16_t BG = TFT_BLACK, PANEL = 0x10A2, GRID = 0x39E7, INK = 0xE71C,
               AMBER = 0xFD20, GREEN = 0x2E6A, RED = 0xE8E4, TEXT = 0xCE59,
               CYAN = 0x2D7F, HEAD = 0x07E0;

TFT_eSPI tft;
SPIClass touchSpi(VSPI);
XPT2046_Touchscreen ts(T_CS, T_IRQ);

// One bit per drawing-area pixel: 240 x 240 / 8 = 7200 bytes.
uint8_t ink[DRAW * DRAW / 8];

int selected = 0;               // the digit the board is programmed for
int mode = MODE_PIXELS;         // MODE_PIXELS or MODE_FEATURES; SCAN reads features
bool cnnScreen = true;          // the first screen: the relay CNN reads it
bool scanScreen = false;        // the second: ten programs in turn
bool frozen = false;            // FREEZE: whatever runs holds where it is
bool snakeScreen = false;       // the relay neuron plays Snake
bool flappyScreen = false;      // the fourth: it plays Flappy Bird
bool boardOk = false;

// The two game screens share the column's AI/YOU and profile buttons.
bool gameScreen() { return snakeScreen || flappyScreen; }

// The demos after the games, one screen each, in MODE's order.
enum Demo { NO_DEMO, DEMO_LIFE, DEMO_CONV, DEMO_LEARN, DEMO_XOR, DEMO_TTT, DEMO_FOUR, DEMO_MAZE };
int demo = NO_DEMO;
bool demoScreen() { return demo != NO_DEMO; }

void enterDemo(int d);
void cnnReset();
const char *demoLabel(int index);
void demoBoardReady();
void restRelays();

// Snake: the game, who plays it, and how the board's answers compare with
// the model's this game.
snake::Game game;
bool aiPlays = true;            // AI: the relay neuron moves; YOU: tap to steer
int profile = 0;                // index into snake::PROFILES
bool snakeRunning = false;
int bestScore = 0;
long asked = 0, agreed = 0;
snake::Dir wantDir = snake::RIGHT;   // YOU: where the last tap pointed

void enterSnake();
void drawSnakeStatus();
void enterFlappy();
void drawFlappyStatus();
void loadFlappyProgram();
bool haveLast = false;
int lastX = 0, lastY = 0;

// Where ink can land: the whole square for 3x3, above the chips for FEAT.
int inkBottom() { return mode == MODE_FEATURES ? STRIP_Y : DRAW; }
// Where a touch starts a stroke: clear of the banner, or of the chips.
int drawBottom() { return mode == MODE_FEATURES ? STRIP_Y - 4 : DRAW - 24; }

// ------------------------------------------------------------------------
// Drawing, and the two reductions to nine bits
// ------------------------------------------------------------------------

void setInk(int x, int y) {
    if (x < 0 || y < 0 || x >= DRAW || y >= inkBottom()) return;
    ink[(y * DRAW + x) >> 3] |= uint8_t(1u << (x & 7));
}

// The strokes as drawn, for the feature sensor: a point is kept once the
// finger has moved 2 px. A drawing long enough to fill the buffer is thinned
// to every other point, keeping where each stroke starts and ends, and
// drawing carries on.
constexpr int MAX_POINTS = 2048;       // 12 kB
features::Point path[MAX_POINTS];
int pathLen = 0;

void thinPath() {
    int n = 0;
    for (int i = 0; i < pathLen; i++) {
        bool end = i + 1 == pathLen || path[i + 1].start;
        if (path[i].start || end || i % 2 == 0) path[n++] = path[i];
    }
    pathLen = n;
}

void addPoint(int x, int y, bool start) {
    if (!start && pathLen > 0 && abs(x - path[pathLen - 1].x) < 2 &&
        abs(y - path[pathLen - 1].y) < 2)
        return;
    if (pathLen == MAX_POINTS) thinPath();
    if (pathLen == MAX_POINTS) return;     // every point a stroke start
    path[pathLen++] = {int16_t(x), int16_t(y), start};
}

// The sensor stage: the strokes redrawn onto its own 240 x 240 canvas, then
// measured. All of it lives here, not on the stack - the canvas is 7.2 kB
// and the result ~1.1 kB the screen draws from.
uint8_t sensorInk[features::CANVAS_BYTES];
features::Result sensed;
features::Frame sensedFrame;

void extractFeatures() {
    sensedFrame = features::render(path, pathLen, sensorInk);
    features::extract(sensorInk, features::CANVAS, features::CANVAS, sensed);
}

void stamp(int cx, int cy) {
    for (int dy = -BRUSH; dy <= BRUSH; dy++)
        for (int dx = -BRUSH; dx <= BRUSH; dx++)
            if (dx * dx + dy * dy <= BRUSH * BRUSH) setInk(cx + dx, cy + dy);
    // The screen shows what the buffer holds: nothing over the chips.
    tft.setViewport(0, 0, DRAW, inkBottom());
    tft.fillCircle(cx, cy, BRUSH, INK);
    tft.resetViewport();
}

// Stamp along a segment so a fast stroke leaves no gaps.
void strokeTo(int x, int y) {
    addPoint(x, y, !haveLast);
    if (!haveLast) { stamp(x, y); lastX = x; lastY = y; haveLast = true; return; }
    int steps = max(abs(x - lastX), abs(y - lastY)) / 3 + 1;
    for (int i = 1; i <= steps; i++)
        stamp(lastX + (x - lastX) * i / steps, lastY + (y - lastY) * i / steps);
    lastX = x; lastY = y;
}

// Block mean of each third, thresholded: bit i is P(i), reading order.
uint16_t toPixels(float coverage[9]) {
    uint16_t bits = 0;
    for (int r = 0; r < 3; r++)
        for (int c = 0; c < 3; c++) {
            int count = 0;
            for (int y = r * CELL; y < (r + 1) * CELL; y++)
                for (int bx = c * CELL / 8; bx < (c + 1) * CELL / 8; bx++)
                    count += __builtin_popcount(ink[(y * DRAW) / 8 + bx]);
            float cov = float(count) / float(CELL * CELL);
            coverage[r * 3 + c] = cov;
            if (cov >= INK_THRESHOLD) bits |= uint16_t(1u << (r * 3 + c));
        }
    return bits;
}

// ------------------------------------------------------------------------
// Screen
// ------------------------------------------------------------------------

void drawGrid() {
    for (int k = 1; k < 3; k++)
        for (int t = 0; t < DRAW; t += 8) {
            tft.drawFastHLine(t, k * CELL, 4, GRID);
            tft.drawFastVLine(k * CELL, t, 4, GRID);
        }
}

// FEAT: the nine inputs as chips under the canvas, bit i above chip i -
// what the MCP23017 is about to present to KI1-KI9.
void drawChips(uint16_t bits, bool lit) {
    tft.fillRect(0, STRIP_Y, DRAW, CHIP_H + 2, BG);
    tft.drawFastHLine(0, STRIP_Y, DRAW, GRID);
    tft.setTextDatum(MC_DATUM);
    for (int i = 0; i < features::N; i++) {
        int x = 3 + i * CHIP_W;
        bool on = lit && (bits >> i & 1);
        uint16_t fill = on ? CYAN : PANEL;
        tft.fillRect(x + 1, STRIP_Y + 2, CHIP_W - 2, CHIP_H - 1, fill);
        tft.setTextColor(on ? BG : TEXT, fill);
        tft.drawString(features::SPECS[i].name, x + CHIP_W / 2,
                       STRIP_Y + 2 + CHIP_H / 2, 1);
    }
}

void clearCanvas() {
    memset(ink, 0, sizeof(ink));
    pathLen = 0;
    haveLast = false;
    tft.fillRect(0, 0, DRAW, DRAW, BG);
    if (cnnScreen) return;              // the whole square is canvas
    if (mode == MODE_PIXELS) drawGrid();
    else drawChips(0, false);
}

// The column: MODE across the top, the digits 2 wide x 5 high, then CLR
// and GO tall at the bottom. MODE clears the drawing, so it sits at the
// far end of the column from GO, the button pressed most. The snake screen
// keeps MODE, CLR and GO where they are and puts its own two buttons - who
// plays, and the profile - where the digits were.
constexpr int BTN_CLR = 10, BTN_GO = 11, BTN_MODE = 12, BTN_PLAYER = 13,
              BTN_PROFILE = 14, BTN_FREEZE = 15, BUTTONS = 16;
constexpr int MODE_H = 26, DIGIT_H = 30;
constexpr int ACTION_Y = MODE_H + 5 * DIGIT_H;          // 176: CLR and GO
constexpr int SNAKE_BTN_Y = 58, SNAKE_BTN_H = 24;
constexpr int FREEZE_Y = 118, FREEZE_H = 54;               // CNN's FREEZE

void buttonRect(int index, int &x, int &y, int &w, int &h) {
    if (index < 10) {
        x = DRAW + (index % 2) * 40; y = MODE_H + (index / 2) * DIGIT_H;
        w = 40; h = DIGIT_H;
    } else if (index < BTN_MODE) {
        x = DRAW + (index - 10) * 40; y = ACTION_Y; w = 40; h = 240 - ACTION_Y;
    } else if (index == BTN_MODE) {
        x = DRAW; y = 0; w = 80; h = MODE_H;
    } else if (index == BTN_FREEZE) {
        x = DRAW; y = FREEZE_Y; w = 80; h = FREEZE_H;
    } else if (index == BTN_PROFILE && cnnScreen) {   // CNN's info panel: the next net
        x = DRAW; y = MODE_H; w = 80; h = FREEZE_Y - MODE_H - 2;
    } else {
        x = DRAW + (index - BTN_PLAYER) * 40; y = SNAKE_BTN_Y; w = 40;
        h = SNAKE_BTN_H;
    }
}

// The digits belong to the classifier's screens, PLAYER and PROFILE to the
// games'; MODE, CLR and GO to all of them.
bool buttonShown(int index) {
    if (index < 10) return !gameScreen() && !demoScreen() && !cnnScreen;
    if (index == BTN_FREEZE) return cnnScreen;
    if (index == BTN_PLAYER)
        return gameScreen() || demo == DEMO_LEARN || demo == DEMO_TTT || demo == DEMO_FOUR;
    if (index == BTN_PROFILE)
        return gameScreen() || cnnScreen || demo == DEMO_LIFE || demo == DEMO_LEARN ||
               demo == DEMO_XOR || demo == DEMO_MAZE;
    return true;
}

int flappyProfileIndex();

bool flappyRunningNow();
bool cnnRunning();

const char *buttonLabel(int index) {
    static const char *const DIGIT[10] = {"0", "1", "2", "3", "4",
                                          "5", "6", "7", "8", "9"};
    if (index < 10) return DIGIT[index];
    if (index == BTN_FREEZE) return frozen ? "RESUME" : "FREEZE";
    if (demoScreen()) return demoLabel(index);
    switch (index) {
    case BTN_CLR: return gameScreen() ? "RESET" : "CLR";
    case BTN_GO:
        if (cnnScreen && cnnRunning()) return "RUN";
        if (!gameScreen()) return "GO";
        return (snakeScreen ? snakeRunning : flappyRunningNow()) ? "STOP" : "START";
    case BTN_MODE:
        return scanScreen ? "MODE SCAN" : cnnScreen ? "MODE CNN"
               : snakeScreen ? "MODE SNAKE"
               : flappyScreen ? "MODE FLAPPY"
               : mode == MODE_FEATURES ? "MODE FEAT" : "MODE 3x3";
    case BTN_PLAYER: return aiPlays ? "AI" : "YOU";
    default:
        if (flappyScreen) return FLAPPY_NAMES[flappyProfileIndex()];
        // a hungry AI snake has switched
        return aiPlays ? snake::profileFor(game, profile).name
                       : snake::PROFILES[profile].name;
    }
}

void drawButton(int index, uint16_t fill) {
    int x, y, w, h;
    buttonRect(index, x, y, w, h);
    tft.fillRect(x + 1, y + 1, w - 2, h - 2, fill);
    tft.drawRect(x, y, w, h, GRID);
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(fill == PANEL ? TEXT : BG, fill);
    tft.drawString(buttonLabel(index), x + w / 2, y + h / 2, index < 10 ? 4 : 2);
}

// SCAN selects no digit: its buttons light as the scan asks each one.
void drawCnnColumn();

void drawSelector(uint16_t verdictColour = 0) {
    if (cnnScreen) {                    // no digits: the run's own column
        drawCnnColumn();
        return;
    }
    for (int d = 0; d < 10; d++)
        drawButton(d, d == selected && !scanScreen
                          ? (verdictColour ? verdictColour : AMBER)
                          : PANEL);
    drawButton(BTN_CLR, PANEL);
    drawButton(BTN_GO, PANEL);
    // Lit in FEAT, SCAN and CNN, so which screen is running is visible
    // across the room.
    drawButton(BTN_MODE, mode == MODE_FEATURES || cnnScreen ? CYAN : PANEL);
}

// A line of text along the bottom of the drawing area. On the snake screen
// the board fills that space, so the snake's own status line shows the
// board's state instead (the serial log still has the detail).
extern bool splashUp;

void banner(const String &text, uint16_t colour) {
    if (splashUp) return;               // the boot screen is up
    if (snakeScreen) {
        drawSnakeStatus();
        return;
    }
    if (flappyScreen) {
        drawFlappyStatus();
        return;
    }
    tft.fillRect(0, DRAW - 22, DRAW, 22, BG);
    tft.setTextDatum(ML_DATUM);
    tft.setTextColor(colour, BG);
    tft.drawString(text, 4, DRAW - 11, 2);
}

// Outline the cells that became lit pixels.
void showPixels(uint16_t pixels, uint16_t colour) {
    for (int i = 0; i < 9; i++)
        if (pixels & (1u << i))
            tft.drawRect((i % 3) * CELL + 2, (i / 3) * CELL + 2, CELL - 4,
                         CELL - 4, colour);
}

// FEAT: the square the 16 x 16 grid was laid over, and a dot on every cell
// of paper a loop closes off - what the "loop" input saw - drawn back from
// the sensor canvas over the strokes.
void showFeatures(const features::Result &r, const features::Frame &f,
                  uint16_t colour) {
    drawChips(r.bits, true);
    if (r.blank) return;
    int k = r.box.k, side = features::GRID * k;
    tft.setViewport(0, 0, DRAW, STRIP_Y);
    tft.drawRect(f.drawingX(r.box.col0), f.drawingY(r.box.row0),
                 f.drawingLength(side), f.drawingLength(side), colour);
    int dot = max(f.drawingLength(k) / 4, 2);
    for (int row = 0; row < features::GRID; row++)
        for (int c = 0; c < features::GRID; c++)
            if (r.hole[row][c])
                tft.fillCircle(f.drawingX(r.box.col0 + c * k + k / 2),
                               f.drawingY(r.box.row0 + row * k + k / 2), dot,
                               CYAN);
    tft.resetViewport();
}

// The nine bits in reading order, for the serial log.
void printBits(uint16_t bits) {
    for (int i = 0; i < 9; i++)
        Serial.print(char('0' + ((bits >> i) & 1)));
}

// ------------------------------------------------------------------------
// The page follows: web/ shows what this screen does, from lines that
// start with '!' (the serial log's other lines are its log):
//
//   !M name               the screen: cnn scan pixels features snake flappy
//                         life conv learn xor ttt four maze, as the page's tabs
//   !Q c0 .. c11 bits m   a question to the board, and MATCH (the model's
//                         answer while there is no board)
//   !F 0|1                FREEZE
//   !G mode ...           the screen's own state: its section says what
//   !N net g cells        a CNN reading starts: the network, the grid
//   !C kind li i y x bits b asked answer      one of its questions
//   !E digit              it is over (-1: stopped)
// ------------------------------------------------------------------------

const char *screenName() {
    static const char *const DEMO[] = {"", "life", "conv", "learn", "xor", "ttt", "four", "maze"};
    if (cnnScreen) return "cnn";
    if (scanScreen) return "scan";
    if (snakeScreen) return "snake";
    if (flappyScreen) return "flappy";
    if (demoScreen()) return DEMO[demo];
    return mode == MODE_FEATURES ? "features" : "pixels";
}

void streamMode() { Serial.printf("!M %s\n", screenName()); }

void streamQuestion(const uint16_t codes[12], uint16_t bits, bool match) {
    Serial.print("!Q");
    for (int i = 0; i < 12; i++) Serial.printf(" %u", codes[i]);
    Serial.printf(" %u %d\n", bits, match);
}

// n cells of 0 or 1 as one word.
template <class T>
void streamCells(const T *cells, int n) {
    Serial.print(' ');
    for (int i = 0; i < n; i++) Serial.print(char('0' + (cells[i] ? 1 : 0)));
}

// The feature sensor's view: !G sensed bits ink(256) holes(256).
void streamSensed() {
    Serial.printf("!G sensed %u", sensed.bits);
    streamCells(&sensed.ink[0][0], features::GRID * features::GRID);
    streamCells(&sensed.hole[0][0], features::GRID * features::GRID);
    Serial.print('\n');
}

// 3x3 and FEAT: !G classify kind digit bits match [coverage per mille x9].
void streamClassify(uint16_t bits, bool match, const float *coverage = nullptr) {
    if (mode == MODE_FEATURES) streamSensed();
    Serial.printf("!G classify %d %d %u %d", mode, selected, bits, match);
    if (coverage)
        for (int i = 0; i < 9; i++) Serial.printf(" %d", int(coverage[i] * 1000));
    Serial.print('\n');
}

// ------------------------------------------------------------------------
// Talking to the board
// ------------------------------------------------------------------------

bool readMatch() { return digitalRead(PIN_MATCH) == LOW; }

// MATCH once K10 has finished moving after new wiper codes (see
// K10_FLOOR_MS).
bool settledMatch() {
    uint32_t t0 = millis(), changed = t0;
    bool m = readMatch();
    for (;;) {
        bool now = readMatch();
        uint32_t t = millis();
        if (now != m) { m = now; changed = t; }
        if (t - t0 >= K10_FLOOR_MS && t - changed >= K10_QUIET_MS) return m;
        if (t - t0 >= K10_TIMEOUT_MS) return m;
        delayMicroseconds(200);
    }
}

// The answer to a question on `bits`, the inputs presented at inputsAt:
// settledMatch, and a no with SLOW_LIT or more lit read again once they
// have had slowSettleMs, if it is on. `again`: 0 not read again, 1 read again and still
// no, 2 read again and yes.
bool answerMatch(uint16_t bits, int *again = nullptr) {
    bool m = settledMatch();
    int looked = 0;
    uint32_t since = millis() - inputsAt;
    if (!m && __builtin_popcount(bits) >= SLOW_LIT && since < slowSettleMs) {
        delay(slowSettleMs - since);
        m = settledMatch();
        looked = 1 + m;
        lookedAgain++;
        turnedYes += m;
    }
    if (again) *again = looked;
    return m;
}

// The twelve wiper codes the board holds now: this digit, this mode.
const uint16_t *program() { return PROGRAMS[mode][selected]; }

String programLabel() {
    return String("\"") + selected + "\" " + MODE_LABELS[mode] + "  " +
           String(ACCURACY_PERMILLE[mode][selected] / 10.0f, 1) + "% MNIST";
}

void programSelected() {
    if (snakeScreen) {                  // the snake loads its own, per move
        drawSnakeStatus();
        return;
    }
    if (flappyScreen) {                 // the profile's program
        loadFlappyProgram();
        return;
    }
    if (demoScreen()) {                 // each question loads its own
        demoBoardReady();
        return;
    }
    if (cnnScreen) {                    // every question loads its own
        banner(boardOk ? "draw a digit, then GO: the relays read it"
                       : "draw a digit, then GO (model, no board)",
               boardOk ? AMBER : TEXT);
        return;
    }
    if (!boardOk) {
        banner(scanScreen ? String("draw any digit (model, no board)")
                          : programLabel() + " (model)",
               TEXT);
        return;
    }
    // The program goes on now and is read back, so a pot that does not
    // answer shows before GO; then the board parks until GO loads it again.
    int digit = scanScreen ? SCAN_ORDER[0] : selected;
    int good = board::programVerified(PROGRAMS[mode][digit]);
    Serial.printf("program \"%d\" (%s): %d/12 wipers read back\n", digit,
                  MODE_LABELS[mode], good);
    restRelays();
    if (good == 12)
        banner(scanScreen ? String("draw any digit, then GO") : programLabel(),
               AMBER);
    else
        banner(String("wiper read-back ") + max(good, 0) + "/12 - check I2C", RED);
}

// MODE: CNN -> SCAN -> 3x3 -> FEAT -> SNAKE -> FLAPPY -> LIFE -> CONV ->
// LEARN -> XOR -> TTT -> FOUR -> MAZE -> CNN. Between the classifier screens it swaps the
// reduction and loads the same digit's program for it; leaving the demos
// puts a digit program back on the board. FREEZE ends with the screen.
void switchScreen() {
    if (cnnScreen) {
        cnnScreen = false;
        scanScreen = true;
        mode = MODE_FEATURES;
    } else if (scanScreen) {
        scanScreen = false;
        mode = MODE_PIXELS;             // 3x3
    } else if (demo == DEMO_MAZE) {
        demo = NO_DEMO;
        cnnScreen = true;
        mode = MODE_PIXELS;             // the full square
        cnnReset();
    } else if (demoScreen()) {
        enterDemo(demo + 1);
        return;
    } else if (flappyScreen) {
        flappyScreen = false;
        enterDemo(DEMO_LIFE);
        return;
    } else if (snakeScreen) {
        snakeScreen = false;
        snakeRunning = false;
        enterFlappy();
        return;
    } else if (mode == MODE_PIXELS) {
        mode = MODE_FEATURES;
    } else {
        enterSnake();
        return;
    }
    clearCanvas();
    drawSelector();
    restRelays();
    programSelected();
}

void setFrozen(bool f);

void switchMode() {
    setFrozen(false);
    switchScreen();
    streamMode();
}

// Present a frame the way the simulation does: blank, then the pixels, then
// wait for the relays. Returns the board's verdict.
bool presentAndRead(uint16_t pixels) {
    board::present(0);
    delay(BLANK_MS);
    board::present(pixels);
    delay(SETTLE_MS);
    return readMatch();
}

// The drawing through the feature sensor, logged: the nine bits for the
// relays.
uint16_t senseFeatures() {
    uint32_t t0 = micros();
    extractFeatures();
    Serial.printf("features (%lu us):", (unsigned long)(micros() - t0));
    for (int i = 0; i < features::N; i++)
        Serial.printf(" %s=%ld", features::SPECS[i].name, long(sensed.value[i]));
    Serial.println();
    return sensed.bits;
}

void classify() {
    uint16_t pixels;
    float coverage[9] = {};
    if (mode == MODE_FEATURES) {
        pixels = senseFeatures();
    } else {
        pixels = toPixels(coverage);
    }
    int z = board::nodeSteps(program(), pixels);
    bool model = z > 0;

    Serial.printf("%s ", MODE_LABELS[mode]);
    printBits(pixels);
    Serial.printf("  z=%+d  model=%d", z, model);

    auto show = [&](bool fired) {
        uint16_t colour = fired ? GREEN : RED;
        if (mode == MODE_FEATURES) showFeatures(sensed, sensedFrame, colour);
        else showPixels(pixels, colour);
        drawSelector(colour);
    };

    // The board rests parked: the digit's program goes on first.
    if (boardOk && !board::program(program())) boardOk = false;   // the retry loop looks again
    if (!boardOk) {
        Serial.println();
        streamQuestion(program(), pixels, model);
        streamClassify(pixels, model, mode == MODE_PIXELS ? coverage : nullptr);
        show(model);
        banner(String(model ? "model: MATCH \"" : "model: no \"") + selected +
                   "\"  (no board)", model ? GREEN : RED);
        return;
    }

    bool match = presentAndRead(pixels);
    restRelays();
    Serial.printf("  board=%d%s\n", match, match == model ? "" : "  MISMATCH");
    streamQuestion(program(), pixels, match);
    streamClassify(pixels, match, mode == MODE_PIXELS ? coverage : nullptr);
    show(match);
    if (match != model)
        banner(String("board ") + (match ? "MATCH" : "no") + ", model " +
                   (model ? "MATCH" : "no") + " - check wiring", RED);
    else
        banner(match ? String("MATCH  \"") + selected + "\""
                     : String("no match  \"") + selected + "\"",
               match ? GREEN : RED);
}

// Every possible frame through `codes`, board against model, 512 x 70 ms,
// with a bar at (x, y) filling to w px as it goes. Logs each disagreement
// and the total under `label`; returns how many disagree.
int boardDisagreements(const uint16_t codes[12], const String &label, int x,
                       int y, int w, int h) {
    int wrong = 0;
    for (uint16_t p = 0; p < 512; p++) {
        bool model = board::nodeSteps(codes, p) > 0;
        if (presentAndRead(p) != model) {
            wrong++;
            Serial.printf("%s: inputs %03x board!=model\n", label.c_str(), p);
        }
        if (p % 16 == 15) tft.fillRect(x, y, (p + 1) * w / 512, h, AMBER);
    }
    restRelays();
    Serial.printf("%s: %d/512 agree\n", label.c_str(), 512 - wrong);
    return wrong;
}

// Every possible frame, against the board's own arithmetic.
void selfTest() {
    if (!boardOk) { banner("self-test needs a board", RED); return; }
    if (!board::program(program())) {
        banner("self-test: the pots did not answer", RED);
        return;
    }
    clearCanvas();
    banner(String("self-test \"") + selected + "\" " + MODE_LABELS[mode] +
               ": 512 inputs ...", AMBER);
    int wrong = boardDisagreements(
        program(), String("self-test \"") + selected + "\"", 0, DRAW - 25,
        DRAW, 3);
    banner(String("self-test \"") + selected + "\": " + (512 - wrong) +
               "/512 agree", wrong ? RED : GREEN);
}

// ------------------------------------------------------------------------
// SCAN: one neuron reads any digit - the ten programs in turn, then
// head-to-heads between the ones that matched
// ------------------------------------------------------------------------

// The head-to-head for digits a and b: PAIR_PROGRAMS lights MATCH for the
// lower digit.
const uint16_t *pairProgram(int a, int b) {
    return PAIR_PROGRAMS[pairIndex(min(a, b), max(a, b))];
}
int pairWinner(int a, int b, bool match) { return match ? min(a, b) : max(a, b); }

struct Scan {
    uint16_t bits = 0;
    uint32_t boardMs = 0;           // the board's time, less the dwell
    String differ;                  // the first question board != model
};

// One question, the inputs already held: `codes` onto the pots and read
// back, then MATCH once K10 has followed the comparator; without a board the
// model answers. Logged as `what`. Returns MATCH, or -1 if the pots did not
// read back whole - the banner says so.
int ask(Scan &s, const uint16_t codes[12], const String &what) {
    int z = board::nodeSteps(codes, s.bits);
    bool model = z > 0, match = model;
    Serial.printf("  %s z=%+d model=%d", what.c_str(), z, model);
    if (boardOk) {
        uint32_t t0 = millis();
        int good = board::programVerified(codes);
        if (good != 12) {
            if (good < 0) boardOk = false;       // the retry loop looks again
            Serial.printf("  %d/12 wipers read back\n", max(good, 0));
            banner(what + " read back " + max(good, 0) + "/12 - check I2C", RED);
            return -1;
        }
        match = settledMatch();
        s.boardMs += millis() - t0;
        Serial.printf(" board=%d%s", match, match == model ? "" : "  MISMATCH");
        if (match != model && !s.differ.length()) s.differ = what;
    }
    Serial.println();
    streamQuestion(codes, s.bits, match);
    return match;
}

// The drawing's nine features go on the input relays once and stay there.
// Every digit's program is asked, in SCAN_ORDER: its button green for
// MATCH, red for no. If more than one matched, the first holds and each
// later one challenges it through their head-to-head - both amber while it
// is asked, then the winner green, so a loser stays amber. Without a board
// the model answers, as in the digit screens.
void scan() {
    Scan s;
    s.bits = senseFeatures();
    drawSelector();                              // no digit asked yet
    showFeatures(sensed, sensedFrame, AMBER);
    banner("asking all ten programs ...", AMBER);
    Serial.print("scan ");
    printBits(s.bits);
    Serial.println();
    streamSensed();
    Serial.print("!G scanstart\n");
    if (boardOk) {
        board::present(0);
        delay(BLANK_MS);
        board::present(s.bits);
        delay(SETTLE_MS);
    }
    int matched[10], count = 0;
    for (int k = 0; k < 10; k++) {
        int d = SCAN_ORDER[k];
        drawButton(d, AMBER);                    // on the pots now
        int m = ask(s, PROGRAMS[MODE_FEATURES][d], String("\"") + d + "\"");
        if (m < 0) {
            drawButton(d, PANEL);
            restRelays();
            return;
        }
        drawButton(d, m ? GREEN : RED);
        Serial.printf("!G scan %d %d\n", d, m);
        if (m) matched[count++] = d;
        delay(SCAN_DWELL_MS);
    }
    int found = count ? matched[0] : -1;
    String beat;                                 // who lost a head-to-head
    for (int i = 1; i < count; i++) {
        int c = matched[i];
        String what = String("\"") + min(found, c) + "\" or \"" + max(found, c) + "\"";
        drawButton(found, AMBER);
        drawButton(c, AMBER);
        banner(what + "?", AMBER);
        int m = ask(s, pairProgram(found, c), what);
        if (m < 0) {
            restRelays();
            return;
        }
        int winner = pairWinner(found, c, m);
        Serial.printf("!G scanpair %d %d %d\n", found, c, winner);
        beat += String(" \"") + (winner == found ? c : found) + "\"";
        found = winner;
        drawButton(found, GREEN);
        delay(SCAN_DWELL_MS);
    }
    restRelays();
    Serial.printf("!G scanend %d\n", found);

    uint16_t colour = found >= 0 ? GREEN : RED;
    showFeatures(sensed, sensedFrame, colour);
    String answer = found >= 0 ? String("\"") + found + "\"" : String("no digit");
    Serial.printf("scan: %s, %d of 10 matched", answer.c_str(), count);
    if (boardOk) Serial.printf(", %lu ms on the board", (unsigned long)s.boardMs);
    Serial.println();
    if (!boardOk)
        banner("model: " + answer + "  (no board)", colour);
    else if (s.differ.length())
        banner("board!=model on " + s.differ, RED);
    else if (found < 0)
        banner("no digit - none of 10 matched", RED);
    else
        banner("MATCH " + answer + (beat.length() ? ", beat" + beat : String()),
               GREEN);
}

// Self-test, one question: `codes` onto the pots, MATCH once K10 has
// followed, counted against the model. Returns the model's answer, so the
// test asks what a scan would; -1 if the pots stopped answering.
int testAsk(const uint16_t codes[12], uint16_t p, const String &what,
            int &questions, int &wrong) {
    if (!board::program(codes)) return -1;
    bool model = board::nodeSteps(codes, p) > 0;
    questions++;
    if (settledMatch() != model) {
        wrong++;
        Serial.printf("scan self-test: inputs %03x %s board!=model\n", p,
                      what.c_str());
    }
    return model;
}

// Every possible frame, held while the questions a scan would ask of it go
// to the board - the ten programs, and a head-to-head for each later match -
// board against model: 5,120 answers and the head-to-heads, about two
// minutes.
void scanSelfTest() {
    if (!boardOk) { banner("self-test needs a board", RED); return; }
    clearCanvas();
    drawSelector();
    banner("self-test: every input and question", AMBER);
    int questions = 0, wrong = 0;
    for (uint16_t p = 0; p < 512; p++) {
        board::present(0);
        delay(BLANK_MS);
        board::present(p);
        delay(SETTLE_MS);
        int holder = -1;                         // the model's, as a scan
        for (int k = 0; k < 10; k++) {
            int d = SCAN_ORDER[k];
            int m = testAsk(PROGRAMS[MODE_FEATURES][d], p,
                            String("\"") + d + "\"", questions, wrong);
            if (m == 1 && holder < 0) {
                holder = d;
            } else if (m == 1) {
                m = testAsk(pairProgram(holder, d), p,
                            String("\"") + min(holder, d) + "\" or \"" +
                                max(holder, d) + "\"",
                            questions, wrong);
                if (m >= 0) holder = pairWinner(holder, d, m);
            }
            if (m < 0) {
                restRelays();
                boardOk = false;                 // the retry loop looks again
                Serial.println("scan self-test: the pots stopped answering");
                banner("self-test: the pots stopped answering", RED);
                return;
            }
        }
        if (p % 16 == 15)
            tft.fillRect(0, DRAW - 25, (p + 1) * DRAW / 512, 3, AMBER);
    }
    restRelays();
    Serial.printf("scan self-test: %d/%d agree\n", questions - wrong, questions);
    banner(String("self-test: ") + (questions - wrong) + "/" + questions +
               " agree",
           wrong ? RED : GREEN);
}

// The digits are the scan's readout, not a selector.
void scanPress(int b, bool held) {
    if (b == BTN_CLR) {
        clearCanvas();
        drawSelector();
        restRelays();
        banner("draw any digit, then GO", TEXT);
    } else if (b == BTN_GO) {
        if (held) scanSelfTest();
        else scan();
    }
}

// ------------------------------------------------------------------------
// The two games' panel: the score, the end of a game, and whether the
// board has matched the model on everything it was asked
// ------------------------------------------------------------------------

constexpr int INPUTS_X = DRAW + 32, INPUTS_Y = 86, CHIP_PITCH = 16;
constexpr int QUESTIONS_Y = 149;

void drawScoreBox(int score, int best) {
    tft.fillRect(DRAW, MODE_H + 1, 80, SNAKE_BTN_Y - MODE_H - 2, BG);
    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(TEXT, BG);
    tft.drawString(String("SCORE ") + score, DRAW + 3, MODE_H + 5, 2);
    tft.drawString(String("BEST ") + best, DRAW + 3, MODE_H + 22, 1);
}

// The status line. `asking` is whether the board is answering this game;
// if it is not, the model plays.
void drawAgreement(bool asking, long asked, long agreed, const char *you) {
    String status = you;
    uint16_t colour = TEXT;
    if (aiPlays && !asking) {
        status = "model only";
    } else if (aiPlays && asked == agreed) {
        status = asked ? "board=model" : "board ready";
        colour = GREEN;
    } else if (aiPlays) {
        status = String(asked - agreed) + " disagree";
        colour = RED;
    }
    tft.setTextColor(colour, BG);
    tft.drawString(status, DRAW + 3, QUESTIONS_Y + 17, 1);
}

// Over the middle of the field: what happened, a line of numbers, and how
// to start again.
void drawGameOver(int top, const char *what, uint16_t colour,
                  const String &line) {
    tft.fillRoundRect(30, top, 180, 68, 8, PANEL);
    tft.drawRoundRect(30, top, 180, 68, 8, colour);
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(colour, PANEL);
    tft.drawString(what, DRAW / 2, top + 18, 4);
    tft.setTextColor(TEXT, PANEL);
    tft.drawString(line, DRAW / 2, top + 42, 2);
    tft.drawString("START: new game", DRAW / 2, top + 59, 1);
}

// ------------------------------------------------------------------------
// Snake: the relay neuron chooses the moves (snake.h)
// ------------------------------------------------------------------------

constexpr int SCELL = DRAW / snake::N;               // 30 px cells
const char MOVE_CHAR[snake::MOVES] = {'L', 'S', 'R'};

// What the board was asked for the last move, for the panel.
struct Question {
    int a, b;
    bool yes;                   // "a beats b"
};
Question lastAsked[2];
int lastAskedCount = 0;
const char *lastNote = nullptr; // why nothing was asked

bool hungry() { return aiPlays && game.hunger >= snake::HUNGRY; }

void drawCell(snake::Cell c, uint16_t colour) {
    tft.fillRoundRect(c.x * SCELL + 2, c.y * SCELL + 2, SCELL - 4, SCELL - 4, 6,
                      colour);
}

// Blank a cell inside its grid lines.
void clearCell(snake::Cell c) {
    tft.fillRect(c.x * SCELL + 1, c.y * SCELL + 1, SCELL - 1, SCELL - 1, BG);
}

void drawFood(snake::Cell c) {
    clearCell(c);
    tft.fillCircle(c.x * SCELL + SCELL / 2, c.y * SCELL + SCELL / 2, 8, RED);
}

void drawSnakeBoard() {
    tft.fillRect(0, 0, DRAW, DRAW, BG);
    for (int k = 1; k < snake::N; k++) {
        tft.drawFastHLine(0, k * SCELL, DRAW, PANEL);
        tft.drawFastVLine(k * SCELL, 0, DRAW, PANEL);
    }
    for (int i = game.len - 1; i >= 0; i--) drawCell(game.body[i], i ? GREEN : HEAD);
    if (!game.won) drawFood(game.food);
}

void drawScore() { drawScoreBox(game.score, bestScore); }

// Amber, and GREED, while a hungry snake has switched programs.
void drawProfileButton() { drawButton(BTN_PROFILE, hungry() ? AMBER : PANEL); }

// The nine relay inputs as the board sees them - one row per fact, one
// column per move, lit where the fact holds - with the chosen move's column
// in amber and an x over moves that would kill the snake.
void drawRelayInputs(const snake::View &v, int chosen) {
    static const char *const ROW[snake::FACTS] = {"SAFE", "GAIN", "TIDY"};
    tft.fillRect(DRAW, INPUTS_Y, 80, QUESTIONS_Y - INPUTS_Y - 1, BG);
    tft.setTextDatum(MC_DATUM);
    for (int m = 0; m < snake::MOVES; m++) {
        int x = INPUTS_X + m * CHIP_PITCH;
        bool pick = m == chosen;
        if (pick) tft.fillRect(x, INPUTS_Y, CHIP_PITCH - 2, 11, AMBER);
        tft.setTextColor(pick ? BG : v.alive[m] ? TEXT : RED, pick ? AMBER : BG);
        char label[2] = {v.alive[m] ? MOVE_CHAR[m] : 'x', 0};
        tft.drawString(label, x + (CHIP_PITCH - 2) / 2, INPUTS_Y + 6, 1);
    }
    tft.setTextDatum(ML_DATUM);
    for (int f = 0; f < snake::FACTS; f++) {
        int y = INPUTS_Y + 14 + f * CHIP_PITCH;
        tft.setTextColor(TEXT, BG);
        tft.drawString(ROW[f], DRAW + 3, y + 6, 1);
        for (int m = 0; m < snake::MOVES; m++) {
            int x = INPUTS_X + m * CHIP_PITCH;
            if (v.alive[m])
                tft.fillRect(x, y, CHIP_PITCH - 2, 12, v.fact(f, m) ? CYAN : PANEL);
            else
                tft.drawRect(x, y, CHIP_PITCH - 2, 12, PANEL);
        }
    }
}

// What the board was asked for the last move, and whether its answers have
// matched the model's all game.
void drawSnakeStatus() {
    if (!snakeScreen) return;
    tft.fillRect(DRAW, QUESTIONS_Y, 80, ACTION_Y - QUESTIONS_Y - 1, BG);
    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(TEXT, BG);
    for (int i = 0; i < lastAskedCount; i++) {
        const Question &q = lastAsked[i];
        char line[16];
        snprintf(line, sizeof line, "%c v %c -> %c", MOVE_CHAR[q.a],
                 MOVE_CHAR[q.b], MOVE_CHAR[q.yes ? q.a : q.b]);
        tft.drawString(line, DRAW + 3, QUESTIONS_Y + i * 8, 1);
    }
    if (lastAskedCount == 0 && lastNote)
        tft.drawString(lastNote, DRAW + 3, QUESTIONS_Y, 1);
    drawAgreement(boardOk, asked, agreed, "you steer");
}

void drawSnakePanel() {
    tft.fillRect(DRAW, 0, 80, 240, BG);
    drawButton(BTN_MODE, GREEN);
    drawScore();
    drawButton(BTN_PLAYER, PANEL);
    drawProfileButton();
    drawRelayInputs(snake::look(game), -1);
    drawSnakeStatus();
    drawButton(BTN_CLR, PANEL);
    drawButton(BTN_GO, snakeRunning ? AMBER : PANEL);
}

// !G snake dir score best over won food.x food.y bits alive chosen ai
// profile len x0 y0 x1 y1 ...: the board as it stands, and the facts and
// the choice of the move just made.
void streamSnake(const snake::View &v, int chosen) {
    Serial.printf("!G snake %d %d %d %d %d %d %d %u %d %d %d %d %d", game.dir, game.score,
                  bestScore, game.over, game.won, game.food.x, game.food.y, v.bits,
                  v.alive[0] | v.alive[1] << 1 | v.alive[2] << 2, chosen, aiPlays,
                  profile, game.len);
    for (int i = 0; i < game.len; i++) Serial.printf(" %d %d", game.body[i].x, game.body[i].y);
    Serial.print('\n');
}

void newGame() {
    snake::reset(game, esp_random());
    wantDir = game.dir;
    asked = agreed = 0;
    lastAskedCount = 0;
    lastNote = nullptr;
    snakeRunning = false;
    restRelays();
    drawSnakeBoard();
    drawSnakePanel();
    streamSnake(snake::look(game), -1);
}

void enterSnake() {
    snakeScreen = true;
    haveLast = false;
    newGame();
    Serial.println("snake: the relay neuron plays - GO to start");
}

void gameOver() {
    snakeRunning = false;
    if (game.score > bestScore) bestScore = game.score;
    restRelays();
    const char *what = game.won ? "BOARD FULL" : game.stalled ? "LOOPING"
                                                              : "GAME OVER";
    drawGameOver(86, what, game.won ? GREEN : AMBER,
                 String("score ") + game.score + " of " + (snake::CELLS - 3));
    streamSnake(snake::View{}, -1);
    drawScore();
    drawButton(BTN_GO, PANEL);
    Serial.printf("snake: %s, score %d in %d moves; board agreed with the "
                  "model on %ld/%ld questions\n",
                  what, game.score, game.moves, agreed, asked);
}

// The board chooses: present the nine facts once, then ask at most two
// questions, each a program loaded into the pots and answered on MATCH.
// Without a board the model answers, as in the digit screens.
int boardChooses(const snake::View &v) {
    const snake::Profile &p = snake::profileFor(game, profile);
    if (boardOk) {
        board::present(v.bits);
        delay(SETTLE_MS);
    }
    lastAskedCount = 0;
    return snake::choose(v, [&](int a, int b) {
        uint16_t codes[12];
        snake::pairProgram(p, a, b, codes);
        bool model = board::nodeSteps(codes, v.bits) > 0;
        bool yes = model;
        if (boardOk && board::program(codes)) {
            yes = settledMatch();
            asked++;
            agreed += yes == model;
            if (yes != model)
                Serial.printf("snake: board says %c %s %c, the model the "
                              "opposite\n", MOVE_CHAR[a],
                              yes ? "beats" : "loses to", MOVE_CHAR[b]);
        } else if (boardOk) {
            boardOk = false;                  // the retry loop looks again
            Serial.println("snake: the pots did not answer - the model decides");
        }
        if (lastAskedCount < 2) lastAsked[lastAskedCount++] = {a, b, yes};
        streamQuestion(codes, v.bits, yes);
        return yes;
    });
}

void snakeMove() {
    static bool wasHungry = false;
    snake::View v = snake::look(game);
    int m = snake::STRAIGHT;
    lastNote = nullptr;
    lastAskedCount = 0;
    if (aiPlays) {
        m = boardChooses(v);
        if (v.alive[0] + v.alive[1] + v.alive[2] == 1) lastNote = "one way out";
        if (m < 0) {                           // nowhere left to go
            game.over = true;
            lastNote = "boxed in";
            drawRelayInputs(v, -1);
            drawSnakeStatus();
            gameOver();
            return;
        }
        Serial.printf("snake %4d %-5s SAFE %d%d%d GAIN %d%d%d TIDY %d%d%d (L S R)",
                      game.moves, snake::profileFor(game, profile).name,
                      v.fact(0, 0), v.fact(0, 1), v.fact(0, 2), v.fact(1, 0),
                      v.fact(1, 1), v.fact(1, 2), v.fact(2, 0), v.fact(2, 1),
                      v.fact(2, 2));
        for (int i = 0; i < lastAskedCount; i++)
            Serial.printf("  %c>%c? %d", MOVE_CHAR[lastAsked[i].a],
                          MOVE_CHAR[lastAsked[i].b], lastAsked[i].yes);
        Serial.printf("  -> %c  score %d\n", MOVE_CHAR[m], game.score);
    } else {
        for (int k = 0; k < snake::MOVES; k++)
            if (snake::turn(game.dir, k) == wantDir) m = k;   // not a reversal
    }
    drawRelayInputs(v, m);
    drawSnakeStatus();

    snake::Cell oldHead = game.body[0], oldTail = game.body[game.len - 1];
    int oldScore = game.score;
    if (!snake::step(game, snake::turn(game.dir, m))) {    // YOU crashed
        drawCell(oldHead, RED);
        gameOver();
        return;
    }
    bool ate = game.score != oldScore;
    if (!ate && !snake::same(oldTail, game.body[0])) clearCell(oldTail);
    drawCell(oldHead, GREEN);
    drawCell(game.body[0], HEAD);
    if (ate) {
        drawScore();
        if (!game.won) drawFood(game.food);
    }
    if (hungry() != wasHungry) {
        wasHungry = hungry();
        drawProfileButton();
    }
    streamSnake(v, m);
    if (game.over) gameOver();
}

void snakePress(int b) {
    switch (b) {
    case BTN_CLR:
        newGame();
        break;
    case BTN_GO:
        if (game.over) newGame();
        snakeRunning = !snakeRunning;
        if (!snakeRunning) restRelays();
        drawButton(BTN_GO, snakeRunning ? AMBER : PANEL);
        break;
    case BTN_PLAYER:
        aiPlays = !aiPlays;
        wantDir = game.dir;             // YOU carries on straight until a tap
        if (!aiPlays) restRelays();
        drawButton(BTN_PLAYER, PANEL);
        drawProfileButton();
        drawSnakeStatus();
        break;
    case BTN_PROFILE:
        profile = (profile + 1) % snake::PROFILE_COUNT;
        drawProfileButton();
        break;
    }
}

// YOU: a tap steers the head toward it, along whichever axis is further.
void snakeTouch(int x, int y) {
    if (aiPlays) return;
    int dx = x - (game.body[0].x * SCELL + SCELL / 2);
    int dy = y - (game.body[0].y * SCELL + SCELL / 2);
    if (abs(dx) > abs(dy)) wantDir = dx > 0 ? snake::RIGHT : snake::LEFT;
    else if (dy != 0) wantDir = dy > 0 ? snake::DOWN : snake::UP;
}

// ------------------------------------------------------------------------
// Flappy Bird: the relay neuron decides every frame (flappy.h)
// ------------------------------------------------------------------------

const uint16_t PIPE_LIP = 0x1C44, FLOOR = 0x4A20, BIRD = AMBER;

flappy::Game flight;
int flappyProfile = 0;                  // index into FLAPPY_PROGRAMS
bool flappyRunning = false;
bool youFlap = false;                   // YOU: a tap since the last frame
int flappyBest = 0;
long framesAsked = 0, framesAgreed = 0; // board against model, this game
uint16_t presented = 0xFFFF;            // what the input relays hold; unknown
int flappyWipers = -1;                  // the program's read-back, -1 not loaded
uint16_t shownBits = 0xFFFF;            // what the panel shows
int shownZ = 0;
bool shownFlap = false;

const uint16_t *flappyProgram() { return FLAPPY_PROGRAMS[flappyProfile]; }

// Columns x0..x1-1 of pipe p in `colour`, clipped to the field, with a
// darker lip at each edge of the opening.
void drawPipeColumns(const flappy::Pipe &p, int x0, int x1, uint16_t colour) {
    x0 = max(x0, 0);
    x1 = min(x1, flappy::W);
    if (x1 <= x0) return;
    int top = p.gap - flappy::GAP / 2, bottom = p.gap + flappy::GAP / 2;
    bool pipe = colour != BG;
    tft.fillRect(x0, 0, x1 - x0, top - (pipe ? 3 : 0), colour);
    tft.fillRect(x0, bottom + (pipe ? 3 : 0), x1 - x0,
                 flappy::H - bottom - (pipe ? 3 : 0), colour);
    if (pipe) {
        tft.fillRect(x0, top - 3, x1 - x0, 3, PIPE_LIP);
        tft.fillRect(x0, bottom, x1 - x0, 3, PIPE_LIP);
    }
}

void drawBird(int y, uint16_t colour) {
    tft.fillCircle(flappy::BIRD_X, y, flappy::BIRD_R, colour);
    if (colour != BG)
        tft.fillCircle(flappy::BIRD_X + 3, y - 2, 1, BG);   // the eye
}

// The whole field: sky, floor, pipes and bird.
void drawFlappyField() {
    tft.fillRect(0, 0, DRAW, flappy::H, BG);
    tft.fillRect(0, flappy::H, DRAW, DRAW - flappy::H, FLOOR);
    for (int i = 0; i < flappy::PIPES; i++)
        drawPipeColumns(flight.pipes[i], flight.pipes[i].x,
                        flight.pipes[i].x + flappy::PIPE_W, GREEN);
    drawBird(flight.y / flappy::Q, BIRD);
}

// One frame on screen. The pipes moved SPEED px: paint the strip each one
// gained on the left and clear the strip it left on the right, rather than
// the whole field. The bird is erased - down to the floor, not into it: at
// its lowest it is only a pixel clear - the pipe columns under it
// repainted, and it is drawn at its new height.
void drawFlightFrame(int oldY) {
    constexpr int R = flappy::BIRD_R + 1;
    int bottom = min(oldY + R, flappy::H - 1);
    tft.fillRect(flappy::BIRD_X - R, oldY - R, 2 * R + 1, bottom - oldY + R + 1,
                 BG);
    for (int i = 0; i < flappy::PIPES; i++) {
        const flappy::Pipe &p = flight.pipes[i];
        drawPipeColumns(p, p.x, p.x + flappy::SPEED, GREEN);
        drawPipeColumns(p, p.x + flappy::PIPE_W,
                        p.x + flappy::PIPE_W + flappy::SPEED, BG);
        drawPipeColumns(p, max(p.x, flappy::BIRD_X - R),
                        min(p.x + flappy::PIPE_W, flappy::BIRD_X + R + 1), GREEN);
    }
    drawBird(flight.y / flappy::Q, flight.over ? RED : BIRD);
}

void drawFlappyScore() { drawScoreBox(flight.score, flappyBest); }

// The nine relay inputs as the 3x3 they reach the relays in - the depth
// thermometer across the first five, SINKING, then what the PIPE will do -
// lit where the fact holds, under the decision.
void drawFlappyInputs(uint16_t bits, int z, bool flap) {
    static const char *const ROW[3] = {"LOW", "LOW", "PIPE"};
    tft.fillRect(DRAW, INPUTS_Y, 80, QUESTIONS_Y - INPUTS_Y - 1, BG);
    tft.setTextDatum(ML_DATUM);
    tft.setTextColor(flap ? BG : TEXT, flap ? GREEN : BG);
    if (flap) tft.fillRect(DRAW + 2, INPUTS_Y, 76, 12, GREEN);
    tft.drawString(flap ? "FLAP" : "wait", DRAW + 4, INPUTS_Y + 6, 1);
    tft.setTextDatum(MR_DATUM);
    tft.drawString(String("z") + (z > 0 ? "+" : "") + z, DRAW + 76, INPUTS_Y + 6, 1);
    tft.setTextDatum(ML_DATUM);
    for (int r = 0; r < 3; r++) {
        int y = INPUTS_Y + 16 + r * CHIP_PITCH;
        tft.setTextColor(TEXT, BG);
        tft.drawString(ROW[r], DRAW + 3, y + 6, 1);
        for (int c = 0; c < 3; c++)
            tft.fillRect(INPUTS_X + c * CHIP_PITCH, y, CHIP_PITCH - 2, 12,
                         (bits >> (3 * r + c)) & 1 ? CYAN : PANEL);
    }
    shownBits = bits;
    shownZ = z;
    shownFlap = flap;
}

// The board flies only on a program that read back whole; otherwise the
// model does.
bool flappyAsking() { return boardOk && flappyWipers == 12; }

// The program on the pots - red if it did not read back whole - and whether
// the board has matched the model on every frame of this game.
void drawFlappyStatus() {
    if (!flappyScreen) return;
    tft.fillRect(DRAW, QUESTIONS_Y, 80, ACTION_Y - QUESTIONS_Y - 1, BG);
    tft.setTextDatum(TL_DATUM);
    bool partial = boardOk && flappyWipers >= 0 && flappyWipers < 12;
    tft.setTextColor(partial ? RED : TEXT, BG);
    String wipers = !boardOk ? String("no board")
                    : flappyWipers < 0 ? String("pots ...")
                    : String(flappyWipers) + "/12 pots";
    tft.drawString(wipers, DRAW + 3, QUESTIONS_Y, 1);
    drawAgreement(flappyAsking(), framesAsked, framesAgreed, "you fly");
}

void drawFlappyPanel() {
    tft.fillRect(DRAW, 0, 80, 240, BG);
    drawButton(BTN_MODE, GREEN);
    drawFlappyScore();
    drawButton(BTN_PLAYER, PANEL);
    drawButton(BTN_PROFILE, PANEL);
    uint16_t bits = flappy::sense(flight);
    int z = board::nodeSteps(flappyProgram(), bits);
    drawFlappyInputs(bits, z, z > 0);
    drawFlappyStatus();
    drawButton(BTN_CLR, PANEL);
    drawButton(BTN_GO, flappyRunning ? AMBER : PANEL);
}

// Put the profile's twelve codes on the pots and read them back. If the
// pots do not answer, the board is gone, as the snake finds it.
void loadFlappyProgram() {
    presented = 0xFFFF;
    flappyWipers = -1;
    if (boardOk) {
        flappyWipers = board::programVerified(flappyProgram());
        if (flappyWipers < 0) {
            boardOk = false;                  // the retry loop looks again
            Serial.println("flappy: the pots did not answer - the model flies");
        } else {
            Serial.printf("flappy: program %s, %d/12 wipers read back\n",
                          FLAPPY_NAMES[flappyProfile], flappyWipers);
        }
    }
    drawFlappyStatus();
}

// !G flappy y vy score best frames over won ai profile bits flap, then each
// pipe's x and gap: the field after a frame.
void streamFlappy(uint16_t bits, bool flap) {
    Serial.printf("!G flappy %d %d %d %d %d %d %d %d %d %u %d", flight.y, flight.vy, flight.score,
                  flappyBest, flight.frames, flight.over, flight.won, aiPlays, flappyProfile, bits, flap);
    for (int i = 0; i < flappy::PIPES; i++)
        Serial.printf(" %d %d", flight.pipes[i].x, flight.pipes[i].gap);
    Serial.print('\n');
}

void newFlight() {
    flappy::reset(flight, esp_random());
    framesAsked = framesAgreed = 0;
    flappyRunning = youFlap = false;
    restRelays();
    drawFlappyField();
    drawFlappyPanel();
    streamFlappy(0, false);
}

void enterFlappy() {
    flappyScreen = true;
    haveLast = false;
    newFlight();
    loadFlappyProgram();
    Serial.println("flappy: the relay neuron flaps - GO to start, hold GO "
                   "(or send t) for the 512-input self-test");
}

void flappyOver() {
    flappyRunning = false;
    if (flight.score > flappyBest) flappyBest = flight.score;
    restRelays();
    const char *what = flight.won ? "250 PIPES!" : "GAME OVER";
    drawGameOver(80, what, flight.won ? GREEN : AMBER,
                 String("score ") + flight.score + "  flaps " + flight.flaps);
    drawFlappyScore();
    drawButton(BTN_GO, PANEL);
    Serial.printf("flappy: %s, %s, score %d in %d frames, %d flaps; board "
                  "agreed with the model on %ld/%ld frames\n",
                  what, FLAPPY_NAMES[flappyProfile], flight.score,
                  flight.frames, flight.flaps, framesAgreed, framesAsked);
}

// One frame of play. The nine facts go to the input relays only when they
// change - the relays hold them, so MATCH is already the answer otherwise -
// and then the board has three relay operate times to answer. If the board
// stops answering, the model flies and the retry loop looks for it.
void flappyFrame() {
    uint16_t bits = flappy::sense(flight);
    int z = board::nodeSteps(flappyProgram(), bits);
    bool model = z > 0, flap = model;
    bool restatus = false;                  // the status line has changed
    if (!aiPlays) {
        flap = youFlap;
        youFlap = false;
    } else if (flappyAsking()) {
        bool fresh = bits != presented;
        if (fresh && !board::present(bits)) {
            boardOk = false;
            presented = 0xFFFF;
            restatus = true;
            Serial.println("flappy: the board did not answer - the model flies");
        } else {
            if (fresh) {
                presented = bits;
                delay(FLAPPY_SETTLE_MS);
            }
            flap = readMatch();
            framesAsked++;
            framesAgreed += flap == model;
            // the first answer turns "board ready" to "board=model"; each
            // disagreement changes the count
            restatus = framesAsked == 1 || flap != model;
            if (flap != model) {
                Serial.printf("flappy: frame %d, inputs ", flight.frames);
                printBits(bits);
                Serial.printf(" z=%+d: board %s, model %s\n", z,
                              flap ? "FLAP" : "wait", model ? "FLAP" : "wait");
            }
        }
    }
    if (aiPlays) streamQuestion(flappyProgram(), bits, flap);
    int oldY = flight.y / flappy::Q, oldScore = flight.score;
    flappy::step(flight, flap);
    streamFlappy(bits, flap);
    drawFlightFrame(oldY);
    if (bits != shownBits || z != shownZ || flap != shownFlap)
        drawFlappyInputs(bits, z, flap);
    if (flight.score != oldScore) drawFlappyScore();
    if (restatus) drawFlappyStatus();
    if (flight.over) flappyOver();
}

// Every possible frame of facts through the profile's program, board
// against model: the same 512 the FPGA testbench and flappy.py check. It
// runs on a program that read back short too - which inputs disagree is
// how a bad pot shows - and says so above the bar.
void flappySelfTest() {
    if (boardOk) loadFlappyProgram();       // the board may be parked
    if (!boardOk) {
        Serial.println("flappy self-test needs a board");
        return;
    }
    flappyRunning = false;
    tft.fillRect(0, 0, DRAW, flappy::H, BG);
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(AMBER, BG);
    tft.drawString(String("self-test ") + FLAPPY_NAMES[flappyProfile], DRAW / 2,
                   90, 4);
    bool whole = flappyWipers == 12;
    tft.setTextColor(whole ? TEXT : RED, BG);
    tft.drawString(whole ? String("512 inputs, board vs model")
                         : String("only ") + flappyWipers +
                               "/12 pots read back",
                   DRAW / 2, 118, 2);
    int wrong = boardDisagreements(
        flappyProgram(), String("flappy self-test ") + FLAPPY_NAMES[flappyProfile],
        20, 140, DRAW - 40, 6);
    presented = 0;
    tft.setTextColor(wrong ? RED : GREEN, BG);
    tft.drawString(String(512 - wrong) + "/512 agree", DRAW / 2, 170, 4);
    delay(1500);
    drawFlappyField();
    drawFlappyPanel();
}

void flappyPress(int b, bool held) {
    switch (b) {
    case BTN_CLR:
        newFlight();
        break;
    case BTN_GO:
        if (held) {
            flappySelfTest();
            break;
        }
        if (flight.over) newFlight();
        flappyRunning = !flappyRunning;
        if (flappyRunning) loadFlappyProgram();   // the board rests parked
        else restRelays();
        drawButton(BTN_GO, flappyRunning ? AMBER : PANEL);
        break;
    case BTN_PLAYER:
        aiPlays = !aiPlays;
        if (aiPlays && flappyRunning) loadFlappyProgram();
        else if (!aiPlays) restRelays();
        drawButton(BTN_PLAYER, PANEL);
        drawFlappyStatus();
        break;
    case BTN_PROFILE:
        flappyProfile = (flappyProfile + 1) % FLAPPY_PROFILES;
        drawButton(BTN_PROFILE, PANEL);
        loadFlappyProgram();
        break;
    }
}

// YOU: a tap on the field is a flap, once per tap.
void flappyTap() {
    if (!aiPlays) youFlap = true;
}

bool flappyRunningNow() { return flappyRunning; }
int flappyProfileIndex() { return flappyProfile; }

// ------------------------------------------------------------------------
// The demos' shared parts: one way to ask the board, and the panel
// ------------------------------------------------------------------------

const uint16_t MAGENTA = 0xF81F;

// What the relays and pots hold, so a question changes only what it has to
// - a new program clicks the pots, new inputs the relays - and how the
// board's answers have compared with the model's on this screen.
struct OnBoard {
    uint16_t bits = 0xFFFF;             // on the input relays; unknown
    uint16_t codes[12];
    bool loaded = false;                // `codes` are on the pots
    long asked = 0, agreed = 0;
    void forget() {
        bits = 0xFFFF;
        loaded = false;
    }
};
OnBoard onBoard;
String demoProgram;                     // the program on the pots, for the panel
String nineShown;                       // what drawNine last drew

void drawDemoStatus(bool force = false);

// One answer: `codes` onto the pots and `bits` onto the relays, each only
// if it changed, then MATCH once K10 has followed. Without a board - or once
// it stops answering, until the retry loop finds it again - the model
// answers.
bool askBoard(const uint16_t codes[12], uint16_t bits) {
    bool model = board::nodeSteps(codes, bits) > 0;
    if (!boardOk) {
        streamQuestion(codes, bits, model);
        return model;
    }
    bool ok = true;
    if (!onBoard.loaded || memcmp(onBoard.codes, codes, sizeof onBoard.codes)) {
        ok = board::program(codes);
        memcpy(onBoard.codes, codes, sizeof onBoard.codes);
        onBoard.loaded = ok;
    }
    if (ok && bits != onBoard.bits) {
        ok = board::present(bits);
        inputsAt = millis();
        onBoard.bits = bits;
        delay(inputSettleMs);            // the input and weight ranks, in series
    }
    if (!ok) {
        boardOk = false;                // the retry loop looks again
        onBoard.forget();
        Serial.println("demo: the board did not answer - the model decides");
        drawDemoStatus(true);
        streamQuestion(codes, bits, model);
        return model;
    }
    bool match = answerMatch(bits);
    onBoard.asked++;
    onBoard.agreed += match == model;
    if (match != model) {
        Serial.print("demo: inputs ");
        printBits(bits);
        Serial.printf(" z=%+d: board %d, model %d\n",
                      board::nodeSteps(codes, bits), match, model);
    }
    streamQuestion(codes, bits, match);
    return match;
}

// The board parked, between runs: every input relay released and all twelve
// pots at code 0, so the node sits near 0 V and K10 stays released. The
// inputs alone are not enough - the node is then the program's bias, and
// within a few steps of the threshold K10 chatters. Whatever asks the board
// next loads its own program.
void restRelays() {
    static const uint16_t PARKED[12] = {};
    onBoard.forget();
    presented = 0xFFFF;
    if (!boardOk) return;
    if (board::present(0)) onBoard.bits = presented = 0;
    board::programRaw(PARKED);
}

// Under MODE, where the games keep their score: a line, and a smaller one.
void drawInfo(const String &top, const String &bottom) {
    tft.fillRect(DRAW, MODE_H + 1, 80, SNAKE_BTN_Y - MODE_H - 2, BG);
    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(TEXT, BG);
    tft.drawString(top, DRAW + 3, MODE_H + 5, 2);
    tft.drawString(bottom, DRAW + 3, MODE_H + 22, 1);
}

// The nine inputs as the relays hold them, in their 3x3, under a title.
void drawNine(const String &title, uint16_t bits) {
    String key = title + bits;
    if (key == nineShown) return;
    nineShown = key;
    tft.fillRect(DRAW, INPUTS_Y, 80, QUESTIONS_Y - INPUTS_Y - 1, BG);
    tft.setTextDatum(ML_DATUM);
    tft.setTextColor(TEXT, BG);
    tft.drawString(title, DRAW + 3, INPUTS_Y + 6, 1);
    for (int i = 0; i < 9; i++)
        tft.fillRect(INPUTS_X + (i % 3) * CHIP_PITCH,
                     INPUTS_Y + 16 + (i / 3) * CHIP_PITCH, CHIP_PITCH - 2, 12,
                     (bits >> i) & 1 ? CYAN : PANEL);
}

// The program on the pots, and whether the board has matched the model on
// everything it was asked on this screen. Redrawn only when it changes.
void drawDemoStatus(bool force) {
    if (!demoScreen()) return;
    String state;
    uint16_t colour = GREEN;
    if (!boardOk) {
        state = "model only";
        colour = TEXT;
    } else if (onBoard.asked == onBoard.agreed) {
        state = onBoard.asked ? "board=model" : "board ready";
    } else {
        state = String(onBoard.asked - onBoard.agreed) + " disagree";
        colour = RED;
    }
    static String shown;
    if (!force && shown == demoProgram + state) return;
    shown = demoProgram + state;
    tft.fillRect(DRAW, QUESTIONS_Y, 80, ACTION_Y - QUESTIONS_Y - 1, BG);
    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(TEXT, BG);
    tft.drawString(demoProgram, DRAW + 3, QUESTIONS_Y, 1);
    tft.setTextColor(colour, BG);
    tft.drawString(state, DRAW + 3, QUESTIONS_Y + 17, 1);
}

// The column for a demo; each fills in its own numbers and inputs.
void drawDemoPanel() {
    tft.fillRect(DRAW, 0, 80, 240, BG);
    nineShown = "";
    drawButton(BTN_MODE, GREEN);
    if (buttonShown(BTN_PLAYER)) drawButton(BTN_PLAYER, PANEL);
    if (buttonShown(BTN_PROFILE)) drawButton(BTN_PROFILE, PANEL);
    drawButton(BTN_CLR, PANEL);
    drawButton(BTN_GO, PANEL);
    drawDemoStatus(true);
}

// ------------------------------------------------------------------------
// LIFE: the Game of Life, every cell decided on the board (life.h)
// ------------------------------------------------------------------------

constexpr int LCELL = 21;                                       // px a cell
constexpr int LIFE_X = (DRAW - life::N * LCELL) / 2, LIFE_Y = 3;  // to y 213
constexpr uint32_t LIFE_GEN_MS = 400;   // a pause between generations

life::World world;
uint8_t lifeNext[life::CELLS];          // the generation being decided
int lifePattern = 0, lifeGen = 0;
bool lifeRunning = false;
int lifePass = 0, lifeCursor = 0;       // ENOUGH (0) or CROWDED (1); next cell
int lifeAsking = -1;                    // the cell outlined, or -1
uint32_t lifeGenAt = 0;

void drawLifeCell(int i, uint16_t outline = 0) {
    int x = LIFE_X + (i % life::N) * LCELL, y = LIFE_Y + (i / life::N) * LCELL;
    tft.fillRect(x + 1, y + 1, LCELL - 1, LCELL - 1, BG);
    if (world.cell[i])
        tft.fillRoundRect(x + 3, y + 3, LCELL - 5, LCELL - 5, 4, GREEN);
    if (outline) tft.drawRect(x + 1, y + 1, LCELL - 1, LCELL - 1, outline);
}

void drawLifeWorld() {
    tft.fillRect(0, 0, DRAW, DRAW - 22, BG);
    for (int k = 0; k <= life::N; k++) {
        tft.drawFastHLine(LIFE_X, LIFE_Y + k * LCELL, life::N * LCELL + 1, PANEL);
        tft.drawFastVLine(LIFE_X + k * LCELL, LIFE_Y, life::N * LCELL + 1, PANEL);
    }
    for (int i = 0; i < life::CELLS; i++) drawLifeCell(i);
    lifeAsking = -1;
}

void drawLifeInfo() {
    drawInfo(String("GEN ") + lifeGen,
             String(life::population(world)) + " alive");
}

const char *lifePassName(int pass) { return pass ? "CROWDED v>=8" : "ENOUGH v>=5"; }

// Back to the start of a generation, a half-decided one dropped.
void lifeIdle() {
    if (lifeAsking >= 0) drawLifeCell(lifeAsking);
    lifeAsking = -1;
    lifePass = lifeCursor = 0;
    demoProgram = lifePassName(0);
}

// !G life gen running pattern cells(100): the world; !G lifeq cell pass
// fired: one question of the generation being decided.
void streamLife() {
    Serial.printf("!G life %d %d %d", lifeGen, lifeRunning, lifePattern);
    streamCells(world.cell, life::CELLS);
    Serial.print('\n');
}

void lifeSeed() {
    life::seed(world, lifePattern, esp_random());
    lifeGen = 0;
    lifeIdle();
    drawLifeWorld();
    drawLifeInfo();
    streamLife();
}

// The new generation, all at once, as Life has it.
void lifeCommit() {
    int born = 0, died = 0;
    for (int i = 0; i < life::CELLS; i++) {
        if (lifeNext[i] == world.cell[i]) continue;
        if (lifeNext[i]) born++;
        else died++;
        world.cell[i] = lifeNext[i];
        drawLifeCell(i);
    }
    lifeGen++;
    lifeIdle();
    lifeGenAt = millis();
    drawLifeInfo();
    streamLife();
    int alive = life::population(world);
    Serial.printf("life: generation %d, %d born, %d died, %d alive; board "
                  "agreed with the model on %ld/%ld\n", lifeGen, born, died,
                  alive, onBoard.agreed, onBoard.asked);
    if (alive && born + died) {
        banner(String("gen ") + lifeGen + ": " + born + " born, " + died + " died",
               TEXT);
        return;
    }
    lifeRunning = false;
    restRelays();
    drawButton(BTN_GO, PANEL);
    banner(String(alive ? "still life" : "died out") + " at generation " + lifeGen,
           AMBER);
}

// One question of the generation in progress. The first pass asks ENOUGH
// of every cell with life around it; the second asks CROWDED of the cells
// where ENOUGH fired. A cell with nothing around it stays dead unasked.
void lifeTick() {
    if (lifePass == 0 && lifeCursor == 0 && millis() - lifeGenAt < LIFE_GEN_MS)
        return;
    while (lifeCursor < life::CELLS) {
        int i = lifeCursor++;
        uint16_t bits = life::neighbourhood(world, i % life::N, i / life::N);
        if (lifePass == 0 && !bits) {
            lifeNext[i] = 0;
            continue;
        }
        if (lifePass == 1 && !lifeNext[i]) continue;
        if (lifeAsking >= 0) drawLifeCell(lifeAsking);
        lifeAsking = i;
        drawLifeCell(i, lifePass ? RED : AMBER);
        drawNine(lifePass ? "CROWDED?" : "ENOUGH?", bits);
        uint16_t codes[12];
        life::program(lifePass ? life::CROWDED : life::ENOUGH, codes);
        bool fired = askBoard(codes, bits);
        Serial.printf("!G lifeq %d %d %d\n", i, lifePass, fired);
        if (lifePass == 0) lifeNext[i] = fired;
        else if (fired) lifeNext[i] = 0;
        drawDemoStatus();
        return;
    }
    if (lifePass == 0) {                // every cell asked ENOUGH: now CROWDED
        lifePass = 1;
        lifeCursor = 0;
        demoProgram = lifePassName(1);
        drawDemoStatus();
        return;
    }
    lifeCommit();
    drawDemoStatus();
}

void enterLife() {
    lifeRunning = false;
    lifeSeed();
    drawDemoPanel();
    drawLifeInfo();
    drawNine("NEIGHBOURS", 0);
    banner("tap cells to edit, START to run", TEXT);
    Serial.println("life: the board decides every cell - two programs a "
                   "generation");
}

void lifePress(int b) {
    switch (b) {
    case BTN_CLR:
        lifeRunning = false;
        life::clear(world);
        lifeGen = 0;
        lifeIdle();
        drawLifeWorld();
        drawLifeInfo();
        drawButton(BTN_GO, PANEL);
        restRelays();
        banner("tap cells to bring them to life", TEXT);
        streamLife();
        break;
    case BTN_GO:
        lifeRunning = !lifeRunning;
        if (lifeRunning) {
            if (!life::population(world)) lifeSeed();
            lifeGenAt = 0;
            banner("the board decides every cell", AMBER);
        } else {
            lifeIdle();
            restRelays();
            banner(String("paused at generation ") + lifeGen, TEXT);
        }
        drawButton(BTN_GO, lifeRunning ? AMBER : PANEL);
        break;
    case BTN_PROFILE:
        lifePattern = (lifePattern + 1) % life::PATTERNS;
        lifeRunning = false;
        lifeSeed();
        drawButton(BTN_PROFILE, PANEL);
        drawButton(BTN_GO, PANEL);
        restRelays();
        banner(String("pattern ") + life::PATTERN_NAMES[lifePattern] +
                   " - START to run", TEXT);
        break;
    }
}

// Between runs, a tap brings a cell to life or kills it.
void lifeTouch(int x, int y, bool fresh) {
    if (!fresh || lifeRunning || x < LIFE_X || y < LIFE_Y) return;
    int cx = (x - LIFE_X) / LCELL, cy = (y - LIFE_Y) / LCELL;
    if (cx >= life::N || cy >= life::N) return;
    int i = cy * life::N + cx;
    world.cell[i] ^= 1;
    drawLifeCell(i);
    drawLifeInfo();
    streamLife();
}

// ------------------------------------------------------------------------
// CONV: a convolution layer, every output pixel a question (conv.h)
// ------------------------------------------------------------------------

constexpr int CCELL = DRAW / conv::N;                  // 20 px of drawing a cell
constexpr int MAP_CELL = 8, MAP = conv::N * MAP_CELL;  // 96 px maps
const uint16_t KERNEL_COLOUR[conv::KERNELS] = {CYAN, AMBER, HEAD, MAGENTA};

conv::Image convIn;
uint8_t convOut[conv::KERNELS][conv::N][conv::N];
bool convMaps = false;                  // the maps are on screen, not the drawing
bool convRunning = false;
int convCursor = 0, convKernel = 0;     // the patch, and its next kernel
int convPatches = 0;                    // patches asked this run

// The four maps two by two, each under its kernel's name.
int mapX(int k) { return 12 + (k % 2) * (MAP + 24); }   // 12, 132
int mapY(int k) { return 10 + (k / 2) * (MAP + 12); }   // 10, 118: to 214

// Lit in the kernel's colour where it fired, grey where there was ink.
uint16_t mapColour(int k, int x, int y) {
    return convOut[k][y][x] ? KERNEL_COLOUR[k] : convIn.px[y][x] ? GRID : PANEL;
}

void drawMapCell(int k, int x, int y, uint16_t colour) {
    tft.fillRect(mapX(k) + x * MAP_CELL, mapY(k) + y * MAP_CELL, MAP_CELL - 1,
                 MAP_CELL - 1, colour);
}

void drawMapLabel(int k, const String &text) {
    tft.fillRect(mapX(k), mapY(k) - 10, MAP, 9, BG);
    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(KERNEL_COLOUR[k], BG);
    tft.drawString(text, mapX(k), mapY(k) - 10, 1);
}

void drawMaps() {
    tft.fillRect(0, 0, DRAW, DRAW - 22, BG);
    for (int k = 0; k < conv::KERNELS; k++) {
        drawMapLabel(k, conv::KERNEL[k].name);
        for (int y = 0; y < conv::N; y++)
            for (int x = 0; x < conv::N; x++) drawMapCell(k, x, y, mapColour(k, x, y));
    }
}

// Paper with a dotted 12 x 12 grid: where the cells fall.
void drawConvPaper() {
    memset(ink, 0, sizeof(ink));
    pathLen = 0;
    haveLast = false;
    tft.fillRect(0, 0, DRAW, DRAW, BG);
    for (int k = 1; k < conv::N; k++)
        for (int t = 0; t < DRAW - 24; t += 4) {
            tft.drawPixel(t, k * CCELL, GRID);
            tft.drawPixel(k * CCELL, t, GRID);
        }
}

// The drawing as 12 x 12 cells: a cell is ink if a fifth of it is. Returns
// whether there is any.
bool readDrawing() {
    bool any = false;
    for (int cy = 0; cy < conv::N; cy++)
        for (int cx = 0; cx < conv::N; cx++) {
            int count = 0;
            for (int y = cy * CCELL; y < (cy + 1) * CCELL; y++)
                for (int x = cx * CCELL; x < (cx + 1) * CCELL; x++)
                    count += (ink[(y * DRAW + x) >> 3] >> (x & 7)) & 1;
            convIn.px[cy][cx] = count >= CCELL * CCELL / 5;
            any |= convIn.px[cy][cx];
        }
    return any;
}

void convStart() {
    if (!convMaps) {
        if (!readDrawing()) {
            banner("draw something first", RED);
            return;
        }
        convMaps = true;
    }
    memset(convOut, 0, sizeof convOut);
    convCursor = convKernel = convPatches = 0;
    Serial.print("!G convin");
    streamCells(&convIn.px[0][0], conv::N * conv::N);
    Serial.print('\n');
    drawMaps();
    convRunning = true;
    drawButton(BTN_GO, AMBER);
    banner("four kernels, patch by patch", AMBER);
}

void convDone() {
    convRunning = false;
    Serial.printf("!G convdone %d\n", convPatches);
    restRelays();
    drawButton(BTN_GO, PANEL);
    Serial.printf("conv: %d patches x %d kernels;", convPatches, conv::KERNELS);
    for (int k = 0; k < conv::KERNELS; k++) {
        int fired = 0;
        for (int y = 0; y < conv::N; y++)
            for (int x = 0; x < conv::N; x++) fired += convOut[k][y][x];
        drawMapLabel(k, String(conv::KERNEL[k].name) + "  " + fired);
        Serial.printf(" %s %d", conv::KERNEL[k].name, fired);
    }
    Serial.printf("; board agreed with the model on %ld/%ld\n", onBoard.agreed,
                  onBoard.asked);
    banner(String(convPatches * conv::KERNELS) + " answers from the board", GREEN);
}

// One question: the next patch with ink in it, through the next kernel. The
// four kernels take turns on the pots while a patch is held on the relays.
// Blank patches stay dark in every map without asking.
void convTick() {
    while (convCursor < conv::N * conv::N) {
        int x = convCursor % conv::N, y = convCursor / conv::N;
        uint16_t bits = conv::patch(convIn, x, y);
        if (!bits) {
            convCursor++;
            continue;
        }
        int k = convKernel;
        if (k == 0) {
            convPatches++;
            drawNine(String("PATCH ") + x + "," + y, bits);
            drawInfo("CONV", String(convPatches) + " patches");
        }
        demoProgram = conv::KERNEL[k].name;
        drawMapCell(k, x, y, TEXT);
        uint16_t codes[12];
        conv::program(k, codes);
        convOut[k][y][x] = askBoard(codes, bits);
        Serial.printf("!G convq %d %d %d\n", convCursor, k, convOut[k][y][x]);
        drawMapCell(k, x, y, mapColour(k, x, y));
        drawDemoStatus();
        if (++convKernel == conv::KERNELS) {
            convKernel = 0;
            convCursor++;
        }
        return;
    }
    convDone();
}

void enterConv() {
    mode = MODE_PIXELS;                 // the ink runs the full square
    convRunning = convMaps = false;
    drawConvPaper();
    demoProgram = "4 kernels";
    drawDemoPanel();
    drawInfo("CONV", "3x3 kernels");
    drawNine("PATCH", 0);
    banner("draw anything, then GO", TEXT);
    Serial.println("conv: four 3x3 kernels over a 12 x 12 drawing, each "
                   "output pixel a question");
}

void convPress(int b) {
    if (b == BTN_CLR) {
        convRunning = convMaps = false;
        Serial.print("!G convclear\n");
        drawConvPaper();
        drawButton(BTN_GO, PANEL);
        restRelays();
        banner("draw anything, then GO", TEXT);
    } else if (b == BTN_GO && convRunning) {
        convRunning = false;
        restRelays();
        drawButton(BTN_GO, PANEL);
        banner("stopped - GO runs it again", TEXT);
    } else if (b == BTN_GO) {
        convStart();
    }
}

void convTouch(int x, int y) {
    if (!convMaps && y < drawBottom()) strokeTo(x, y);
}

// ------------------------------------------------------------------------
// LEARN: the perceptron rule, on the board (learn.h)
// ------------------------------------------------------------------------

constexpr int LGRID = 60;                                    // the pattern
constexpr int VERDICT_X = 3 * LGRID + 6, VERDICT_W = DRAW - VERDICT_X - 2;
constexpr int TEACH_Y = 3 * LGRID + 4, TEACH_H = DRAW - 24 - TEACH_Y;  // 184, 32
constexpr int CURVE = 24, BLOCK = 20;   // the curve: mistakes per 20 examples
constexpr int LEARNED = 40;             // right in a row, and right on all 512
constexpr uint32_t LEARN_TICK_MS = 60;  // AI: the board takes ~40 ms more

learn::Perceptron brain;
uint16_t learnBits = 0;
int learnConcept = 0;
bool learnRunning = false;
long learnSeen = 0, learnWrong = 0;
int learnStreak = 0;
uint8_t curve[CURVE];
int curveLen = 0, blockSeen = 0, blockWrong = 0;
uint32_t learnAt = 0;

void drawLearnSquare(int i) {
    int x = (i % 3) * LGRID, y = (i / 3) * LGRID;
    tft.fillRect(x + 2, y + 2, LGRID - 4, LGRID - 4,
                 (learnBits >> i) & 1 ? CYAN : PANEL);
}

void drawLearnGrid() {
    for (int i = 0; i < 9; i++) drawLearnSquare(i);
}

// Beside the pattern: what the teacher wants (? until you say), what the
// board said, and whether the weights moved.
void drawVerdict(int want, int said, bool moved) {
    auto box = [](int row, const char *title, const char *text, uint16_t fill) {
        int y = row * LGRID;
        tft.fillRect(VERDICT_X, y + 2, VERDICT_W, LGRID - 4, fill);
        tft.setTextDatum(MC_DATUM);
        tft.setTextColor(fill == PANEL ? TEXT : BG, fill);
        tft.drawString(title, VERDICT_X + VERDICT_W / 2, y + 14, 1);
        tft.drawString(text, VERDICT_X + VERDICT_W / 2, y + 36, 2);
    };
    box(0, "WANT", want < 0 ? "?" : want ? "YES" : "NO",
        want < 0 ? PANEL : want ? GREEN : RED);
    box(1, "BOARD", said < 0 ? "-" : said ? "YES" : "NO",
        said < 0 ? PANEL : said ? GREEN : RED);
    box(2, "WEIGHTS", moved ? (want ? "+16" : "-16") : "kept",
        moved ? AMBER : PANEL);
}

// Under the pattern: YOU get NO and YES to teach with; AI draws the
// learning curve, the mistakes in each block of BLOCK examples.
void drawTeach() {
    tft.fillRect(0, TEACH_Y, DRAW, TEACH_H, BG);
    tft.setTextDatum(MC_DATUM);
    if (!aiPlays) {
        tft.fillRoundRect(2, TEACH_Y, DRAW / 2 - 6, TEACH_H, 6, RED);
        tft.fillRoundRect(DRAW / 2 + 4, TEACH_Y, DRAW / 2 - 6, TEACH_H, 6, GREEN);
        tft.setTextColor(BG, RED);
        tft.drawString("NO", DRAW / 4, TEACH_Y + TEACH_H / 2, 4);
        tft.setTextColor(BG, GREEN);
        tft.drawString("YES", 3 * DRAW / 4, TEACH_Y + TEACH_H / 2, 4);
        return;
    }
    for (int i = 0; i < curveLen; i++) {
        int h = max(curve[i] * TEACH_H / BLOCK, 2);
        tft.fillRect(i * 10 + 1, TEACH_Y + TEACH_H - h, 8, h,
                     curve[i] ? RED : GREEN);
    }
}

// The nine weights in 16-step units, green above 0 and red below.
void drawWeights() {
    tft.fillRect(DRAW, INPUTS_Y, 80, QUESTIONS_Y - INPUTS_Y - 1, BG);
    nineShown = "";
    tft.setTextDatum(ML_DATUM);
    tft.setTextColor(TEXT, BG);
    tft.drawString("WEIGHTS", DRAW + 3, INPUTS_Y + 6, 1);
    tft.setTextDatum(MC_DATUM);
    for (int i = 0; i < 9; i++) {
        int w = brain.w[i] / learn::STEP;
        uint16_t fill = w > 0 ? GREEN : w < 0 ? RED : PANEL;
        int x = INPUTS_X + (i % 3) * CHIP_PITCH;
        int y = INPUTS_Y + 16 + (i / 3) * CHIP_PITCH;
        tft.fillRect(x, y, CHIP_PITCH - 2, 12, fill);
        tft.setTextColor(fill == PANEL ? TEXT : BG, fill);
        tft.drawString(String(w), x + (CHIP_PITCH - 2) / 2, y + 6, 1);
    }
}

// How many examples, and how many of the 512 patterns the weights now get
// right for the concept (by the model; YOU teach no concept).
void drawLearnInfo() {
    drawInfo(String("SEEN ") + learnSeen,
             aiPlays ? String(learn::score(brain, learnConcept)) + "/512 right"
                     : String(learnWrong) + " mistakes");
}

// One example: the pattern on the relays, the board's answer, and the
// learning rule if the answer was wrong.
// !G learn concept ai seen wrong streak bits want said moved bias w0..w8
// (want -1: asked, not taught).
void streamLearn(int want, int said, bool moved) {
    Serial.printf("!G learn %d %d %ld %ld %d %u %d %d %d %d", learnConcept, aiPlays, learnSeen,
                  learnWrong, learnStreak, learnBits, want, said, moved, brain.bias);
    for (int i = 0; i < 9; i++) Serial.printf(" %d", brain.w[i]);
    Serial.print('\n');
}

void learnExample(bool want) {
    uint16_t codes[12];
    brain.codes(codes);
    bool said = askBoard(codes, learnBits);
    bool moved = brain.update(learnBits, said, want);
    learnSeen++;
    learnWrong += moved;
    learnStreak = moved ? 0 : learnStreak + 1;
    blockWrong += moved;
    if (++blockSeen == BLOCK) {
        if (curveLen == CURVE) memmove(curve, curve + 1, --curveLen);
        curve[curveLen++] = uint8_t(blockWrong);
        blockSeen = blockWrong = 0;
        if (aiPlays) drawTeach();
    }
    drawVerdict(want, said, moved);
    streamLearn(want, said, moved);
    if (moved) {
        drawWeights();
        demoProgram = String("bias ") + brain.bias;
    }
    drawLearnInfo();
    drawDemoStatus();
    Serial.print("learn: ");
    printBits(learnBits);
    Serial.printf(" want %d board %d%s\n", want, said, moved ? ", weights moved" : "");
}

// YOU: the board's answer for the pattern as it stands, nothing learned.
void learnAsk() {
    uint16_t codes[12];
    brain.codes(codes);
    bool said = askBoard(codes, learnBits);
    drawVerdict(-1, said, false);
    streamLearn(-1, said, false);
    restRelays();
    drawDemoStatus();
}

// AI: a random pattern, the concept's answer, and the rule. Learned once
// the board has been right LEARNED times running and the weights are right
// on every pattern - a run alone can miss the rare ones.
void learnTick() {
    if (millis() - learnAt < LEARN_TICK_MS) return;
    learnAt = millis();
    learnBits = esp_random() & 0x1FF;
    drawLearnGrid();
    learnExample(learn::teach(learnConcept, learnBits));
    const char *name = learn::CONCEPT_NAMES[learnConcept];
    if (learnStreak < LEARNED || learn::score(brain, learnConcept) < 512) {
        banner(String(name) + ": " + learnStreak + " right in a row", AMBER);
        return;
    }
    learnRunning = false;
    restRelays();
    drawButton(BTN_GO, PANEL);
    banner(String("learned ") + name + " in " + learnSeen + " examples", GREEN);
    Serial.printf("learn: %s learned in %ld examples, %ld mistakes\n", name,
                  learnSeen, learnWrong);
}

void learnReset() {
    brain.reset();
    learnRunning = false;
    learnSeen = learnWrong = 0;
    learnStreak = curveLen = blockSeen = blockWrong = 0;
    demoProgram = String("bias ") + brain.bias;
    streamLearn(-1, -1, false);
}

// The hint for each concept, and for YOU.
void learnBanner() {
    static const char *const HINT[learn::CONCEPTS] = {
        "TOP: anything in the top row", "LEFT: more left than right",
        "MID: two of the middle row", "ODD: odd count - it cannot"};
    if (aiPlays) banner(HINT[learnConcept], TEXT);
    else banner("tap squares, then YES or NO", TEXT);
}

void drawLearnScreen() {
    tft.fillRect(0, 0, DRAW, DRAW - 22, BG);
    drawLearnGrid();
    drawVerdict(-1, -1, false);
    drawTeach();
    drawDemoPanel();
    drawLearnInfo();
    drawWeights();
}

void enterLearn() {
    learnReset();
    drawLearnScreen();
    learnBanner();
    Serial.println("learn: every weight 0 - the board learns by the "
                   "perceptron rule");
}

void learnPress(int b) {
    switch (b) {
    case BTN_CLR:
        learnReset();
        restRelays();
        drawLearnScreen();
        banner("every weight 0 - it knows nothing", TEXT);
        break;
    case BTN_GO:
        if (!aiPlays) {
            learnAsk();
            break;
        }
        learnRunning = !learnRunning;
        learnStreak = 0;
        if (!learnRunning) {
            restRelays();
            learnBanner();
        }
        drawButton(BTN_GO, learnRunning ? AMBER : PANEL);
        break;
    case BTN_PLAYER:
        aiPlays = !aiPlays;
        learnRunning = false;
        restRelays();
        drawButton(BTN_PLAYER, PANEL);
        drawButton(BTN_GO, PANEL);
        drawVerdict(-1, -1, false);
        drawTeach();
        drawLearnInfo();
        learnBanner();
        break;
    case BTN_PROFILE:
        learnConcept = (learnConcept + 1) % learn::CONCEPTS;
        drawLearnInfo();
        learnStreak = 0;
        drawButton(BTN_PROFILE, PANEL);
        learnBanner();
        break;
    }
}

// A tap on a square flips it, and the board answers for the new pattern;
// YOU then teach with NO or YES.
void learnTouch(int x, int y, bool fresh) {
    if (!fresh || learnRunning) return;
    if (x < 3 * LGRID && y < 3 * LGRID) {
        int i = (y / LGRID) * 3 + x / LGRID;
        learnBits ^= uint16_t(1u << i);
        drawLearnSquare(i);
        learnAsk();
    } else if (!aiPlays && y >= TEACH_Y && y < TEACH_Y + TEACH_H) {
        bool yes = x >= DRAW / 2;
        learnExample(yes);
        banner(String("taught ") + (yes ? "YES" : "NO") + " - " + learnWrong +
                   " mistakes so far", TEXT);
    }
}

// ------------------------------------------------------------------------
// XOR: one neuron, three times, as two layers (xornet.h)
// ------------------------------------------------------------------------

constexpr int NODE_R = 21;
constexpr int TABLE_Y = 182, TABLE_H = 32;   // the truth table, to y 214
constexpr uint32_t XOR_DWELL_MS = 300;       // each answer stays up this long

struct Spot {
    int x, y;
};
const Spot IN_AT[2] = {{30, 48}, {30, 138}};
const Spot NODE_AT[xornet::NODES] = {{118, 48}, {118, 138}, {204, 93}};

bool xorIn[2] = {false, false};
bool twoLayer = true;
bool xorFired[xornet::NODES] = {};
int xorTable[4] = {-1, -1, -1, -1};     // OUT for each row (A B), -1 not run

void drawXorInput(int a) {
    Spot s = IN_AT[a];
    uint16_t fill = xorIn[a] ? CYAN : PANEL;
    tft.fillCircle(s.x, s.y, NODE_R, fill);
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(xorIn[a] ? BG : TEXT, fill);
    tft.drawString(String(a ? "B=" : "A=") + int(xorIn[a]), s.x, s.y, 2);
}

// A neuron: green when it fired, ringed while the board is asked. On one
// layer only OUT is used, and holds OR.
void drawXorNode(int n, uint16_t ring) {
    Spot s = NODE_AT[n];
    bool used = twoLayer || n == xornet::OUT;
    uint16_t fill = !used ? BG : xorFired[n] ? GREEN : PANEL;
    tft.fillCircle(s.x, s.y, NODE_R, fill);
    tft.drawCircle(s.x, s.y, NODE_R, ring ? ring : used ? GRID : PANEL);
    if (ring) tft.drawCircle(s.x, s.y, NODE_R - 1, ring);
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(!used ? PANEL : xorFired[n] ? BG : TEXT, fill);
    tft.drawString(twoLayer ? xornet::NODE_NAMES[n] : "OR", s.x, s.y, 2);
}

void drawXorNet() {
    tft.fillRect(0, 0, DRAW, TABLE_Y - 2, BG);
    auto edge = [](Spot a, Spot b, uint16_t colour) {
        tft.drawWideLine(a.x, a.y, b.x, b.y, 3, colour, BG);
    };
    using xornet::H1;
    using xornet::H2;
    using xornet::OUT;
    if (twoLayer) {
        for (int a = 0; a < 2; a++) {
            edge(IN_AT[a], NODE_AT[H1], GREEN);
            edge(IN_AT[a], NODE_AT[H2], GREEN);
        }
        edge(NODE_AT[H1], NODE_AT[OUT], GREEN);
        edge(NODE_AT[H2], NODE_AT[OUT], RED);
    } else {
        for (int a = 0; a < 2; a++) edge(IN_AT[a], NODE_AT[OUT], GREEN);
    }
    for (int a = 0; a < 2; a++) drawXorInput(a);
    for (int n = 0; n < xornet::NODES; n++) drawXorNode(n, 0);
}

// The four rows: A and B, what XOR wants, what the board said.
void drawXorTable() {
    tft.fillRect(0, TABLE_Y, DRAW, TABLE_H, BG);
    tft.setTextDatum(MC_DATUM);
    for (int r = 0; r < 4; r++) {
        int a = r >> 1, b = r & 1, want = a ^ b;
        int x = r * 60 + 2;
        uint16_t fill = xorTable[r] < 0 ? PANEL : xorTable[r] == want ? GREEN : RED;
        tft.fillRoundRect(x, TABLE_Y, 56, TABLE_H, 4, fill);
        tft.setTextColor(fill == PANEL ? TEXT : BG, fill);
        tft.drawString(String(a) + " " + b + " -> " + want, x + 28, TABLE_Y + 9, 1);
        tft.drawString(xorTable[r] < 0 ? String("-") : String("got ") + xorTable[r],
                       x + 28, TABLE_Y + 23, 1);
    }
}

int xorRight() {
    int right = 0;
    for (int r = 0; r < 4; r++) right += xorTable[r] == ((r >> 1) ^ (r & 1));
    return right;
}

void drawXorInfo() {
    drawInfo(twoLayer ? "2 LAYERS" : "1 NEURON", String(xorRight()) + "/4 rows right");
}

// One neuron of the network: its program onto the pots, its inputs onto the
// relays, and the answer held up long enough to follow.
bool xorAsk(int node, uint16_t bits) {
    int shown = twoLayer ? node : int(xornet::OUT);
    drawXorNode(shown, AMBER);
    drawNine(String("INTO ") + (twoLayer ? xornet::NODE_NAMES[node] : "OR"), bits);
    demoProgram = String(twoLayer ? xornet::NODE_NAMES[node] : "OR") + " on pots";
    uint16_t codes[12];
    xornet::program(node, codes);
    xorFired[shown] = askBoard(codes, bits);
    Serial.printf("!G xor %d %d %d %d %d\n", xorIn[0], xorIn[1], twoLayer, shown, xorFired[shown]);
    drawXorNode(shown, 0);
    drawDemoStatus();
    delay(XOR_DWELL_MS);
    return xorFired[shown];
}

// The network for the inputs as they are set, layer by layer.
void xorRun() {
    for (int n = 0; n < xornet::NODES; n++) {
        xorFired[n] = false;
        drawXorNode(n, 0);
    }
    bool fired[xornet::NODES];
    bool out = xornet::run(xorIn[0], xorIn[1], twoLayer, xorAsk, fired);
    restRelays();
    bool want = xorIn[0] != xorIn[1];
    xorTable[xorIn[0] * 2 + xorIn[1]] = out;
    Serial.printf("!G xortable %d %d\n", xorIn[0] * 2 + xorIn[1], out);
    drawXorTable();
    drawXorInfo();
    banner(String(int(xorIn[0])) + " XOR " + int(xorIn[1]) + " = " + int(want) +
               ", board says " + int(out),
           out == want ? GREEN : RED);
}

// GO: the whole truth table, row by row.
void xorTruthTable() {
    for (int r = 0; r < 4; r++) {
        xorIn[0] = r >> 1;
        xorIn[1] = r & 1;
        drawXorInput(0);
        drawXorInput(1);
        xorRun();
    }
    int right = xorRight();
    Serial.printf("xor: %s, %d/4 rows right\n", twoLayer ? "two layers" : "one neuron",
                  right);
    if (twoLayer)
        banner(String(right) + "/4: XOR from one neuron, run 3 times",
               right == 4 ? GREEN : RED);
    else
        banner(String(right) + "/4: no single line splits XOR", AMBER);
}

void xorClear() {
    Serial.printf("!G xorclear %d\n", twoLayer);
    xorIn[0] = xorIn[1] = false;
    for (int r = 0; r < 4; r++) xorTable[r] = -1;
    for (int n = 0; n < xornet::NODES; n++) xorFired[n] = false;
    drawXorNet();
    drawXorTable();
}

void xorBanner() {
    banner(twoLayer ? "OR and AND, then OUT: tap A, B or GO"
                    : "one neuron: OR is its best - GO",
           TEXT);
}

void enterXor() {
    tft.fillRect(0, 0, DRAW, DRAW, BG);
    xorClear();
    demoProgram = "-";
    drawDemoPanel();
    drawXorInfo();
    drawNine("INPUTS", 0);
    xorBanner();
    Serial.println("xor: two layers of the one neuron, against one");
}

void xorPress(int b) {
    switch (b) {
    case BTN_CLR:
        xorClear();
        drawXorInfo();
        restRelays();
        xorBanner();
        break;
    case BTN_GO:
        xorTruthTable();
        break;
    case BTN_PROFILE:
        twoLayer = !twoLayer;
        xorClear();
        drawXorInfo();
        drawButton(BTN_PROFILE, PANEL);
        restRelays();
        xorBanner();
        break;
    }
}

// A tap on A or B flips it, and the network runs.
void xorTouch(int x, int y, bool fresh) {
    if (!fresh) return;
    for (int a = 0; a < 2; a++) {
        int dx = x - IN_AT[a].x, dy = y - IN_AT[a].y;
        if (dx * dx + dy * dy > (NODE_R + 10) * (NODE_R + 10)) continue;
        xorIn[a] = !xorIn[a];
        drawXorInput(a);
        xorRun();
        return;
    }
}

// ------------------------------------------------------------------------
// TTT: noughts and crosses against the board (tictactoe.h)
// ------------------------------------------------------------------------

constexpr int TCELL = 72, TTT_X = (DRAW - 3 * TCELL) / 2;   // to y 216
constexpr uint32_t TTT_DWELL_MS = 150;  // each question stays up this long

ttt::Game tgame;
bool youFirst = true;
int tttWins = 0, tttDraws = 0, tttLosses = 0;

// Square s as played, ringed in `ring` while the board compares it.
void drawMark(int s, uint16_t ring = 0) {
    int x = TTT_X + (s % 3) * TCELL, y = (s / 3) * TCELL;
    int cx = x + TCELL / 2, cy = y + TCELL / 2;
    tft.fillRect(x + 3, y + 3, TCELL - 5, TCELL - 5, BG);
    if (tgame.cell[s] == ttt::X) {
        tft.drawWideLine(cx - 20, cy - 20, cx + 20, cy + 20, 7, CYAN, BG);
        tft.drawWideLine(cx + 20, cy - 20, cx - 20, cy + 20, 7, CYAN, BG);
    } else if (tgame.cell[s] == ttt::O) {
        tft.fillCircle(cx, cy, 23, AMBER);
        tft.fillCircle(cx, cy, 16, BG);
    }
    if (ring) {
        tft.drawRect(x + 4, y + 4, TCELL - 7, TCELL - 7, ring);
        tft.drawRect(x + 5, y + 5, TCELL - 9, TCELL - 9, ring);
    }
}

void drawTttBoard() {
    tft.fillRect(0, 0, DRAW, DRAW - 22, BG);
    for (int k = 1; k < 3; k++) {
        tft.fillRect(TTT_X + k * TCELL - 1, 2, 3, 3 * TCELL - 4, GRID);
        tft.fillRect(TTT_X + 2, k * TCELL - 1, 3 * TCELL - 4, 3, GRID);
    }
    for (int s = 0; s < 9; s++) drawMark(s);
}

// "Does a beat b?" as the relays hold it: a's four facts, then b's.
void drawTttInputs(uint16_t bits) {
    static const char *const LETTER[ttt::FACTS] = {"W", "B", "C", "K"};
    constexpr int X0 = DRAW + 20, PITCH = 14;
    tft.fillRect(DRAW, INPUTS_Y, 80, QUESTIONS_Y - INPUTS_Y - 1, BG);
    nineShown = "";
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(TEXT, BG);
    for (int f = 0; f < ttt::FACTS; f++)
        tft.drawString(LETTER[f], X0 + f * PITCH + 6, INPUTS_Y + 6, 1);
    for (int row = 0; row < 2; row++) {
        int y = INPUTS_Y + 16 + row * 18;
        uint16_t on = row ? CYAN : AMBER;
        tft.setTextColor(on, BG);
        tft.drawString(row ? "b" : "a", DRAW + 8, y + 6, 1);
        for (int f = 0; f < ttt::FACTS; f++)
            tft.fillRect(X0 + f * PITCH, y, PITCH - 2, 12,
                         (bits >> (row * ttt::FACTS + f)) & 1 ? on : PANEL);
    }
}

void drawTttInfo() {
    drawInfo(String("YOU ") + tttWins + " AI " + tttLosses,
             String("draws ") + tttDraws + (youFirst ? ", you 1st" : ", AI 1st"));
}

// The board's move: a knockout over the empty squares, the square holding
// ringed amber and its challenger cyan while the board answers.
// !G ttt c0..c8 winner line wins draws losses a b: the board, and the two
// squares being compared (-1 -1 between questions).
void streamTtt(int a, int b) {
    Serial.print("!G ttt");
    for (int i = 0; i < 9; i++) Serial.printf(" %d", tgame.cell[i]);
    Serial.printf(" %d %d %d %d %d %d %d\n", tgame.winner, tgame.line, tttWins, tttDraws,
                  tttLosses, a, b);
}

void neuronMove() {
    banner("the neuron is choosing ...", AMBER);
    uint16_t codes[12];
    ttt::program(codes);
    int s = ttt::choose(tgame, int(esp_random() % 9), [&](int a, int b) {
        drawMark(a, AMBER);
        drawMark(b, CYAN);
        uint16_t bits = ttt::pairInputs(tgame, a, b);
        drawTttInputs(bits);
        streamTtt(a, b);
        bool yes = askBoard(codes, bits);
        drawDemoStatus();
        delay(TTT_DWELL_MS);
        drawMark(a);
        drawMark(b);
        return yes;
    });
    restRelays();
    if (s < 0) return;
    ttt::play(tgame, s, ttt::O);
    drawMark(s);
    streamTtt(-1, -1);
    Serial.printf("ttt: the neuron plays square %d\n", s);
}

// If the game has ended: the line through it, the score, and who won.
bool tttOver() {
    if (tgame.winner == ttt::EMPTY) return false;
    if (tgame.line >= 0) {
        const uint8_t *l = ttt::LINES[tgame.line];
        auto cx = [](int s) { return TTT_X + (s % 3) * TCELL + TCELL / 2; };
        auto cy = [](int s) { return (s / 3) * TCELL + TCELL / 2; };
        tft.drawWideLine(cx(l[0]), cy(l[0]), cx(l[2]), cy(l[2]), 5,
                         tgame.winner == ttt::X ? GREEN : RED, BG);
    }
    if (tgame.winner == ttt::X) {
        tttWins++;
        banner("you win - it cannot see a fork", GREEN);
    } else if (tgame.winner == ttt::O) {
        tttLosses++;
        banner("the neuron wins - NEW to play again", RED);
    } else {
        tttDraws++;
        banner("a draw - NEW to play again", AMBER);
    }
    drawTttInfo();
    restRelays();
    streamTtt(-1, -1);
    Serial.printf("ttt: you %d, the neuron %d, draws %d\n", tttWins, tttLosses,
                  tttDraws);
    return true;
}

void newTttGame() {
    ttt::reset(tgame);
    drawTttBoard();
    streamTtt(-1, -1);
    if (!youFirst) neuronMove();
    banner("your move - you are X", TEXT);
}

void enterTtt() {
    demoProgram = "a beats b?";
    drawDemoPanel();
    drawTttInfo();
    drawTttInputs(0);
    newTttGame();
    Serial.println("ttt: you are X, the board plays O");
}

void tttPress(int b) {
    switch (b) {
    case BTN_CLR:
        tttWins = tttDraws = tttLosses = 0;
        drawTttInfo();
        newTttGame();
        break;
    case BTN_GO:
        newTttGame();
        break;
    case BTN_PLAYER:
        youFirst = !youFirst;
        drawButton(BTN_PLAYER, PANEL);
        drawTttInfo();
        banner(youFirst ? "you go first next game" : "the neuron goes first next game",
               TEXT);
        break;
    }
}

// Your move: a tap on an empty square, then the board's.
void tttTouch(int x, int y, bool fresh) {
    if (!fresh || tgame.winner != ttt::EMPTY || x < TTT_X) return;
    int cx = (x - TTT_X) / TCELL, cy = y / TCELL;
    if (cx > 2 || cy > 2) return;
    int s = cy * 3 + cx;
    if (tgame.cell[s] != ttt::EMPTY) return;
    ttt::play(tgame, s, ttt::X);
    drawMark(s);
    streamTtt(-1, -1);
    if (tttOver()) return;
    neuronMove();
    if (tttOver()) return;
    banner("your move", TEXT);
}

// ------------------------------------------------------------------------
// FOUR: four in a row against the board (four.h)
// ------------------------------------------------------------------------

constexpr int FCELL = 32, FOUR_X = (DRAW - four::COLS * FCELL) / 2, FOUR_Y = 4;   // to y 196
constexpr uint32_t FOUR_DWELL_MS = 150; // each question stays up this long
const uint16_t YOURS = TFT_YELLOW;

four::Game fgame;
bool fourYouFirst = true;
int fourWins = 0, fourDraws = 0, fourLosses = 0;

void drawFourCell(int i) {
    int x = FOUR_X + (i % four::COLS) * FCELL, y = FOUR_Y + (i / four::COLS) * FCELL;
    uint8_t mark = fgame.cell[i];
    tft.fillCircle(x + FCELL / 2, y + FCELL / 2, 13,
                   mark == four::X ? YOURS : mark == four::O ? RED : 0x0841);
}

// Column c framed in `colour` (BG takes the frame away).
void frameFourColumn(int c, uint16_t colour) {
    int x = FOUR_X + c * FCELL;
    tft.drawRect(x, FOUR_Y, FCELL, four::ROWS * FCELL, colour);
    tft.drawRect(x + 1, FOUR_Y + 1, FCELL - 2, four::ROWS * FCELL - 2, colour);
}

void drawFourBoard() {
    tft.fillRect(0, 0, DRAW, DRAW - 22, BG);
    tft.fillRect(FOUR_X - 2, FOUR_Y - 2, four::COLS * FCELL + 4, four::ROWS * FCELL + 4, 0x10A2);
    for (int i = 0; i < four::CELLS; i++) drawFourCell(i);
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(TEXT, BG);
    for (int c = 0; c < four::COLS; c++)
        tft.drawString(String(c + 1), FOUR_X + c * FCELL + FCELL / 2, FOUR_Y + four::ROWS * FCELL + 9, 1);
}

// "Does a beat b?" as the relays hold it: a's four facts and the middle,
// then b's facts.
void drawFourInputs(uint16_t bits) {
    static const char *const LETTER[5] = {"W", "B", "S", "3", "M"};
    constexpr int X0 = DRAW + 16, PITCH = 12;
    tft.fillRect(DRAW, INPUTS_Y, 80, QUESTIONS_Y - INPUTS_Y - 1, BG);
    nineShown = "";
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(TEXT, BG);
    for (int f = 0; f < 5; f++) tft.drawString(LETTER[f], X0 + f * PITCH + 5, INPUTS_Y + 6, 1);
    for (int row = 0; row < 2; row++) {
        int y = INPUTS_Y + 16 + row * 18;
        uint16_t on = row ? CYAN : AMBER;
        tft.setTextColor(on, BG);
        tft.drawString(row ? "b" : "a", DRAW + 7, y + 6, 1);
        for (int f = 0; f < four::FACTS; f++)
            tft.fillRect(X0 + f * PITCH, y, PITCH - 2, 12,
                         (bits >> (row * four::FACTS + f)) & 1 ? on : PANEL);
    }
    tft.fillRect(X0 + 4 * PITCH, INPUTS_Y + 16, PITCH - 2, 12,
                 (bits >> four::MIDDLE_BIT) & 1 ? AMBER : PANEL);
}

void drawFourInfo() {
    drawInfo(String("YOU ") + fourWins + " AI " + fourLosses,
             String("draws ") + fourDraws + (fourYouFirst ? ", you 1st" : ", AI 1st"));
}

// !G four cells(42) winner wins draws losses a b l0 l1 l2 l3: the board,
// the two columns being compared (-1 -1 between questions), the win.
void streamFour(int a, int b) {
    Serial.print("!G four ");
    for (int i = 0; i < four::CELLS; i++) Serial.print(char('0' + fgame.cell[i]));
    Serial.printf(" %d %d %d %d %d %d %d %d %d %d\n", fgame.winner, fourWins, fourDraws, fourLosses, a,
                  b, fgame.line[0], fgame.line[1], fgame.line[2], fgame.line[3]);
}

// The board's move: a knockout over the open columns, the column holding
// framed amber and its challenger cyan while the board answers.
void neuronFourMove() {
    banner("the neuron is choosing ...", AMBER);
    uint16_t codes[12];
    four::program(codes);
    int c = four::choose(fgame, int(esp_random() % four::COLS), [&](int a, int b) {
        frameFourColumn(a, AMBER);
        frameFourColumn(b, CYAN);
        uint16_t bits = four::pairInputs(fgame, a, b);
        drawFourInputs(bits);
        streamFour(a, b);
        bool yes = askBoard(codes, bits);
        drawDemoStatus();
        delay(FOUR_DWELL_MS);
        frameFourColumn(a, 0x10A2);
        frameFourColumn(b, 0x10A2);
        return yes;
    });
    restRelays();
    if (c < 0) return;
    drawFourCell(four::play(fgame, c, four::O));
    streamFour(-1, -1);
    Serial.printf("four: the neuron drops in column %d\n", c + 1);
}

// If the game has ended: the four through it, the score, and who won.
bool fourOver() {
    if (fgame.winner == four::EMPTY) return false;
    if (fgame.line[0] >= 0) {
        auto cx = [](int i) { return FOUR_X + (i % four::COLS) * FCELL + FCELL / 2; };
        auto cy = [](int i) { return FOUR_Y + (i / four::COLS) * FCELL + FCELL / 2; };
        tft.drawWideLine(cx(fgame.line[0]), cy(fgame.line[0]), cx(fgame.line[3]), cy(fgame.line[3]), 5,
                         fgame.winner == four::X ? GREEN : CYAN, BG);
    }
    if (fgame.winner == four::X) {
        fourWins++;
        banner("you win - it only looks one move ahead", GREEN);
    } else if (fgame.winner == four::O) {
        fourLosses++;
        banner("the neuron wins - NEW to play again", RED);
    } else {
        fourDraws++;
        banner("a draw - NEW to play again", AMBER);
    }
    drawFourInfo();
    restRelays();
    streamFour(-1, -1);
    Serial.printf("four: you %d, the neuron %d, draws %d\n", fourWins, fourLosses, fourDraws);
    return true;
}

void newFourGame() {
    four::reset(fgame);
    drawFourBoard();
    streamFour(-1, -1);
    if (!fourYouFirst) neuronFourMove();
    banner("your move - you are yellow", TEXT);
}

void enterFour() {
    demoProgram = "a beats b?";
    drawDemoPanel();
    drawFourInfo();
    drawFourInputs(0);
    newFourGame();
    Serial.println("four: you are yellow (X), the board plays red (O); keys 0-6 drop a disc");
}

// Your disc in column c, then the board's.
void fourDrop(int c) {
    if (fgame.winner != four::EMPTY || four::landing(fgame, c) < 0) return;
    drawFourCell(four::play(fgame, c, four::X));
    streamFour(-1, -1);
    if (fourOver()) return;
    neuronFourMove();
    if (fourOver()) return;
    banner("your move", TEXT);
}

void fourPress(int b) {
    if (b < four::COLS) {               // 0-6 from the serial line, or the page
        fourDrop(b);
        return;
    }
    switch (b) {
    case BTN_CLR:
        fourWins = fourDraws = fourLosses = 0;
        drawFourInfo();
        newFourGame();
        break;
    case BTN_GO:
        newFourGame();
        break;
    case BTN_PLAYER:
        fourYouFirst = !fourYouFirst;
        drawButton(BTN_PLAYER, PANEL);
        drawFourInfo();
        banner(fourYouFirst ? "you go first next game" : "the neuron goes first next game", TEXT);
        break;
    }
}

void fourTouch(int x, int y, bool fresh) {
    if (!fresh || x < FOUR_X || y > FOUR_Y + four::ROWS * FCELL + 16) return;
    int c = (x - FOUR_X) / FCELL;
    if (c < four::COLS) fourDrop(c);
}

// ------------------------------------------------------------------------
// MAZE: a maze the board floods, cell by cell (maze.h)
// ------------------------------------------------------------------------

constexpr int MCELL = 14, MAZE_X = (DRAW - maze::N * MCELL) / 2, MAZE_Y = 3;   // to y 213
constexpr uint32_t MAZE_GEN_MS = 150;   // a pause between generations

maze::Maze mz;
uint8_t mazeNext[maze::CELLS];          // the generation being decided
int mazeKind = 0, mazeCursor = 0, mazeAsking = -1, mazeQuestions = 0;
bool mazeRunning = false, mazeSolved = false;
uint32_t mazeGenAt = 0;

// A cell: a wall, the wave's colour by its generation, the path, or waiting.
void drawMazeCell(int i, uint16_t fill = 0) {
    int x = MAZE_X + (i % maze::N) * MCELL, y = MAZE_Y + (i / maze::N) * MCELL;
    uint16_t c = fill;
    if (!c) {
        uint8_t d = mz.dist[i];
        if (mz.wall[i]) c = GRID;
        else if (d != maze::FAR) {
            int k = d > 60 ? 60 : d;     // cyan to violet, by distance
            c = tft.color565(40 + 2 * k, 200 - 2 * k, 255);
        } else if (mazeNext[i]) c = 0x2A69;
        else c = BG;
    }
    tft.fillRect(x, y, MCELL - 1, MCELL - 1, c);
    if (i == maze::START || i == maze::GOAL)
        tft.drawRect(x + 2, y + 2, MCELL - 5, MCELL - 5, i == maze::START ? GREEN : RED);
}

void drawMaze() {
    tft.fillRect(0, 0, DRAW, DRAW - 22, BG);
    for (int i = 0; i < maze::CELLS; i++) drawMazeCell(i);
}

void drawMazeInfo() {
    drawInfo(String("GEN ") + mz.gen, String(maze::reachedCount(mz)) + " in, " + mazeQuestions + " q");
}

// !G maze kind running gen walls(225): carved, edited or started.
void streamMaze() {
    Serial.printf("!G maze %d %d %d", mazeKind, mazeRunning, mz.gen);
    streamCells(mz.wall, maze::CELLS);
    Serial.print('\n');
}

// Back to the start of the wave, nothing asked.
void mazeRestart() {
    maze::restart(mz);
    memset(mazeNext, 0, sizeof mazeNext);
    mazeCursor = mazeQuestions = 0;
    mazeAsking = -1;
    mazeSolved = false;
    drawMaze();
    drawMazeInfo();
}

void mazeCarve() {
    maze::carve(mz, mazeKind, esp_random());
    mazeRunning = false;
    mazeRestart();
    streamMaze();
}

void mazeStop(bool stuck) {
    mazeRunning = false;
    if (mazeAsking >= 0) drawMazeCell(mazeAsking);
    mazeAsking = -1;
    restRelays();
    drawButton(BTN_GO, PANEL);
    Serial.printf("!G mazestop %d\n", stuck);
}

// The generation, all at once: the cells the board said yes to.
void mazeCommit(int g) {
    int grew = 0;
    for (int i = 0; i < maze::CELLS; i++)
        if (mazeNext[i]) {
            mz.dist[i] = uint8_t(g);
            mazeNext[i] = 0;
            drawMazeCell(i);
            grew++;
        }
    mz.gen = g;
    mazeCursor = 0;
    mazeGenAt = millis();
    Serial.printf("!G mazegen %d\n", g);
    drawMazeInfo();
    if (mz.dist[maze::GOAL] != maze::FAR) {
        static int path[maze::CELLS];
        int n = maze::trace(mz, path);
        Serial.printf("!G mazepath %d", n);
        for (int k = 0; k < n; k++) {
            Serial.printf(" %d", path[k]);
            drawMazeCell(path[k], TFT_YELLOW);
        }
        Serial.print('\n');
        mazeSolved = true;
        mazeStop(false);
        banner(String("goal at gen ") + g + ": " + (n - 1) + " steps", GREEN);
        Serial.printf("maze: the goal at generation %d, a path of %d steps, %d questions; board agreed "
                      "with the model on %ld/%ld\n", g, n - 1, mazeQuestions, onBoard.agreed, onBoard.asked);
        return;
    }
    if (!grew) {
        mazeStop(true);
        banner(String("no way through: stopped at gen ") + g, RED);
        return;
    }
    banner(String("gen ") + g + ": " + grew + " reached", TEXT);
}

// One question of the generation in progress: each cell beside the newest
// wave that it has not reached, walls too.
void mazeTick() {
    if (mazeCursor == 0 && millis() - mazeGenAt < MAZE_GEN_MS) return;
    int g = mz.gen + 1;
    while (mazeCursor < maze::CELLS) {
        int i = mazeCursor++;
        if (!maze::asked(mz, i, g)) continue;
        if (mazeAsking >= 0) drawMazeCell(mazeAsking);
        mazeAsking = i;
        drawMazeCell(i, AMBER);
        uint16_t bits = maze::inputs(mz, i, g);
        drawNine("REACHED?", bits);
        uint16_t codes[12];
        maze::program(codes);
        bool fired = askBoard(codes, bits);
        mazeNext[i] = fired;
        mazeQuestions++;
        Serial.printf("!G mazeq %d %d\n", i, fired);
        drawDemoStatus();
        return;
    }
    if (mazeAsking >= 0) drawMazeCell(mazeAsking);
    mazeAsking = -1;
    mazeCommit(g);
    drawDemoStatus();
}

void enterMaze() {
    demoProgram = "open, by wave?";
    drawDemoPanel();
    mazeCarve();
    drawNine("REACHED?", 0);
    banner("START: the board floods the maze", TEXT);
    Serial.println("maze: the board decides every cell the wave reaches - one program");
}

void mazePress(int b) {
    switch (b) {
    case BTN_CLR:
        mazeCarve();
        restRelays();
        drawButton(BTN_GO, PANEL);
        banner("a new maze - START to flood it", TEXT);
        break;
    case BTN_GO:
        if (mazeRunning) {
            mazeStop(false);
            banner(String("stopped at generation ") + mz.gen, TEXT);
            break;
        }
        if (mz.gen || mazeSolved) mazeRestart();
        mazeRunning = true;
        mazeGenAt = 0;
        streamMaze();
        drawButton(BTN_GO, AMBER);
        banner("the wave spreads: open, and beside it?", AMBER);
        break;
    case BTN_PROFILE:
        mazeKind = (mazeKind + 1) % maze::KINDS;
        mazeCarve();
        restRelays();
        drawButton(BTN_PROFILE, PANEL);
        drawButton(BTN_GO, PANEL);
        banner(String(maze::KIND_NAMES[mazeKind]) + " maze - START to flood it", TEXT);
        break;
    }
}

// Between runs, a tap knocks a wall down or puts one up.
void mazeTouch(int x, int y, bool fresh) {
    if (!fresh || mazeRunning || x < MAZE_X || y < MAZE_Y) return;
    int cx = (x - MAZE_X) / MCELL, cy = (y - MAZE_Y) / MCELL;
    if (cx < 1 || cy < 1 || cx >= maze::N - 1 || cy >= maze::N - 1) return;
    int i = cy * maze::N + cx;
    if (i == maze::START || i == maze::GOAL) return;
    mz.wall[i] ^= 1;
    mazeRestart();
    streamMaze();
}

// ------------------------------------------------------------------------
// The demos: entering one, its buttons, touches and time
// ------------------------------------------------------------------------

void enterDemo(int d) {
    demo = d;
    haveLast = false;
    onBoard.forget();
    onBoard.asked = onBoard.agreed = 0;
    restRelays();
    switch (d) {
    case DEMO_LIFE: enterLife(); break;
    case DEMO_CONV: enterConv(); break;
    case DEMO_LEARN: enterLearn(); break;
    case DEMO_XOR: enterXor(); break;
    case DEMO_TTT: enterTtt(); break;
    case DEMO_FOUR: enterFour(); break;
    case DEMO_MAZE: enterMaze(); break;
    }
}

// The board came back, or was calibrated: what the relays and pots hold is
// no longer known.
void demoBoardReady() {
    onBoard.forget();
    drawDemoStatus(true);
}

const char *demoLabel(int index) {
    static const char *const MODE_NAME[] = {"", "MODE LIFE", "MODE CONV", "MODE LEARN",
                                            "MODE XOR", "MODE TTT", "MODE FOUR", "MODE MAZE"};
    switch (index) {
    case BTN_MODE: return MODE_NAME[demo];
    case BTN_CLR:
        if (demo == DEMO_MAZE) return "NEW";
        return demo == DEMO_LEARN || demo == DEMO_TTT || demo == DEMO_FOUR ? "RESET" : "CLR";
    case BTN_GO:
        switch (demo) {
        case DEMO_LIFE: return lifeRunning ? "STOP" : "START";
        case DEMO_CONV: return convRunning ? "STOP" : "GO";
        case DEMO_LEARN: return !aiPlays ? "ASK" : learnRunning ? "STOP" : "START";
        case DEMO_TTT: return "NEW";
        case DEMO_FOUR: return "NEW";
        case DEMO_MAZE: return mazeRunning ? "STOP" : "START";
        default: return "GO";
        }
    case BTN_PLAYER:
        if (demo == DEMO_TTT) return youFirst ? "YOU" : "AI";
        if (demo == DEMO_FOUR) return fourYouFirst ? "YOU" : "AI";
        return aiPlays ? "AI" : "YOU";
    default:
        if (demo == DEMO_LIFE) return life::PATTERN_NAMES[lifePattern];
        if (demo == DEMO_LEARN) return learn::CONCEPT_NAMES[learnConcept];
        if (demo == DEMO_MAZE) return mazeKind ? "LOOPS" : "PERF";
        return twoLayer ? "TWO" : "ONE";
    }
}

void demoPress(int b) {
    switch (demo) {
    case DEMO_LIFE: lifePress(b); break;
    case DEMO_CONV: convPress(b); break;
    case DEMO_LEARN: learnPress(b); break;
    case DEMO_XOR: xorPress(b); break;
    case DEMO_TTT: tttPress(b); break;
    case DEMO_FOUR: fourPress(b); break;
    case DEMO_MAZE: mazePress(b); break;
    }
}

void demoTouch(int x, int y, bool fresh) {
    switch (demo) {
    case DEMO_LIFE: lifeTouch(x, y, fresh); break;
    case DEMO_CONV: convTouch(x, y); break;
    case DEMO_LEARN: learnTouch(x, y, fresh); break;
    case DEMO_XOR: xorTouch(x, y, fresh); break;
    case DEMO_TTT: tttTouch(x, y, fresh); break;
    case DEMO_FOUR: fourTouch(x, y, fresh); break;
    case DEMO_MAZE: mazeTouch(x, y, fresh); break;
    }
}

// The demos that run on their own take one question a pass of loop(), so
// STOP and MODE answer between questions.
void demoTick() {
    if (demo == DEMO_LIFE && lifeRunning) lifeTick();
    else if (demo == DEMO_CONV && convRunning) convTick();
    else if (demo == DEMO_LEARN && aiPlays && learnRunning) learnTick();
    else if (demo == DEMO_MAZE && mazeRunning) mazeTick();
}

// ------------------------------------------------------------------------
// Finding the board
// ------------------------------------------------------------------------

constexpr uint32_t RETRY_MS = 2000;    // look for the board this often

void printStatus(const char *label, const board::Status &s) {
    Serial.printf("%s: MCP23017 %s, pots %s %s %s\n", label,
                  s.gpio ? "ok" : "missing", s.pot[0] ? "ok" : "missing",
                  s.pot[1] ? "ok" : "missing", s.pot[2] ? "ok" : "missing");
}

// The board did not come up: work out which wire is wrong, log it, and
// return the line for the banner (and its colour). If some devices answer,
// SDA, SCL and ground reach the board and the missing ones are named. If
// none do, the same probes with SDA and SCL exchanged find a crossed pair;
// MATCH shows whether ground and the readback wire are there (the FPGA
// drives it high until a match).
String diagnose(const board::Status &s, uint16_t &colour) {
    colour = RED;
    if (s.gpio || s.pot[0] || s.pot[1] || s.pot[2]) {
        String missing;
        if (!s.gpio) missing += " MCP23017";
        for (int i = 0; i < 3; i++)
            if (!s.pot[i]) missing += String(" pot") + (i + 1);
        Serial.println("  the bus works, but" + missing +
                       " did not answer: check its address and supply");
        return "no answer from" + missing;
    }
    Wire.end();
    Wire.begin(PIN_SCL, PIN_SDA, 100000);    // SDA on GPIO27, SCL on GPIO22
    board::Status swapped = board::detect();
    Wire.end();
    Wire.begin(PIN_SDA, PIN_SCL, 100000);
    Serial.printf("  MATCH (GPIO35) reads %s\n",
                  digitalRead(PIN_MATCH) ? "high" : "low");
    if (swapped.gpio || swapped.pot[0] || swapped.pot[1] || swapped.pot[2]) {
        printStatus("with SDA and SCL exchanged", swapped);
        Serial.println("  -> SDA and SCL are crossed: swap the GPIO22 and "
                       "GPIO27 wires");
        return "SDA/SCL crossed - swap IO22 and IO27";
    }
    Serial.println("  nothing answers either way round: check GND, and "
                   "that IO22 -> JA1, IO27 -> JA2");
    colour = TEXT;                           // no board yet is not a fault
    return "no board on I2C - retrying";
}

// --- the boot screen ---------------------------------------------------------
// While the board is calibrated at boot (the pots, then the drift, ~14 s)
// the whole screen says so: the project, who made it, and a QR code for
// the repo. banner() stays quiet under it, and a bar follows the questions.
const char *const REPO_URL = "https://github.com/GavinnnTann/NeuronZero";
const char *const REPO_SHOWN = "github.com/GavinnnTann/NeuronZero";
const char *const CREATOR = "by @GavinnnTann";
// About how many MATCH reads each step takes, for the bar.
constexpr int CALIB_READS = 460, DRIFT_READS = 400;
constexpr int SPLASH_X = 172, SPLASH_W = 136, SPLASH_BAR_Y = 104;
bool splashUp = false;

void drawQr(esp_qrcode_handle_t qr) {
    int n = esp_qrcode_get_size(qr), quiet = 4;
    int scale = max(1, 152 / (n + 2 * quiet));
    int side = (n + 2 * quiet) * scale, x0 = 12, y0 = 12;
    tft.fillRect(x0, y0, side, side, TFT_WHITE);   // dark on light, as phones expect
    for (int y = 0; y < n; y++)
        for (int x = 0; x < n; x++)
            if (esp_qrcode_get_module(qr, x, y))
                tft.fillRect(x0 + (quiet + x) * scale, y0 + (quiet + y) * scale, scale, scale,
                             TFT_BLACK);
}

// The step under "calibrating...", and the bar: `done` of the whole.
void splashStep(const char *what) {
    if (!splashUp) return;
    tft.fillRect(SPLASH_X, SPLASH_BAR_Y - 18, SPLASH_W, 12, BG);
    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(TEXT, BG);
    tft.drawString(what, SPLASH_X, SPLASH_BAR_Y - 18, 1);
}

void splashProgress(float done) {
    if (!splashUp) return;
    int w = int(SPLASH_W * min(max(done, 0.0f), 1.0f));
    tft.fillRect(SPLASH_X, SPLASH_BAR_Y, w, 6, AMBER);
}

void showSplash() {
    splashUp = true;
    tft.fillScreen(BG);
    esp_qrcode_config_t cfg = ESP_QRCODE_CONFIG_DEFAULT();
    cfg.display_func = drawQr;
    cfg.max_qrcode_version = 6;
    cfg.qrcode_ecc_level = ESP_QRCODE_ECC_MED;
    if (esp_qrcode_generate(&cfg, REPO_URL) != ESP_OK)
        Serial.println("boot screen: the QR code did not encode");
    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(INK, BG);
    tft.drawString("NeuronZero", SPLASH_X, 18, 4);
    tft.setTextColor(AMBER, BG);
    tft.drawString("calibrating...", SPLASH_X, 56, 2);
    tft.drawRect(SPLASH_X - 1, SPLASH_BAR_Y - 1, SPLASH_W + 2, 8, GRID);
    tft.setTextColor(TEXT, BG);
    tft.drawString(CREATOR, SPLASH_X, 132, 2);
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(CYAN, BG);
    tft.drawString(REPO_SHOWN, 160, 200, 2);
}

// The screen the CYD boots to, as setup() draws it.
void hideSplash() {
    if (!splashUp) return;
    splashUp = false;
    tft.fillScreen(BG);
    clearCanvas();
    drawSelector();
}

// Measure the pots through MATCH (calib.h), so every program after this is
// corrected for this board's pots. About 460 MATCH reads, ~7 s. Returns
// false if the board stopped answering part way.
bool calibrateBoard() {
    banner("calibrating the pots through MATCH (~7 s)", AMBER);
    splashStep("the pots, through MATCH");
    uint32_t t0 = millis();
    uint16_t shown = 0xFFFF;
    bool lost = false;
    int reads = 0;
    auto fires = [&](const uint16_t codes[12], uint16_t bits) {
        if (lost) return false;
        if (++reads % 20 == 0) splashProgress(0.5f * reads / CALIB_READS);
        if (bits != shown) {                 // the relays need their time
            if (!board::present(bits)) { lost = true; return false; }
            shown = bits;
            delay(SETTLE_MS);
        }
        if (!board::programRaw(codes)) { lost = true; return false; }
        return settledMatch();
    };
    calib::Cal cal = calib::calibrate(fires);
    restRelays();                           // its last probe sat on the threshold
    if (lost) {
        Serial.println("calibration: the board stopped answering");
        return false;
    }
    board::calibration() = cal;
    Serial.printf("calibration: %s, %d MATCH reads, %lu ms, %d part(s) not "
                  "measured\n", cal.valid ? "done" : "no balance found",
                  cal.probes, (unsigned long)(millis() - t0), cal.failed);
    if (!cal.valid) return true;            // programs go out uncorrected
    Serial.printf("  blank balance BF %.1f with BM %d (ideal 128, 128)\n",
                  cal.b0, cal.m0);
    for (int i = 0; i < 9; i++)
        if (cal.wOk[i])
            Serial.printf("  W%d: %+.1f steps at mid-scale, %+.1f at 16, "
                          "%+.1f at 240 (ideal 0, -112, +112)\n", i + 1,
                          cal.w[i].at(0), cal.w[i].at(16 - 128),
                          cal.w[i].at(240 - 128));
    Serial.printf("  BC at 84: %+.1f steps (ideal -352)\n", cal.bcAt(84));
    return true;
}

// Where the board's threshold really sits (drift.h): its flip point as a
// fit to the lit weights' sizes and count, so the CNN can move each
// question's bias to match. At boot after the calibration, on d or ?D, and
// before a CNN reading when the last is older than DRIFT_STALE_MS: the
// board's error moves (a joint, the board moved, warmth), so a table baked
// in goes stale. cnn_net.h's DRIFT stands in until it is measured.
drift::Model measuredDrift = drift::fixed(cnn::DRIFT);
uint32_t driftAt = 0;
constexpr uint32_t DRIFT_STALE_MS = 15UL * 60 * 1000;

// !G drift fitted a b c rms: flip = a * size + b * lit + c, for the page's
// own corrections.
void streamDrift() {
    Serial.printf("!G drift %d %.4f %.3f %.2f %.1f\n", measuredDrift.fitted, measuredDrift.a,
                  measuredDrift.b, measuredDrift.c, measuredDrift.spread);
}

bool measureDrift() {
    if (!boardOk) return false;
    banner("measuring the threshold drift (~6 s)", AMBER);
    splashStep("the threshold drift");
    uint32_t t0 = millis();
    uint16_t shown = 0xFFFF;
    int reads = 0;
    drift::Model t = drift::measure([&](const uint16_t codes[12], uint16_t bits) -> int {
        if (++reads % 20 == 0) splashProgress(0.5f + 0.5f * reads / DRIFT_READS);
        if (bits != shown) {
            if (!board::present(bits)) return -1;
            inputsAt = millis();
            shown = bits;
            delay(inputSettleMs);            // the input and weight ranks, in series
        }
        if (!board::program(codes)) return -1;
        return answerMatch(bits);
    }, cnn::DRIFT, esp_random());
    restRelays();
    if (!t.fitted) {
        Serial.println("drift: the board stopped answering");
        return false;
    }
    measuredDrift = t;
    driftAt = millis();
    Serial.printf("drift: %d questions, %lu ms; flips at %.3f x the lit weights' sizes %+.2f a lit "
                  "input %+.1f, rms %.1f steps over %d programs (the model's flip is +1)\n",
                  t.asked, (unsigned long)(millis() - t0), t.a, t.b, t.c, t.spread, t.kept);
    streamDrift();
    banner("drift measured", TEXT);
    return true;
}

// Look for the board; program it when it appears. Quiet when nothing has
// changed since the last attempt. At boot (`boot`) the calibration runs
// under the boot screen; a board found later calibrates on the screen
// already up.
void connectBoard(bool verbose, bool boot = false) {
    static int lastSeen = -1;
    board::Status s = board::detect();
    int seen = s.gpio | s.pot[0] << 1 | s.pot[1] << 2 | s.pot[2] << 3;
    bool report = verbose || seen != lastSeen;
    lastSeen = seen;
    if (report) printStatus("board", s);
    boardOk = s.ok() && board::configure();
    if (boardOk && boot) showSplash();
    if (boardOk) boardOk = calibrateBoard();
    if (boardOk) measureDrift();
    splashProgress(1);
    hideSplash();
    if (boardOk) {
        programSelected();
    } else if (report) {
        uint16_t colour = RED;
        String why = s.ok() ? String("MCP23017 did not take its setup - "
                                     "retrying")
                            : diagnose(s, colour);
        banner(why, colour);
    }
}

// ------------------------------------------------------------------------

// At boot: run the feature sensor on a small "0" - an octagon 60 px across,
// put into the path as a finger would draw it, not onto the screen - and log
// the time, bits and values. Redrawn to fill the sensor canvas it closes a
// loop in both halves, so topO and botO light. `python src/features.py --ring`
// prints what the twin makes of the same points; the two lines must match.
void sensorCheck() {
    static const int16_t RING[][2] = {{120, 70},  {141, 79},  {150, 100},
                                      {141, 121}, {120, 130}, {99, 121},
                                      {90, 100},  {99, 79},   {120, 70}};
    pathLen = sizeof(RING) / sizeof(RING[0]);
    for (int i = 0; i < pathLen; i++)
        path[i] = {RING[i][0], RING[i][1], i == 0};
    uint32_t t0 = micros();
    extractFeatures();
    uint32_t us = micros() - t0;
    Serial.printf("feature sensor: %lu us for a drawn ring, bits ",
                  (unsigned long)us);
    printBits(sensed.bits);
    Serial.print(" values");
    for (int i = 0; i < features::N; i++)
        Serial.printf(" %ld", long(sensed.value[i]));
    Serial.println();
    pathLen = 0;
}

bool touchPoint(int &x, int &y) {
    if (!ts.tirqTouched() || !ts.touched()) return false;
    TS_Point p = ts.getPoint();
    x = map(p.x, TS_X_MIN, TS_X_MAX, 0, 320);
    y = map(p.y, TS_Y_MIN, TS_Y_MAX, 0, 240);
    x = constrain(x, 0, 319);
    y = constrain(y, 0, 239);
    return true;
}

int buttonAt(int x, int y) {
    for (int i = 0; i < BUTTONS; i++) {
        if (!buttonShown(i)) continue;
        int bx, by, bw, bh;
        buttonRect(i, bx, by, bw, bh);
        if (x >= bx && x < bx + bw && y >= by && y < by + bh) return i;
    }
    return -1;
}

// ------------------------------------------------------------------------
// CNN: draw a digit, GO, and the relay CNN (cnn.h) reads it on the board,
// every question asked from here. The drawing goes through the feature
// sensor's canvas to the network's ink grid, as the PC makes it; then the
// screen becomes the network, each cell lit as its question is asked
// (white) and answered (its layer's colour, or dark for a no). FREEZE
// holds the run between questions, the relays as they stand; CLR or MODE
// end it, and MODE held is ALL STOP. Without a board the model answers, at
// a pace that can be followed. The page follows every question (!N !C !E).
// ------------------------------------------------------------------------

namespace view {
static_assert(cnn::MAX_K0 <= 8 && cnn::MAX_K1 <= 16 && cnn::MAX_N0 <= 128 && cnn::MAX_N1 <= 64 &&
                  72 / cnn::MAX_GRID >= 2,
              "the viewer is laid out for two conv layers of up to 8 and 16 kernels, "
              "dense 128 and 64, and an input of up to 36 x 36");
constexpr int IN_X = 2, IN_Y = 12;                            // the input
constexpr int C0_X = 80, C0_Y = 12;                           // conv1: 4 a row
constexpr int C1_X = 2, C1_Y = 101;                           // conv2: 8 a row
constexpr int DOT = 5, D_Y = 165, D0_X = 2, D1_X = 88;        // dense: 16 and 8 a row
constexpr int R_X = 136, R_W = 10, R_H = 38;                  // readout
// The layers' colours, viridis along the network as on the page; a no is
// dark, a cell not yet asked darker still, the one on the board white.
constexpr uint16_t UNASKED = 0x0841, NO = 0x1909, ASKING = 0xFFFF;
constexpr uint16_t LAYER[5] = {0xE71C, 0x2411, 0x2550, 0x5E4C, 0xB6E5};
constexpr uint16_t ANSWER = 0xFF24;
// The sizes that follow the network being run: set by fit().
int G, H, K0, K1, N0, N1, IN_C, C0_C, C0_S, C0_P, C1_C, C1_S, C1_P;
void fit(const cnn::Net &n) {
    G = n.grid, H = G / 2, K0 = n.kernels[0], K1 = n.kernels[1];
    N0 = n.neurons[0], N1 = n.denses > 1 ? n.neurons[1] : 0;
    IN_C = 72 / G;                                            // the input, 72 px
    C0_C = 36 / G > 1 ? 36 / G : 1, C0_S = C0_C * G, C0_P = C0_S + 3;
    C1_C = 24 / H, C1_S = C1_C * H, C1_P = C1_S + 2;
}
}  // namespace view

enum CnnState { CNN_DRAW, CNN_RUN, CNN_DONE };
int cnnState = CNN_DRAW;
bool cnnAbort = false;                  // CLR, MODE or ALL STOP during a run
bool cnnThenMode = false;               // ... and it was MODE
int cnnNet = 0;                         // which of cnn::NETS the screen runs
uint8_t cnnIn[cnn::MAX_GRID * cnn::MAX_GRID];
long cnnAsked = 0;
uint32_t cnnStart = 0;
int cnnDigit = -1;
// What the screen shows of conv2's pooled cells: 0 not asked, 1 no, 2 yes.
uint8_t cnnWin1[cnn::MAX_K1][(cnn::MAX_GRID / 2) * (cnn::MAX_GRID / 2)];
int cnnFrame = -1;                      // the map with the yellow frame: k, or 100 + k
int cnnWindowAt = -1;                   // conv1's window on the input, or -1

bool cnnRunning() { return cnnScreen && cnnState == CNN_RUN; }

const cnn::Net &cnnNetwork() { return cnn::NETS[cnnNet]; }

// !G cnnnets chosen name0 name1 ...: the networks the CYD carries, and the
// one the screen will run.
void streamCnnNets() {
    Serial.printf("!G cnnnets %d", cnnNet);
    for (int i = 0; i < cnn::NET_COUNT; i++) Serial.printf(" %s", cnn::NETS[i].name);
    Serial.print('\n');
}

void cnnReset() {
    cnnState = CNN_DRAW;
    cnnAbort = cnnThenMode = false;
}

void drawCnnInfo() {
    using namespace view;
    tft.fillRect(DRAW, MODE_H + 1, 80, FREEZE_Y - MODE_H - 2, BG);
    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(TEXT, BG);
    if (cnnState == CNN_DRAW) {
        fit(cnnNetwork());
        tft.drawString("relay CNN", DRAW + 3, MODE_H + 6, 2);
        tft.drawString(String(G) + " x " + G + " in", DRAW + 3, MODE_H + 26, 2);
        tft.drawString(String("conv ") + K0 + " " + K1, DRAW + 3, MODE_H + 44, 1);
        tft.drawString(N1 ? String("dense ") + N0 + " " + N1 : String("dense ") + N0, DRAW + 3, MODE_H + 54, 1);
        tft.drawString(!boardOk ? "model only"
                       : !cnnNetwork().correct ? "relays, as is"
                       : measuredDrift.fitted ? "drift measured" : "drift baked in",
                       DRAW + 3, MODE_H + 66, 1);
        if (cnn::NET_COUNT > 1) {
            tft.setTextColor(CYAN, BG);
            tft.drawString("tap: next net", DRAW + 3, MODE_H + 78, 1);
        }
        return;
    }
    tft.drawString(String(cnnAsked), DRAW + 3, MODE_H + 6, 4);
    tft.drawString("questions", DRAW + 3, MODE_H + 34, 1);
    tft.drawString(String((millis() - cnnStart) / 1000) + " s", DRAW + 3, MODE_H + 48, 2);
    if (boardOk) {
        bool same = onBoard.asked == onBoard.agreed;
        tft.setTextColor(same ? GREEN : AMBER, BG);
        tft.drawString(same ? String("board=model") : String(onBoard.asked - onBoard.agreed) + " differ",
                       DRAW + 3, MODE_H + 70, 1);
    } else {
        tft.drawString("model only", DRAW + 3, MODE_H + 70, 1);
    }
}

void drawCnnColumn() {
    tft.fillRect(DRAW, 0, 80, 240, BG);
    drawButton(BTN_MODE, CYAN);
    drawCnnInfo();
    drawButton(BTN_FREEZE, frozen ? AMBER : PANEL);
    drawButton(BTN_CLR, PANEL);
    drawButton(BTN_GO, cnnState == CNN_RUN ? AMBER : PANEL);
}

// --- painting the network ------------------------------------------------

void cnnInputCell(int i) {
    using namespace view;
    tft.fillRect(IN_X + (i % G) * IN_C, IN_Y + (i / G) * IN_C, IN_C - 1, IN_C - 1,
                 cnnIn[i] ? LAYER[0] : UNASKED);
}

uint16_t cnnColour(uint8_t state, int layer) {
    return state == 2 ? view::LAYER[layer] : state == 1 ? view::NO : view::UNASKED;
}

void cnnWin0Cell(int k, int y, int x, uint16_t colour) {
    using namespace view;
    tft.fillRect(C0_X + (k % 4) * C0_P + x * C0_C, C0_Y + (k / 4) * C0_P + y * C0_C, C0_C, C0_C, colour);
}

void cnnWin1Cell(int k, int y, int x, uint16_t colour) {
    using namespace view;
    tft.fillRect(C1_X + (k % 8) * C1_P + x * C1_C, C1_Y + (k / 8) * C1_P + y * C1_C, C1_C - 1, C1_C - 1,
                 colour);
}

void cnnDot(int layer, int j, uint16_t colour) {
    using namespace view;
    int cols = layer == 0 ? 16 : 8, x0 = layer == 0 ? D0_X : D1_X;
    tft.fillRect(x0 + (j % cols) * DOT, D_Y + (j / cols) * DOT, DOT - 1, DOT - 1, colour);
}

void cnnBar(int c, uint16_t colour, int height) {
    using namespace view;
    int x = R_X + c * R_W;
    tft.fillRect(x, D_Y, R_W - 2, R_H, BG);
    tft.fillRect(x, D_Y + R_H - height, R_W - 2, height, colour);
}

// A yellow frame round the map being filled: conv1 k, or conv2 100 + k.
void cnnFrameMap(int which) {
    using namespace view;
    auto frame = [](int m, uint16_t colour) {
        if (m < 0) return;
        if (m < 100)
            tft.drawRect(C0_X + (m % 4) * C0_P - 1, C0_Y + (m / 4) * C0_P - 1, C0_S + 2, C0_S + 2, colour);
        else
            tft.drawRect(C1_X + (m % 100 % 8) * C1_P - 1, C1_Y + (m % 100 / 8) * C1_P - 1, C1_S + 1,
                         C1_S + 1, colour);
    };
    if (which == cnnFrame) return;
    frame(cnnFrame, BG);
    cnnFrame = which;
    frame(cnnFrame, ANSWER);
}

// conv1's window on the input, outlined while it is asked.
void cnnWindow(int y, int x) {
    using namespace view;
    int at = y < 0 ? -1 : y * G + x;
    if (at == cnnWindowAt) return;
    if (cnnWindowAt >= 0) {             // the cells under the old one, back
        int wy = cnnWindowAt / G, wx = cnnWindowAt % G;
        for (int dy = -2; dy <= 2; dy++)
            for (int dx = -2; dx <= 2; dx++) {
                int yy = wy + dy, xx = wx + dx;
                if (yy >= 0 && yy < G && xx >= 0 && xx < G) cnnInputCell(yy * G + xx);
            }
        tft.drawRect(IN_X - 1, IN_Y - 1, G * IN_C + 1, G * IN_C + 1, GRID);
    }
    cnnWindowAt = at;
    if (at >= 0)
        tft.drawRect(IN_X + (x - 1) * IN_C - 1, IN_Y + (y - 1) * IN_C - 1, 3 * IN_C + 1, 3 * IN_C + 1,
                     ANSWER);
}

void drawCnnNetwork() {
    using namespace view;
    tft.fillRect(0, 0, DRAW, DRAW - 22, BG);
    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(TEXT, BG);
    tft.drawString("input", IN_X, 2, 1);
    tft.drawString(String("conv1, ") + K0 + " passes", C0_X, 2, 1);
    tft.drawString(String("conv2, ") + K1 + " passes", C1_X, C1_Y - 10, 1);
    tft.drawString(String("dense ") + N0, D0_X, D_Y - 10, 1);
    if (N1) tft.drawString(String(N1), D1_X, D_Y - 10, 1);
    tft.drawString("readout", R_X, D_Y - 10, 1);
    for (int i = 0; i < G * G; i++) cnnInputCell(i);
    tft.drawRect(IN_X - 1, IN_Y - 1, G * IN_C + 1, G * IN_C + 1, GRID);
    for (int k = 0; k < K0; k++)
        tft.fillRect(C0_X + (k % 4) * C0_P, C0_Y + (k / 4) * C0_P, C0_S, C0_S, UNASKED);
    for (int k = 0; k < K1; k++)
        for (int y = 0; y < H; y++)
            for (int x = 0; x < H; x++) cnnWin1Cell(k, y, x, UNASKED);
    for (int j = 0; j < N0; j++) cnnDot(0, j, UNASKED);
    for (int j = 0; j < N1; j++) cnnDot(1, j, UNASKED);
    tft.setTextDatum(TC_DATUM);
    for (int c = 0; c < 10; c++) {
        cnnBar(c, UNASKED, 4);
        tft.drawString(String(c), R_X + c * R_W + (R_W - 2) / 2, D_Y + R_H + 2, 1);
    }
    cnnFrame = cnnWindowAt = -1;
}

// One question, as it goes to the board (pending) and as it comes back.
void cnnShow(const cnn::Question &q) {
    using namespace view;
    uint8_t state = q.answer ? 2 : 1;
    if (q.kind == cnn::CONV_Q && q.li == 0) {
        if (q.pending) cnnWindow(q.y, q.x);
        cnnFrameMap(q.index);
        cnnWin0Cell(q.index, q.y, q.x, q.pending ? ASKING : cnnColour(state, 1));
    } else if (q.kind == cnn::CONV_Q) {
        cnnWindow(-1, -1);
        cnnFrameMap(100 + q.index);
        // conv2 reads conv1's pooled maps, so its cell here is a 2x2 block
        // of windows: pooled, yes once any of them is.
        int i = (q.y / 2) * H + q.x / 2;
        if (!q.pending && q.answer) cnnWin1[q.index][i] = 2;
        else if (!q.pending && !cnnWin1[q.index][i]) cnnWin1[q.index][i] = 1;
        cnnWin1Cell(q.index, q.y / 2, q.x / 2, q.pending ? ASKING : cnnColour(cnnWin1[q.index][i], 2));
    } else if (q.kind == cnn::DENSE_Q) {
        cnnFrameMap(-1);
        cnnDot(q.li, q.index, q.pending ? ASKING : cnnColour(state, 3 + q.li));
    } else {
        cnnBar(q.index, q.pending ? ASKING : q.answer ? LAYER[4] : NO, q.pending ? 10 : q.answer ? 24 : 6);
    }
    if (!q.pending && q.asked) cnnAsked++;
    if (!q.pending && (q.asked || q.answer))
        Serial.printf("!C %d %d %d %d %d %u %d %d %d\n", q.kind, q.li, q.index, q.y, q.x, q.bits, q.b,
                      q.asked, q.answer);
}

// --- FREEZE, and the buttons during a run ---------------------------------

void allStop();
int serialKey();

void setFrozen(bool f) {
    if (f == frozen) return;
    frozen = f;
    Serial.printf("!F %d\n", frozen);
    if (cnnScreen) drawButton(BTN_FREEZE, frozen ? AMBER : PANEL);
    if (frozen) banner("FROZEN - the relays hold where they are", AMBER);
    else if (cnnRunning()) banner("reading on the relays ...", AMBER);
    else if (!flappyScreen && !snakeScreen) banner("carrying on", TEXT);
}

// Between two questions of a run: the buttons and the serial line, and
// while FROZEN, nothing else. Returns false once the run must end.
bool cnnPoll() {
    static int down = -1;
    static uint32_t downAt = 0;
    static uint32_t infoAt = 0;
    do {
        int x, y;
        bool touching = touchPoint(x, y);
        if (touching && down == -1 && x >= DRAW) {
            down = buttonAt(x, y);
            downAt = millis();
        } else if (!touching && down != -1) {
            int b = down;
            down = -1;
            if (b == BTN_FREEZE) setFrozen(!frozen);
            else if (b == BTN_CLR) cnnAbort = true;
            else if (b == BTN_MODE) cnnAbort = cnnThenMode = true;
        }
        if (down == BTN_MODE && millis() - downAt >= LONG_PRESS_MS) {
            down = -2;                      // held: its release does nothing
            drawButton(BTN_MODE, RED);
            allStop();
        }
        int c = serialKey();
        if (c == 's') allStop();
        else if (c == 'z') setFrozen(!frozen);
        else if (c == 'n') cnnAbort = true;
        else if (c == 'm') cnnAbort = cnnThenMode = true;
        if (millis() - infoAt >= 250) {
            infoAt = millis();
            drawCnnInfo();
        }
        if (frozen && !cnnAbort) delay(10);
    } while (frozen && !cnnAbort);
    return !cnnAbort;
}

// --- the run ----------------------------------------------------------------

constexpr uint32_t CNN_MODEL_MS = 20;   // the model's pace, without a board

void cnnRun() {
    using namespace view;
    if (pathLen == 0) {
        banner("draw a digit first", TEXT);
        return;
    }
    // A drift table older than DRIFT_STALE_MS is measured again first.
    if (boardOk && cnnNetwork().correct && (!measuredDrift.fitted || millis() - driftAt >= DRIFT_STALE_MS))
        measureDrift();
    fit(cnnNetwork());
    features::render(path, pathLen, sensorInk);
    cnn::grid(sensorInk, features::CANVAS, G, cnnIn);
    memset(cnnWin1, 0, sizeof cnnWin1);
    cnnState = CNN_RUN;
    cnnAbort = cnnThenMode = false;
    cnnAsked = 0;
    cnnStart = millis();
    onBoard.asked = onBoard.agreed = 0;
    lookedAgain = turnedYes = 0;
    drawCnnNetwork();
    drawCnnColumn();
    banner(boardOk ? "reading on the relays ..." : "reading with the model ...", AMBER);
    Serial.printf("!N %s %d", cnnNetwork().name, G);
    streamCells(cnnIn, G * G);
    Serial.print('\n');

    cnnDigit = cnn::run(
        cnnNetwork(), cnnIn,
        cnnNetwork().correct ? &measuredDrift : nullptr,
        [](const uint16_t codes[12], uint16_t bits) -> int {
            if (!cnnPoll()) return -1;
            bool m = askBoard(codes, bits);
            if (!boardOk) delay(CNN_MODEL_MS);
            return m;
        },
        [](const cnn::Question &q) { cnnShow(q); });

    restRelays();
    setFrozen(false);
    cnnWindow(-1, -1);
    cnnFrameMap(-1);
    Serial.printf("!E %d\n", cnnDigit);
    cnnState = cnnDigit >= 0 ? CNN_DONE : CNN_DRAW;
    drawCnnColumn();
    unsigned long secs = (millis() - cnnStart) / 1000;
    Serial.printf("cnn: %s, %ld questions, %lu s; board agreed with the model on %ld/%ld; "
                  "%lu noes read again, %lu turned yes\n",
                  cnnDigit >= 0 ? "read" : "stopped", cnnAsked, secs, onBoard.agreed, onBoard.asked,
                  (unsigned long)lookedAgain, (unsigned long)turnedYes);
    if (cnnDigit >= 0) {
        cnnBar(cnnDigit, ANSWER, R_H);
        banner(String("it's a ") + cnnDigit + "  (" + cnnAsked + " questions, " + secs + " s)", GREEN);
    } else {
        banner("stopped - GO reads it again", RED);
    }
    int x, y;
    while (touchPoint(x, y)) delay(5);  // the button that ended it, released
    if (cnnThenMode) {
        cnnThenMode = false;
        switchMode();
    }
}

// The next network, between readings: the info panel tapped, or p.
void cnnChoose(int net) {
    if (cnnRunning() || net < 0 || net >= cnn::NET_COUNT) return;
    cnnNet = net;
    drawCnnInfo();
    streamCnnNets();
    Serial.printf("cnn: %s\n", cnnNetwork().name);
}

void cnnPress(int b) {
    if (b == BTN_PROFILE) {
        cnnChoose((cnnNet + 1) % cnn::NET_COUNT);
    } else if (b == BTN_GO) {
        cnnRun();                       // after a reading: the same drawing again
    } else if (b == BTN_CLR) {
        cnnReset();
        clearCanvas();
        drawSelector();
        programSelected();
    }
}

// Drawing; a new stroke after a reading starts a new drawing.
void cnnTouch(int x, int y) {
    if (cnnState != CNN_DRAW) {
        cnnReset();
        clearCanvas();
        drawSelector();
        programSelected();
    }
    strokeTo(x, y);
}

// ALL STOP - MODE held, s on the serial monitor, or ?S from the PC: what
// runs stops, through its own STOP so its screen says so, FREEZE ends, and
// the board parks. A reading the PC is making stops too: "!S" tells it.
void allStop() {
    setFrozen(false);
    if (snakeScreen && snakeRunning) snakePress(BTN_GO);
    else if (flappyScreen && flappyRunning) flappyPress(BTN_GO, false);
    else if (demo == DEMO_LIFE && lifeRunning) lifePress(BTN_GO);
    else if (demo == DEMO_CONV && convRunning) convPress(BTN_GO);
    else if (demo == DEMO_LEARN && aiPlays && learnRunning) learnPress(BTN_GO);
    else if (demo == DEMO_MAZE && mazeRunning) mazePress(BTN_GO);
    if (cnnRunning()) cnnAbort = true;
    Serial.print("!S\n");
    restRelays();
    Serial.println("ALL STOP: the board is parked");
    if (snakeScreen) {
        lastAskedCount = 0;
        lastNote = "ALL STOP";
    }
    if (!flappyScreen) banner("ALL STOP - the relays rest", RED);
}

// A button acts on release - touched, or sent from the serial monitor.
// `held` is a long press, which GO turns into the self-test.
void press(int b, bool held) {
    if (b == BTN_MODE) {
        switchMode();
    } else if (demoScreen()) {
        demoPress(b);
    } else if (flappyScreen) {
        flappyPress(b, held);
    } else if (snakeScreen) {
        snakePress(b);
    } else if (cnnScreen) {
        cnnPress(b);
    } else if (scanScreen) {
        scanPress(b, held);
    } else if (b < 10) {
        selected = b;
        drawSelector();
        programSelected();
    } else if (b == BTN_CLR) {
        clearCanvas();
        drawSelector();
        restRelays();
        banner(String("draw a digit - detecting \"") + selected + "\"", TEXT);
    } else if (held) {
        selfTest();
    } else {
        classify();
    }
}

// MODE in its screen's colour, after ALL STOP has lit it red: green on the
// games and demos, cyan in FEAT, SCAN and CNN.
void redrawMode() {
    drawButton(BTN_MODE, gameScreen() || demoScreen() ? GREEN
                         : mode == MODE_FEATURES || cnnScreen ? CYAN : PANEL);
}

// The serial monitor's keys for the buttons: m g n a p and 0-9. (t, f, s
// and z are handled in loop(): a held GO, a flap, ALL STOP and FREEZE; ?
// starts a line from the PC, hostCommand.)
int serialButton(char c) {
    switch (c) {
    case 'm': return BTN_MODE;
    case 'g': return BTN_GO;
    case 'n': return BTN_CLR;
    case 'a': return BTN_PLAYER;
    case 'p': return BTN_PROFILE;
    default: return c >= '0' && c <= '9' ? c - '0' : -1;
    }
}

// The PC's questions (cnn/board.py), one line each after a '?':
//
//   ?R                    a session starts: what the board holds is unknown;
//                         the screen is told (!M)                 =R board
//   ?Q c0 .. c11 bits     twelve wiper codes and the nine inputs
//   ?X                    the session ends: the board goes back to the screen
//   ?A digit              a reading is over; the board parks
//   ?S                    ALL STOP, as MODE held                  =S board
//   ?F 0|1                FREEZE off or on                        =F frozen
//   ?N name               the network the CNN screen runs         =N index
//   ?D                    measure the threshold drift again       =D valid
//   ?T ms [slow]          the inputs' settling times (10-500;      =T ms slow
//                         slow 0 or 10-500: a no read again)
//
// A PC that goes quiet for HOST_REST_MS after a question - a page closed
// mid-reading - gets the board parked too, unless it is FROZEN.
//
// A question is asked as the demos ask one - codes and bits each only if
// they changed, the inputs given inputSettleMs, then MATCH once K10 has
// followed (answerMatch) - and answered "=Q match model z ms board again":
// MATCH, the model's answer, z in steps, the milliseconds it took, whether
// the board answered at all (without one, the model does), and whether a
// no was read again (answerMatch's `again`). ?P and ?A need no answer.
constexpr uint32_t HOST_REST_MS = 2000;
uint32_t hostAskedAt = 0;               // the PC's last question; 0 once parked

void hostCommand(const char *line) {
    if (line[0] == 'P') return;         // the page's progress: nothing to show
    if (line[0] == 'A') {
        hostAskedAt = 0;
        restRelays();
        return;
    }
    if (line[0] == 'F') {
        setFrozen(atoi(line + 1) != 0);
        Serial.printf("=F %d\n", frozen);
        return;
    }
    if (line[0] == 'T') {               // the inputs' settling times, ms
        char *p = const_cast<char *>(line) + 1, *q;
        long ms = strtol(p, &q, 10);
        if (q != p && ms >= 10 && ms <= 500) inputSettleMs = uint32_t(ms);
        p = q;
        long slow = strtol(p, &q, 10);
        if (q != p && (slow == 0 || (slow >= 10 && slow <= 500))) slowSettleMs = uint32_t(slow);
        Serial.printf("=T %lu %lu\n", (unsigned long)inputSettleMs, (unsigned long)slowSettleMs);
        return;
    }
    if (line[0] == 'D') {
        bool ok = !cnnRunning() && measureDrift();
        Serial.printf("=D %d\n", ok);
        return;
    }
    if (line[0] == 'N') {
        const char *name = line + 1;
        while (*name == ' ') name++;
        for (int i = 0; i < cnn::NET_COUNT; i++)
            if (!strcmp(name, cnn::NETS[i].name)) cnnChoose(i);
        Serial.printf("=N %d\n", cnnNet);
        return;
    }
    if (line[0] == 'S') {
        hostAskedAt = 0;
        allStop();
        Serial.printf("=S %d\n", boardOk);
        return;
    }
    if (line[0] == 'R' || line[0] == 'X') {
        onBoard.forget();
        if (line[0] == 'X') {
            restRelays();
            programSelected();
        } else {
            streamMode();               // the page opens on this screen
            Serial.printf("!F %d\n", frozen);
            streamCnnNets();
            streamDrift();
        }
        Serial.printf("=%c %d\n", line[0], boardOk);
        return;
    }
    uint16_t codes[12], bits;
    char *p = const_cast<char *>(line) + 1;
    for (int i = 0; i < 12; i++) codes[i] = uint16_t(strtol(p, &p, 10));
    bits = uint16_t(strtol(p, &p, 10));
    if (line[0] != 'Q' || bits > 0x1FF) {
        Serial.println("=E");
        return;
    }
    uint32_t t0 = millis();
    hostAskedAt = t0 | 1;               // never 0
    int z = board::nodeSteps(codes, bits);
    bool match = z > 0, ok = boardOk;
    if (ok && (!onBoard.loaded || memcmp(onBoard.codes, codes, sizeof codes))) {
        ok = board::program(codes);
        memcpy(onBoard.codes, codes, sizeof codes);
        onBoard.loaded = ok;
    }
    if (ok && bits != onBoard.bits) {
        ok = board::present(bits);
        inputsAt = millis();
        onBoard.bits = bits;
        delay(inputSettleMs);            // the input and weight ranks, in series
    }
    int again = 0;
    if (ok) {
        match = answerMatch(bits, &again);
    } else if (boardOk) {
        boardOk = false;                // the retry loop looks again
        onBoard.forget();
    }
    Serial.printf("=Q %d %d %+d %lu %d %d\n", match, z > 0, z, millis() - t0, ok, again);
}

// The serial line: the PC's '?' lines go to hostCommand as they complete;
// returns the next key from the serial monitor, or -1.
char hostLine[96];
int hostLen = -1;                       // inside a '?' line: its length so far

int serialKey() {
    while (Serial.available()) {
        char c = char(Serial.read());
        if (hostLen >= 0) {             // the PC's question, up to its newline
            if (c == '\n' || c == '\r') {
                hostLine[hostLen] = 0;
                hostLen = -1;
                hostCommand(hostLine);
            } else if (hostLen < int(sizeof hostLine) - 1) {
                hostLine[hostLen++] = c;
            }
            continue;
        }
        if (c == '?') {
            hostLen = 0;
            continue;
        }
        return c;
    }
    return -1;
}

void setup() {
    Serial.setTxBufferSize(4096);       // the page's lines go out without waiting
    Serial.begin(115200);
    pinMode(PIN_MATCH, INPUT);

    tft.init();
    tft.setRotation(SCREEN_ROTATION);
    tft.fillScreen(BG);

    touchSpi.begin(T_CLK, T_MISO, T_MOSI, T_CS);
    ts.begin(touchSpi);
    ts.setRotation(TOUCH_ROTATION);

    Wire.begin(PIN_SDA, PIN_SCL, 100000);

    sensorCheck();
    clearCanvas();
    drawSelector();

    connectBoard(true, true);
    streamMode();
}

void loop() {
    static int pressed = -1;           // button held, or -1
    static uint32_t pressedAt = 0;
    static uint32_t lastTry = 0;
    static uint32_t lastMove = 0, lastFrame = 0;
    static bool wasDown = false;
    int x, y;
    bool down = touchPoint(x, y);
    bool fresh = down && !wasDown;      // a touch that has just begun
    wasDown = down;

    // Until a board answers, keep looking, so wiring it up after boot works.
    if (!boardOk && pressed < 0 && millis() - lastTry >= RETRY_MS) {
        lastTry = millis();
        connectBoard(false);
    }

    int c = serialKey();                // one key a pass, as ever
    if (c == 't') {
        if (!snakeScreen && !demoScreen() && !cnnScreen) press(BTN_GO, true);   // the self-test
    } else if (c == 's') {
        allStop();
    } else if (c == 'z') {
        setFrozen(!frozen);
    } else if (c == 'd') {
        measureDrift();
    } else if (c == 'f') {
        if (flappyScreen) flappyTap();
    } else if (c >= 0) {
        int b = serialButton(c);
        bool column = demo == DEMO_FOUR && b >= 0 && b < four::COLS;   // FOUR: 0-6 drop a disc
        if (b >= 0 && (buttonShown(b) || column)) press(b, false);
    }

    // FROZEN: nothing moves on, and the relays hold what they were asked.
    if (!frozen && flappyScreen && flappyRunning &&
        millis() - lastFrame >= FLAPPY_FRAME_MS) {
        lastFrame = millis();
        flappyFrame();
    }

    if (!frozen && snakeScreen && snakeRunning &&
        millis() - lastMove >= (aiPlays ? AI_TICK_MS : YOU_TICK_MS)) {
        snakeMove();
        lastMove = millis();
    }

    if (!frozen && demoScreen()) demoTick();
    if (hostAskedAt && !frozen && millis() - hostAskedAt >= HOST_REST_MS) {
        hostAskedAt = 0;                // the PC has gone quiet
        restRelays();
    }

    // MODE held: ALL STOP as soon as the second is up, and its release is
    // not a MODE.
    static bool stopped = false;
    if (pressed == BTN_MODE && !stopped && millis() - pressedAt >= LONG_PRESS_MS) {
        stopped = true;
        drawButton(BTN_MODE, RED);
        allStop();
    }

    if (down && pressed < 0 && x < DRAW) {
        if (demoScreen()) demoTouch(x, y, fresh);
        else if (cnnScreen) { if (y < drawBottom()) cnnTouch(x, y); }
        else if (snakeScreen) snakeTouch(x, y);      // steering
        else if (flappyScreen) { if (fresh) flappyTap(); }   // flapping
        else if (y < drawBottom()) strokeTo(x, y);   // drawing
    } else if (down && pressed < 0 && x >= DRAW) {
        pressed = buttonAt(x, y);       // a button goes down
        pressedAt = millis();
        haveLast = false;
    } else if (!down) {
        haveLast = false;
        if (pressed >= 0) {             // a button comes up: act on release
            int b = pressed;
            pressed = -1;
            if (stopped) {
                stopped = false;
                redrawMode();
            } else {
                press(b, millis() - pressedAt >= LONG_PRESS_MS);
            }
        }
    }
    delay(5);
}
