// Who made it, and where the rest of it lives.
import Link from "next/link";
import { REPO, repoFile } from "@/lib/site/chapters";
import s from "./footer.module.css";

export default function Footer() {
  return (
    <footer className={s.footer}>
      <div className={`wrap ${s.cols}`}>
        <div className={s.who}>
          <div className={s.mark}>
            Neuron<span>Zero</span>
          </div>
          <p className="small">
            Made by <strong>Gavin Tan</strong> (
            <a className="inline" href="https://github.com/GavinnnTann">
              @GavinnnTann
            </a>
            ) for <em>Design of Intelligent Digital Integrated Circuits and Systems</em> at SUTD.
          </p>
        </div>
        <ul className={s.links}>
          <li>
            <a className="inline" href={REPO}>
              The code, on GitHub
            </a>
          </li>
          <li>
            <a className="inline" href={repoFile("docs/details.md")}>
              The project in detail
            </a>
          </li>
          <li>
            <a className="inline" href={repoFile("docs/repeatability_report.md")}>
              Is the relay computation repeatable?
            </a>
          </li>
          <li>
            <Link className="inline" href="/lab">
              The lab
            </Link>
          </li>
        </ul>
        <p className={`small ${s.legal}`}>
          <a className="inline" href={repoFile("LICENSE")}>
            MIT licence
          </a>
          . The MNIST digits come from the{" "}
          <a className="inline" href="https://yann.lecun.com/exdb/mnist/">
            MNIST database
          </a>{" "}
          (LeCun, Cortes and Burges) and keep its own terms, CC BY-SA 3.0. Designed to GDS; the chip has not been
          fabricated.
        </p>
      </div>
    </footer>
  );
}
