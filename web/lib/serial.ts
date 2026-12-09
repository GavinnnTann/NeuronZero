// The relay board over Web Serial, through the CYD's host link
// (cyd/src/main.cpp hostCommand; cnn/board.py is the Python side):
//
//   ?R                  a session starts            =R board
//   ?Q c0 .. c11 bits   one question                =Q match model z ms board again
//   ?X                  the board goes back         =X board
//   ?A digit            a reading is over; the CYD parks the board
//   ?S                  ALL STOP: what the CYD runs stops, the board parks
//   ?F 0|1              FREEZE off or on            =F frozen
//
// And the CYD tells the page what it is doing (cyd/src/main.cpp, "The page
// follows"), in lines starting '!': the screen (!M), every question it
// asks (!Q), FREEZE (!F), ALL STOP (!S), each screen's state (!G), and a
// CNN reading of its own (!N, !C, !E). Every other line is its log.
import { type Ask, build, litCount, nodeSteps, weightSteps } from "./net.ts";
import { type BoardModel, Stopped } from "./sources.ts";

// The USB serial bridges a CYD may carry. The browser's list shows only
// these, so Windows' Bluetooth serial ports stay out of it.
const BRIDGES = [
  0x1a86, // WCH: CH340, CH9102
  0x10c4, // Silicon Labs: CP210x
  0x0403, // FTDI
  0x303a, // Espressif: an ESP32-S3's own USB
];

interface Waiter {
  prefix: string;
  resolve: (fields: string[]) => void;
  reject: (e: Error) => void;
  timer: ReturnType<typeof setTimeout>;
}

export class RelayLink {
  asked = 0;
  disagreed = 0; // answers that differed from the model's
  stopped = false;
  held = false; // frozen: the reading waits between questions, the relays as they are
  boardOk = false; // the CYD found the relay board
  onGone: (() => void) | null = null; // the port closed under us: unplugged
  onStop: (() => void) | null = null; // ALL STOP on the CYD
  onMode: ((screen: string) => void) | null = null; // !M: MODE on the CYD
  onFreeze: ((on: boolean) => void) | null = null; // !F
  onQuestion: ((codes: number[], bits: number, match: boolean) => void) | null = null; // !Q
  onState: ((words: string[]) => void) | null = null; // !G: a screen's state
  onCnn: ((tag: string, words: string[]) => void) | null = null; // !N !C !E: its own CNN reading
  private gone = false;
  private heard = 0; // lines the CYD has sent
  private closing = false;
  private reader: ReadableStreamDefaultReader<string> | null = null;
  private writer: WritableStreamDefaultWriter<Uint8Array> | null = null;
  private piped: Promise<void> | null = null;
  private waiters: Waiter[] = [];
  private encoder = new TextEncoder();
  private port: SerialPort;
  private log: (line: string) => void;

  private constructor(port: SerialPort, log: (line: string) => void) {
    this.port = port;
    this.log = log;
  }

  // Why this page can't reach a serial port, or null if it can.
  static unsupported(): string | null {
    if ((navigator as Partial<Navigator>).serial) return null;
    if (!window.isSecureContext)
      return `Web Serial only works on a secure page: open http://localhost:${location.port} rather than ${location.host}.`;
    const browser = / Firefox\//.test(navigator.userAgent) ? "Firefox" : "This browser";
    return `${browser} has no Web Serial, so it can't reach the CYD. Open ${location.origin} in Chrome or Edge.`;
  }

  // Ask the user for the CYD's port (this must follow a click), open it and
  // start a session; `step` hears how far it has got.
  static async connect(log: (line: string) => void, step: (note: string) => void): Promise<RelayLink> {
    const port = await navigator.serial.requestPort({ filters: BRIDGES.map((usbVendorId) => ({ usbVendorId })) });
    step("opening the port...");
    await port.open({ baudRate: 115200 });
    // DTR and RTS drive the ESP32's IO0 and EN. The browser may raise them
    // one after the other as it opens the port, which can leave the ESP32 in
    // reset or in its bootloader, silent; released together, it runs.
    await port.setSignals({ dataTerminalReady: false, requestToSend: false }).catch(() => {});
    const link = new RelayLink(port, log);
    link.listen();
    const waiting = (s: number) => step(`the port is open: waiting for the CYD to answer, ${s} s...`);
    try {
      try {
        await link.begin(4000, waiting);
      } catch (e) {
        if (link.gone) throw e;
        // Still silent: reset it, as its RST button does (RTS pulls EN low).
        log("no answer: resetting the CYD");
        step("no answer: resetting the CYD...");
        await link.reset().catch(() => {});
        await link.begin(36_000, (s) => waiting(s + 4));
      }
      return link;
    } catch {
      await link.close();
      throw new Error(
        link.heard
          ? "The port opened and the CYD talks, but it didn't answer ?R in 40 s. It needs the firmware " +
              "with the host link (cyd/): flash it, then connect again."
          : "The port opened, but the CYD said nothing in 40 s, even after a reset. Press its RST " +
              "button and connect again; if it still says nothing, check it's the CYD's port.",
      );
    }
  }

  // A link with no port, fed the CYD's lines by hand: the page checked
  // against a recorded session (the shell's window.__cyd, in development).
  static fake(log: (line: string) => void): RelayLink {
    const l = new RelayLink(null as unknown as SerialPort, log);
    l.boardOk = true;
    return l;
  }

  feed(line: string) {
    if (line.trim()) this.dispatch(line.trim());
  }

  private async reset() {
    await this.port.setSignals({ dataTerminalReady: false, requestToSend: true });
    await new Promise((r) => setTimeout(r, 100));
    await this.port.setSignals({ requestToSend: false });
  }

  // A session, or a reading, starts: the CYD forgets what the board holds (a
  // button pressed on its screen may have changed it) and says whether a
  // board answers. Opening the port can reset the ESP32, and a board it has
  // just found is calibrated for ~7 s first, so keep asking for `patience` ms.
  async begin(patience: number, waiting?: (s: number) => void): Promise<boolean> {
    const t0 = Date.now();
    for (;;) {
      try {
        const [board] = await this.command("R", "=R", 2000);
        this.boardOk = board === "1";
        return this.boardOk;
      } catch (e) {
        if (this.gone || Date.now() - t0 >= patience) throw e;
        waiting?.(Math.round((Date.now() - t0) / 1000));
      }
    }
  }

  private listen() {
    const decoder = new TextDecoderStream();
    this.piped = this.port.readable!.pipeTo(decoder.writable as WritableStream<Uint8Array>).catch(() => {});
    this.reader = decoder.readable.getReader();
    this.writer = this.port.writable!.getWriter();
    (async () => {
      let buffer = "";
      for (;;) {
        const { value, done } = await this.reader!.read().catch(() => ({ value: "", done: true }));
        if (done) break;
        buffer += value;
        let i;
        while ((i = buffer.indexOf("\n")) >= 0) {
          const line = buffer.slice(0, i).trim();
          buffer = buffer.slice(i + 1);
          if (line) this.dispatch(line);
        }
      }
      this.gone = true;
      for (const w of this.waiters.splice(0)) {
        clearTimeout(w.timer);
        w.reject(new Error("the CYD went away"));
      }
      if (this.closing) return;
      await this.release(); // so the port opens again once plugged back in
      this.onGone?.();
    })();
  }

  private async release() {
    await this.reader?.cancel().catch(() => {});
    await this.piped;
    this.writer?.releaseLock();
    await this.port.close().catch(() => {});
  }

  private dispatch(line: string) {
    this.heard++;
    if (line[0] === "!") {
      const [tag, ...words] = line.slice(1).trim().split(/\s+/);
      if (tag === "S") {
        this.stopped = true;
        this.onStop?.();
      } else if (tag === "M") this.onMode?.(words[0]);
      else if (tag === "F") this.onFreeze?.(words[0] === "1");
      else if (tag === "Q") {
        const v = words.map(Number);
        this.onQuestion?.(v.slice(0, 12), v[12], v[13] === 1);
      } else if (tag === "G") this.onState?.(words);
      else if (tag === "N" || tag === "C" || tag === "E") this.onCnn?.(tag, words);
      return;
    }
    if (!line.startsWith("=")) {
      this.log(line);
      return;
    }
    const at = this.waiters.findIndex((w) => line.startsWith(w.prefix));
    if (at < 0) return; // a late answer to a question given up on
    const [w] = this.waiters.splice(at, 1);
    clearTimeout(w.timer);
    w.resolve(line.split(/\s+/).slice(1));
  }

  private command(text: string, prefix: string, timeout: number): Promise<string[]> {
    if (this.gone) return Promise.reject(new Error("the CYD went away"));
    return new Promise<string[]>((resolve, reject) => {
      const w: Waiter = {
        prefix,
        resolve,
        reject,
        timer: setTimeout(() => {
          this.waiters = this.waiters.filter((x) => x !== w);
          reject(new Error(`the CYD did not answer ?${text.split(" ")[0]}`));
        }, timeout),
      };
      this.waiters.push(w);
      this.writer!.write(this.encoder.encode(`?${text}\n`)).catch((e) => {
        clearTimeout(w.timer);
        this.waiters = this.waiters.filter((x) => x !== w);
        reject(e);
      });
    });
  }

  // A line the CYD answers nothing to: ?A and ?F.
  tell(text: string) {
    if (!this.gone && this.writer) this.writer.write(this.encoder.encode(`?${text}\n`)).catch(() => {});
  }

  // ALL STOP: this reading stops at its next question, and the CYD stops
  // what it runs and parks the board (its "=S" answer is not waited for).
  allStop() {
    this.stopped = true;
    this.tell("S");
  }

  // FREEZE on the CYD: what it runs holds, the relays as they are.
  freeze(on: boolean) {
    this.tell(`F ${on ? 1 : 0}`);
  }

  // A key of the CYD's serial monitor: its buttons, from the page.
  key(c: string) {
    if (!this.gone && this.writer) this.writer.write(this.encoder.encode(c)).catch(() => {});
  }

  // The network's questions, on the relays. With a board model, the bias is
  // moved by the drift for the number of inputs lit, so the board flips
  // where the model does (round(mu) - 1 steps).
  ask(drift: BoardModel | null): Ask {
    return async (ne, bits, b) => {
      while (this.held && !this.stopped && !this.gone) await new Promise((r) => setTimeout(r, 50));
      if (this.stopped) throw new Stopped();
      const lit = litCount(bits);
      const size = weightSteps(ne).reduce((t, w, i) => t + ((bits >> i) & 1 ? Math.abs(w) : 0), 0);
      const shift = !drift ? 0
        : drift.gain ? Math.round(drift.gain.a * size + drift.gain.b * lit + drift.gain.c) - 1
        : Math.round(drift.mu[lit]) - 1;
      const c = build(weightSteps(ne), 16 * b + 8 + shift);
      const [match, , z, , ok] = await this.command(`Q ${c.join(" ")} ${bits}`, "=Q", 5000);
      if (ok !== "1") throw new Error("the relay board stopped answering");
      const model = nodeSteps(ne, bits, b);
      if (Number(z) - shift !== model) throw new Error(`the CYD sums ${z}, the model ${model + shift}`);
      this.asked++;
      if ((match === "1") !== model > 0) this.disagreed++;
      return match === "1";
    };
  }

  async close() {
    this.closing = true;
    try {
      await this.command("X", "=X", 1000);
    } catch {
      // gone already
    }
    await this.release();
  }
}
