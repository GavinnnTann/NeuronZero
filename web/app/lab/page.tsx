import type { Metadata } from "next";
import Shell from "@/components/Shell";

export const metadata: Metadata = {
  title: "The lab",
  description:
    "Every screen of the relay board's touchscreen, in the browser: a relay CNN, the digit readers, Snake, Flappy Bird, Life and more, answered by the model, a simulated board, or the relays themselves over Web Serial.",
};

// The lab: every screen the CYD has, as the CYD runs it. With a CYD plugged
// in, it follows the relay board over Web Serial (Chrome or Edge).
export default function Lab() {
  return <Shell />;
}
