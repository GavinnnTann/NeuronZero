"use client";
// The header every chapter shares: the wordmark, the chapters as tabs in
// the order the neuron was built, and the way into the lab.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { CHAPTERS } from "@/lib/site/chapters";
import s from "./header.module.css";

export default function Header() {
  const path = usePathname();
  const here = path.replace(/\/$/, "") || "/";
  const row = useRef<HTMLUListElement>(null);

  // On a narrow screen the tabs scroll sideways: keep the open one in view.
  useEffect(() => {
    const on = row.current?.querySelector<HTMLElement>("[aria-current='page']");
    on?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [here]);

  return (
    <header className={s.header}>
      <div className={`wrap ${s.bar}`}>
        <Link href="/" className={s.mark} aria-label="NeuronZero, the overview">
          Neuron<span>Zero</span>
        </Link>
        <nav className={s.nav} aria-label="Chapters">
          <ul ref={row}>
            {CHAPTERS.map((c) => (
              <li key={c.href}>
                <Link href={c.href} aria-current={here === c.href ? "page" : undefined} className={s.tab}>
                  {c.tab}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <Link href="/lab" className={`btn btn-primary ${s.lab}`}>
          Open the lab
        </Link>
      </div>
    </header>
  );
}
