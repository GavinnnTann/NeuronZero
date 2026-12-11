"use client";
// Pictures: a figure, or a gallery of them, each opening full size in a
// lightbox (a native dialog: Escape closes it, focus stays inside, and the
// arrow keys step through the gallery).
import { useEffect, useRef, useState } from "react";
import { pic, type Pic, type PicName } from "@/lib/site/images";
import s from "./figure.module.css";

type Tone = "dark" | "plate" | "clear"; // a screenshot, a white plate, a render on the page

interface FigureProps {
  name: PicName;
  tone?: Tone;
  caption?: string; // in place of the picture's own
  priority?: boolean; // the first picture on a page: load it at once
  sizes?: string;
  className?: string;
}

function Img({ p, priority, sizes }: { p: Pic; priority?: boolean; sizes?: string }) {
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={p.small}
      srcSet={`${p.small} ${p.sw}w, ${p.src} ${p.w}w`}
      sizes={sizes ?? "(max-width: 860px) 100vw, 640px"}
      width={p.w}
      height={p.h}
      alt={p.alt}
      loading={priority ? "eager" : "lazy"}
      fetchPriority={priority ? "high" : undefined}
      decoding="async"
    />
  );
}

export function Figure({ name, tone = "dark", caption, priority, sizes, className }: FigureProps) {
  const p = pic(name);
  const [open, setOpen] = useState(false);
  return (
    <figure className={`${s.figure} ${className ?? ""}`}>
      <button type="button" className={`${s.frame} ${s[tone]}`} onClick={() => setOpen(true)} aria-label={`Open full size: ${p.alt}`}>
        <Img p={p} priority={priority} sizes={sizes} />
      </button>
      <figcaption className={s.caption}>{caption ?? p.caption}</figcaption>
      {open && <Lightbox items={[{ p, caption: caption ?? p.caption, tone }]} start={0} onClose={() => setOpen(false)} />}
    </figure>
  );
}

export interface GalleryItem {
  name: PicName;
  tone?: Tone;
  caption?: string;
}

// crop: every thumbnail the same shape, cut from the top; the lightbox
// still shows the whole picture.
export function Gallery({ items, columns = 3, label, crop }: { items: GalleryItem[]; columns?: 2 | 3 | 4; label: string; crop?: boolean }) {
  const [at, setAt] = useState<number | null>(null);
  const full = items.map((it) => ({ p: pic(it.name), caption: it.caption ?? pic(it.name).caption, tone: it.tone ?? "dark" }));
  return (
    <div className={`${s.gallery} ${s[`c${columns}`]} ${crop ? s.crop : ""}`} role="list" aria-label={label}>
      {full.map((it, i) => (
        <figure key={it.p.name} className={s.figure} role="listitem">
          <button type="button" className={`${s.frame} ${s[it.tone]}`} onClick={() => setAt(i)} aria-label={`Open full size: ${it.p.alt}`}>
            <Img p={it.p} sizes={`(max-width: 640px) 100vw, (max-width: 1100px) 50vw, ${Math.round(1200 / columns)}px`} />
          </button>
          <figcaption className={s.caption}>{it.caption}</figcaption>
        </figure>
      ))}
      {at !== null && <Lightbox items={full} start={at} onClose={() => setAt(null)} />}
    </div>
  );
}

function Lightbox({ items, start, onClose }: { items: { p: Pic; caption: string; tone: Tone }[]; start: number; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const closer = useRef(onClose);
  const [i, setI] = useState(start);
  const many = items.length > 1;
  const it = items[i];

  useEffect(() => {
    closer.current = onClose;
  });

  // Open once, as a modal; whatever closes it (Escape, Close, the backdrop)
  // tells the figure.
  useEffect(() => {
    const d = dialog.current!;
    if (!d.open) d.showModal();
    const closed = () => closer.current();
    d.addEventListener("close", closed);
    return () => d.removeEventListener("close", closed);
  }, []);

  const step = (by: number) => setI((v) => (v + by + items.length) % items.length);

  return (
    <dialog
      ref={dialog}
      className={s.lightbox}
      aria-label={it.caption}
      onKeyDown={(e) => {
        if (!many) return;
        if (e.key === "ArrowRight") step(1);
        if (e.key === "ArrowLeft") step(-1);
      }}
      onClick={(e) => {
        if (e.target === dialog.current) dialog.current.close(); // the backdrop
      }}
    >
      <div className={s.box}>
        <div className={`${s.big} ${s[it.tone]}`}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={it.p.src} width={it.p.w} height={it.p.h} alt={it.p.alt} />
        </div>
        <div className={s.bar}>
          <p className={s.boxCaption}>
            {it.caption}
            {many && <span className={s.count}> {i + 1} of {items.length}</span>}
          </p>
          <div className={s.controls}>
            {many && (
              <>
                <button type="button" className="btn btn-secondary" onClick={() => step(-1)}>
                  Previous
                </button>
                <button type="button" className="btn btn-secondary" onClick={() => step(1)}>
                  Next
                </button>
              </>
            )}
            <button type="button" className="btn btn-primary" onClick={() => dialog.current?.close()} autoFocus>
              Close
            </button>
          </div>
        </div>
      </div>
    </dialog>
  );
}
