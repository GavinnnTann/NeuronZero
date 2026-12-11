import type { Metadata, Viewport } from "next";
import { Archivo } from "next/font/google";
import "./globals.css";

// Archivo, self-hosted: one variable family, its width axis doing the work of
// a second face. The lab keeps its system font; the project's pages use this.
const archivo = Archivo({ subsets: ["latin"], axes: ["wdth"], variable: "--font-archivo", display: "swap" });

export const metadata: Metadata = {
  metadataBase: new URL("https://neuronzero.vercel.app"),
  title: {
    default: "NeuronZero: one artificial neuron, built five ways",
    template: "%s | NeuronZero",
  },
  description:
    "One neuron with nine inputs, built in PyTorch, LTspice, nineteen clicking relays, an FPGA and a CMOS chip, each checked against all 512 inputs. Try it in the browser.",
  openGraph: {
    title: "NeuronZero: one artificial neuron, built five ways",
    description: "From clicking relays to a CMOS chip: the same neuron in five substrates, and a lab to try it in.",
    url: "/",
    siteName: "NeuronZero",
    type: "website",
  },
};

export const viewport: Viewport = {
  themeColor: "#0b0f24",
  colorScheme: "dark",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={archivo.variable}>
      <body>{children}</body>
    </html>
  );
}
