// npm run check: the TypeScript network and sensor against the Python.
// cnn/web_export.py wrote what net.py and the sensor give; this runs the
// same digits and drawings through lib/ and expects the same answers -
// every digit, every question counted, every board millisecond, every
// grid cell.
import { readFileSync } from "node:fs";
import { BoardClock, gridFromRows, modelAsk, parseNet, run } from "../lib/net.ts";
import { gridOf, type Stroke } from "../lib/sensor.ts";

const load = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const expected = load("./expected.json");
let failures = 0;

for (const [name, want] of Object.entries(expected.networks) as [string, { digit: number; questions: number; ms: number }[]][]) {
  const net = parseNet(name, load(`../public/models/${name}.json`));
  const samples = load(`../public/mnist_${net.grid}.json`).digits as { label: number; rows: string[] }[];
  let same = 0;
  for (let i = 0; i < samples.length; i++) {
    const clock = new BoardClock();
    let questions = 0;
    const r = await run(net, gridFromRows(samples[i].rows, net.grid), modelAsk, (q) => {
      if (q.asked) questions++;
      clock.add(net, q);
    });
    const ok = r.digit === want[i].digit && questions === want[i].questions && clock.ms === want[i].ms;
    same += ok ? 1 : 0;
    if (!ok && failures++ < 5)
      console.log(`  ${name} #${i}: digit ${r.digit}/${want[i].digit}, questions ${questions}/${want[i].questions}, ms ${clock.ms}/${want[i].ms}`);
  }
  console.log(`${name}: ${same}/${samples.length} runs identical to net.py`);
}

const drawings = expected.drawings as Stroke[][];
for (const [g, grids] of Object.entries(expected.sensor) as [string, string[][]][]) {
  const size = Number(g);
  let same = 0;
  drawings.forEach((d, i) => {
    const want = gridFromRows(grids[i], size);
    const got = gridOf(d, size);
    if (want.every((v, j) => v === got[j])) same++;
    else if (failures++ < 5) console.log(`  sensor ${g}: drawing ${i} differs`);
  });
  console.log(`sensor ${g} x ${g}: ${same}/${drawings.length} drawings identical to the Python`);
}

if (failures) {
  console.log(`${failures} differences`);
  process.exit(1);
}
console.log("all identical");
