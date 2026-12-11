// What every chapter is made of: its head (title, lede, the numbers it
// stands on), its sections, and the way on to the next chapter or the lab.
import Link from "next/link";
import { CHAPTERS } from "@/lib/site/chapters";
import { labHref, type Source, type Tab } from "@/lib/screens";
import s from "./chapter.module.css";

export interface StatProps {
  value: string;
  label: string;
  from: string; // where the number comes from
}

export function Stats({ items }: { items: StatProps[] }) {
  return (
    <dl className={s.stats}>
      {items.map((it) => (
        <div key={it.label} className={s.stat}>
          <dt className={s.statLabel}>{it.label}</dt>
          <dd className={s.statValue}>{it.value}</dd>
          <dd className={s.statFrom}>{it.from}</dd>
        </div>
      ))}
    </dl>
  );
}

export function ChapterHead({ title, lede, stats, children }: { title: string; lede: React.ReactNode; stats?: StatProps[]; children?: React.ReactNode }) {
  return (
    <header className={`wrap ${s.head}`}>
      <h1 className={s.title}>{title}</h1>
      <p className="lede">{lede}</p>
      {children}
      {stats && <Stats items={stats} />}
    </header>
  );
}

export function Section({ id, title, intro, children, wide }: { id?: string; title: string; intro?: React.ReactNode; children?: React.ReactNode; wide?: boolean }) {
  return (
    <section id={id} className={`wrap ${s.section}`} aria-labelledby={id ? `${id}-h` : undefined}>
      <div className={wide ? s.sectionHeadWide : s.sectionHead}>
        <h2 id={id ? `${id}-h` : undefined}>{title}</h2>
        {intro && <div className={`prose ${s.intro}`}>{intro}</div>}
      </div>
      {children}
    </section>
  );
}

// Text beside a picture or a chart; flip puts the text on the right.
export function Split({ children, aside, flip, even }: { children: React.ReactNode; aside: React.ReactNode; flip?: boolean; even?: boolean }) {
  return (
    <div className={`${s.split} ${flip ? s.flip : ""} ${even ? s.even : ""}`}>
      <div className={`prose ${s.splitText}`}>{children}</div>
      <div className={s.splitAside}>{aside}</div>
    </div>
  );
}

export function LabLink({ tab, source, title, children }: { tab?: Tab; source?: Source; title: string; children: React.ReactNode }) {
  return (
    <Link href={labHref(tab, source)} className={s.labLink}>
      <span className={s.labTitle}>{title}</span>
      <span className={s.labText}>{children}</span>
    </Link>
  );
}

export function LabLinks({ children }: { children: React.ReactNode }) {
  return <div className={s.labLinks}>{children}</div>;
}

// The foot of a chapter: the one before and the one after.
export function ChapterNav({ href }: { href: string }) {
  const i = CHAPTERS.findIndex((c) => c.href === href);
  const before = CHAPTERS[i - 1];
  const next = CHAPTERS[i + 1];
  return (
    <nav className={`wrap ${s.chapterNav}`} aria-label="Chapters, before and after">
      {before ? (
        <Link href={before.href} className={s.navLink}>
          <span className={s.navWhich}>Before this</span>
          <span className={s.navTitle}>{before.title}</span>
        </Link>
      ) : (
        <span />
      )}
      {next ? (
        <Link href={next.href} className={`${s.navLink} ${s.navNext}`}>
          <span className={s.navWhich}>Next</span>
          <span className={s.navTitle}>{next.title}</span>
        </Link>
      ) : (
        <Link href="/lab" className={`${s.navLink} ${s.navNext}`}>
          <span className={s.navWhich}>Next</span>
          <span className={s.navTitle}>Try it in the lab</span>
        </Link>
      )}
    </nav>
  );
}
