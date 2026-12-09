import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "NeuronZero",
  description: "One relay neuron, every screen the CYD has: a CNN, the digit readers, Snake, Flappy Bird, Life and more, lit as the board answers.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
