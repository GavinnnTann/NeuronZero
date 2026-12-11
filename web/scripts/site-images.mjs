// The showcase's pictures, from the figures the repository already tracks:
// each one resized and saved as WebP in public/site/, a full size for the
// lightbox and a small one for the page. The chip renders have their white
// background taken out (colour to alpha), so they sit on the page's navy.
//
//   node scripts/site-images.mjs     (from web/; uses the sharp Next installs)
//
// It also writes lib/site/images.json: each picture's path and size, which
// lib/site/images.ts reads for the page's width and height attributes.
import fs from "node:fs";
import path from "node:path";
import sharp from "sharp";

const ROOT = path.resolve(import.meta.dirname, "..", "..");
const OUT = path.resolve(import.meta.dirname, "..", "public", "site");
const MANIFEST = path.resolve(import.meta.dirname, "..", "lib", "site", "images.json");

// name, source (from the repository root), options:
//   max   - the full size's width cap (default 1600)
//   erase - [left, top, width, height] painted white first (a render's legend)
//   crop  - [left, top, width, height] in source pixels, before resizing
//   alpha - take the white background out
//   q     - WebP quality (default 80; screenshots get more, for their text)
const JOBS = [
  // The relay board, photographed
  ["front", "docs/photos/front.jpg", { q: 78 }],
  ["top", "docs/photos/top.jpg", { q: 72 }],
  ["side", "docs/photos/side.jpg", { q: 78 }],
  ["board", "docs/photos/board.jpg", { q: 72 }],
  ["power", "docs/photos/power.jpg", { q: 78 }],
  ["nameplate", "docs/photos/nameplate.jpg", { q: 78 }],
  // Altium
  ["pcb-3d", "Report/07_3d/altium_pcb_3d_detail.png", { q: 82 }],
  ["altium-schematic", "Report/03_altium/altium_schematic.png", { q: 82 }],
  ["altium-pcb", "Report/03_altium/altium_pcb_placement.png", { q: 80 }],
  // The Python twin and the CNN viewers
  ["twin-zero", "Report/01_python_simulation/app/01_overview_zero_detected.png", { q: 86 }],
  ["twin-relays", "Report/01_python_simulation/app/04_relay_hardware_tab_firing.png", { q: 86 }],
  ["twin-fpga", "Report/01_python_simulation/app/05_fpga_tab.png", { q: 86 }],
  ["twin-verify", "Report/01_python_simulation/app/06_verification_tab.png", { q: 86 }],
  ["twin-snake", "Report/01_python_simulation/app/07_snake_tab.png", { q: 86 }],
  ["twin-flappy", "Report/01_python_simulation/app/08_flappy_tab.png", { q: 86 }],
  ["twin-features", "Report/01_python_simulation/app/11_nine_features_mode.png", { q: 86 }],
  ["twin-bench", "Report/01_python_simulation/relay_board_twin/bench_2.png", { q: 86 }],
  ["lab-reading", "web/img/reading.png", { q: 86 }],
  // LTspice
  ["ltspice-schematic", "Report/02_ltspice/schematic/schematic_0_overview.png", { q: 86 }],
  ["ltspice-weights", "Report/02_ltspice/schematic/schematic_1_weights.png", { q: 86 }],
  ["ltspice-wave-0", "Report/02_ltspice/waveforms/digit_0.png", { q: 86 }],
  ["ltspice-wave-7", "Report/02_ltspice/waveforms/digit_7.png", { q: 86 }],
  ["build-weights", "Report/03_altium/build_schematic_python/sheet4_weights.png", { q: 86 }],
  ["schematics-compared", "Report/06_comparison/schematics_ltspice_altium_cadence.png", { q: 76, max: 1300 }],
  // The FPGA
  ["fpga-neuron", "Report/04_fpga_vivado/relay_neuron/device/device_modules_zoom.png", { q: 86 }],
  ["fpga-emulator", "Report/04_fpga_vivado/cyd_emulator/device/device_modules.png", { q: 86 }],
  ["fpga-relay-timing", "fpga_cyd/img/relay_timing.png", { q: 86 }],
  // The chip
  // The renders' own legends are painted out (erase): the page names the layers.
  ["chip-3d", "Report/07_3d/nz_chip_3d.png", { alpha: true, erase: [0, 0, 1010, 272], crop: [300, 280, 1800, 1320], q: 74, max: 1400 }],
  ["neuron-3d", "Report/07_3d/nz_neuron_3d.png", { alpha: true, erase: [0, 0, 600, 575], crop: [250, 280, 1800, 1220], q: 74, max: 1400 }],
  ["neuron-3d-zoom", "Report/07_3d/nz_neuron_3d_zoom.png", { alpha: true, erase: [0, 0, 450, 312], crop: [300, 100, 1700, 1400], q: 76, max: 1300 }],
  ["chip-virtuoso", "asic/virtuoso/img/nz_chip_virtuoso.png", { q: 72, max: 1400 }],
  ["chip-virtuoso-zoom", "asic/virtuoso/img/nz_chip_virtuoso_zoom.png", { q: 70, max: 1300 }],
  ["neuron-virtuoso", "asic/virtuoso/img/nz_neuron_virtuoso.png", { q: 68, max: 1100 }],
  ["neuron-blocks", "Report/05_asic_cadence/neuron/03_place_route/innovus_placement_by_block.png", { q: 82, max: 1200 }],
  ["chip-pinout", "Report/05_asic_cadence/chip/pinout/nz_chip_pinout.png", { q: 86 }],
  ["spectre", "asic/virtuoso/img/spectre_transient_postlayout.png", { q: 86 }],
  ["chip-wave", "asic/chip/img/chip_wave_pnr.png", { q: 86 }],
  ["weight-study", "asic/neuron/img/p1_programs.png", { q: 86 }],
  // The lab's thirteen screens, mid-run (web/img/lab/: the lab at 1280 x 650,
  // the model answering at x4, each screen started and left a few seconds).
  ...["cnn", "scan", "pixels", "features", "snake", "flappy", "life", "conv", "learn", "xor", "ttt", "four", "maze"].map(
    (id) => [`lab-${id}`, `web/img/lab/${id}.webp`, { q: 84, max: 960 }],
  ),
];

const SMALL = 720; // the page's size; the full size is for the lightbox

// Colour to alpha against white: each pixel keeps the least alpha that,
// laid over white, gives its colour back. Anti-aliased edges lose their
// white fringe instead of keeping it.
async function whiteToAlpha(img) {
  const { data, info } = await img.ensureAlpha().raw().toBuffer({ resolveWithObject: true });
  for (let i = 0; i < data.length; i += 4) {
    const r = data[i], g = data[i + 1], b = data[i + 2];
    const a = Math.max(255 - r, 255 - g, 255 - b) / 255;
    if (a <= 0.004) {
      data[i + 3] = 0;
      continue;
    }
    for (let k = 0; k < 3; k++) data[i + k] = Math.round(255 - (255 - data[i + k]) / a);
    data[i + 3] = Math.round(a * 255);
  }
  return sharp(data, { raw: { width: info.width, height: info.height, channels: 4 } });
}

fs.mkdirSync(OUT, { recursive: true });
const manifest = {};
let total = 0;
for (const [name, src, opt = {}] of JOBS) {
  const file = path.join(ROOT, src);
  let img = sharp(file);
  if (opt.erase) {
    const [x, y, w, h] = opt.erase;
    const white = Buffer.from(`<svg width="${w}" height="${h}"><rect width="100%" height="100%" fill="#fff"/></svg>`);
    img = sharp(await img.composite([{ input: white, left: x, top: y }]).png().toBuffer());
  }
  if (opt.crop) {
    const [left, top, width, height] = opt.crop;
    img = sharp(await img.extract({ left, top, width, height }).toBuffer());
  }
  if (opt.alpha) img = await whiteToAlpha(img);
  const base = await img.png().toBuffer();
  const meta = await sharp(base).metadata();
  const max = opt.max ?? 1600;
  const w = Math.min(meta.width, max);
  const h = Math.round((meta.height * w) / meta.width);
  const q = opt.q ?? 80;
  const full = await sharp(base).resize({ width: w }).webp({ quality: q, alphaQuality: 90, effort: 6 }).toBuffer();
  const sw = Math.min(w, SMALL);
  const small = await sharp(base).resize({ width: sw }).webp({ quality: q, alphaQuality: 90, effort: 6 }).toBuffer();
  fs.writeFileSync(path.join(OUT, `${name}.webp`), full);
  fs.writeFileSync(path.join(OUT, `${name}.sm.webp`), small);
  total += full.length + small.length;
  manifest[name] = { src: `/site/${name}.webp`, small: `/site/${name}.sm.webp`, w, h, sw, sh: Math.round((h * sw) / w), from: src };
  console.log(`${name.padEnd(22)} ${String(w).padStart(5)}x${String(h).padEnd(5)} ${String(Math.round(full.length / 1024)).padStart(4)} KB  (${Math.round(small.length / 1024)} KB small)`);
}

// The social preview: the board mid-reading, 1200 x 630.
const og = await sharp(path.join(ROOT, "docs/photos/front.jpg"))
  .extract({ left: 0, top: 150, width: 1600, height: 840 })
  .resize(1200, 630)
  .jpeg({ quality: 82, mozjpeg: true })
  .toBuffer();
fs.writeFileSync(path.resolve(import.meta.dirname, "..", "app", "opengraph-image.jpg"), og);

fs.writeFileSync(MANIFEST, JSON.stringify(manifest, null, 1) + "\n");
console.log(`\n${JOBS.length} pictures, ${Math.round(total / 1024)} KB in all; social preview ${Math.round(og.length / 1024)} KB`);
