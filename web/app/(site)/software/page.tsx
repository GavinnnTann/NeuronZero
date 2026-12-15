import type { Metadata } from "next";
import { ChapterHead, ChapterNav, LabLink, LabLinks, Section, Split } from "@/components/site/Chapter";
import { CnnChart, DetectorChart } from "@/components/site/charts/SoftwareCharts";
import { Figure, Gallery } from "@/components/site/Figure";
import Video, { VideoPair } from "@/components/site/Video";
import { repoFile } from "@/lib/site/chapters";

export const metadata: Metadata = {
  title: "The model, in PyTorch",
  description: "The neuron trained as ten digit detectors, as pilots for Snake and Flappy Bird, and as every weighted sum of a CNN: the reference every other build is checked against.",
};

export default function Software() {
  return (
    <>
      <ChapterHead
        title="The model, in PyTorch"
        lede={
          <>
            Every other build is checked against this one. The neuron is trained as a detector for each digit, as the pilot for Snake and Flappy Bird,
            and as every weighted sum of a small CNN. A desktop twin of the relay board runs the same numbers, relay by relay.
          </>
        }
        stats={[
          { value: "90.7%", label: "mean accuracy of the ten digit detectors on nine features; 82.7% on 3x3 pixels", from: "MNIST test set, balanced" },
          { value: "92.2%", label: "MNIST for the 12 × 12 CNN that first ran on the relays, one weighted sum at a time", from: "cnn/train.py" },
          { value: "69", label: "programs shipped, every one an integer neuron with 4-bit weights", from: "asic/weight_study.py" },
        ]}
      />

      <Section id="learn" title="What one neuron can learn">
        <Split aside={<Figure name="twin-zero" priority />}>
          <p>
            A &ldquo;0&rdquo; in a 3x3 raster is a ring: a border of lit pixels around a dark centre. That rule is linearly separable, which is
            exactly why a single neuron, and so a single bank of nine relays, is enough hardware for it.
          </p>
          <p>
            Trained, the border weights come out positive, the centre negative, and the bias sets how much of the ring has to be there. There is no
            sigmoid in any of the hardware: a sigmoid is above one half exactly when its input is above zero, so every build only has to take the
            sign of <strong>w · x + b</strong>.
          </p>
          <p>
            The weights end up on 8-bit digital potentiometers, so training rounds them to multiples of 16 steps, keeps them within 112 steps of
            zero, and leaves no input within 8 steps of the threshold. That margin is what lets the relays get it right.
          </p>
        </Split>
      </Section>

      <Section
        id="detectors"
        title="Ten detectors, two kinds of input"
        intro={
          <>
            <p>
              On 3x3 pixels most of what a detector loses is resolution, not the neuron: the commonest handwritten &ldquo;2&rdquo; and
              &ldquo;3&rdquo; land on exactly the same nine pixels. So the second input mode spends the same nine relays on measurements instead:
              a loop in the top half and in the bottom half, an opening on each side, where the ink&apos;s weight sits, how many strokes cross the
              centre, and two densities.
            </p>
          </>
        }
      >
        <DetectorChart />
      </Section>

      <Section
        id="cnn"
        title="A CNN, one question at a time"
        intro={
          <>
            <p>
              Nine hand-made features cap the touchscreen&apos;s SCAN at 78.6% of MNIST. A convolutional network learns its own, and its first layer is already the
              board&apos;s shape: a 3x3 window is nine inputs. So every window, every hidden neuron and every step of the readout becomes one
              question to the one neuron, about 1,100 a digit for a 12 × 12 drawing. Between questions the host only carries answers from one layer
              to the next.
            </p>
          </>
        }
      >
        <Split
          even
          aside={<Figure name="lab-reading" caption="The lab reading a 5: every cell is one question to one relay neuron, and the window shows the one being asked." />}
        >
          <h3>Four ideas make it fit</h3>
          <ul>
            <li>
              <strong>Nine inputs a neuron.</strong> Training prunes each dense neuron, epoch by epoch, to its nine largest weights.
            </li>
            <li>
              <strong>Batch norm folds into the bias.</strong> Followed by a step, it is just a threshold, so every weight stays an integer from −7
              to +7.
            </li>
            <li>
              <strong>Pooling is an OR,</strong> so a window stops at the first yes.
            </li>
            <li>
              <strong>The readout raises the bar.</strong> MATCH only says whether a sum clears the bias, so the bias is raised and lowered by
              halves until one digit is left: the arg-max, in about 11 questions.
            </li>
          </ul>
        </Split>
        <div style={{ marginTop: 40 }}>
          <CnnChart />
        </div>
        <LabLinks>
          <LabLink tab="cnn" title="Read a digit in the lab">
            Draw a digit and watch the relay CNN ask its questions, layer by layer, in 3D.
          </LabLink>
          <LabLink tab="scan" title="Run SCAN">
            Ten digit programs take turns on the pots, then settle any tie head to head.
          </LabLink>
        </LabLinks>
      </Section>

      <Section
        id="twin"
        title="The desktop twin"
        intro={
          <>
            <p>
              <code>python main.py</code> opens a digital twin of the relay board: the neuron, its relays firing in order, the Verilog it becomes,
              and every implementation checked against all 512 inputs. <code>python main.py --self-test</code> checks everything that needs no
              hardware. The same neuron plays Snake and Flappy Bird, deciding every move.
            </p>
          </>
        }
      >
        <Gallery
          label="The desktop twin"
          columns={3}
          crop
          items={[{ name: "twin-relays" }, { name: "twin-verify" }, { name: "twin-features" }, { name: "twin-snake" }, { name: "twin-flappy" }, { name: "twin-bench" }]}
        />
        <VideoPair>
          <Video slot="snake" title="NeuronZero Snake full run" poster="twin-snake">
            Snake, uncut: the neuron decides every move.
          </Video>
          <Video slot="flappy" title="NeuronZero Flappy Bird full run" poster="twin-flappy">
            Flappy Bird, uncut: the neuron decides every frame.
          </Video>
        </VideoPair>
        <LabLinks>
          <LabLink tab="snake" title="Play Snake in the lab">
            For each move the neuron weighs safe, gain and tidy for left, straight and right: two questions a move.
          </LabLink>
          <LabLink tab="flappy" title="Play Flappy Bird in the lab">
            Each frame, nine facts about the bird and the pipe ahead go in, and MATCH is a flap.
          </LabLink>
        </LabLinks>
        <p className="small" style={{ marginTop: 24, color: "var(--dim)" }}>
          The full write-up: <a className="inline" href={repoFile("docs/details.md")}>docs/details.md</a> and{" "}
          <a className="inline" href={repoFile("cnn/README.md")}>cnn/README.md</a>.
        </p>
      </Section>

      <ChapterNav href="/software" />
    </>
  );
}
