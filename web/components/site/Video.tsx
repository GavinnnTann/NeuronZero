"use client";
// A YouTube video, once lib/site/videos.ts has its ID; nothing until then.
// It shows the project's own photo with a play button first, and asks
// YouTube (its no-cookie player) for nothing until that is pressed.
import { useState } from "react";
import { pic, type PicName } from "@/lib/site/images";
import { VIDEOS, type VideoSlot } from "@/lib/site/videos";
import s from "./video.module.css";

// Two videos side by side; one above the other on a phone.
export function VideoPair({ children }: { children: React.ReactNode }) {
  return <div className={s.pair}>{children}</div>;
}

export default function Video({ slot, title, poster, children, className }: { slot: VideoSlot; title: string; poster: PicName; children?: React.ReactNode; className?: string }) {
  const id = VIDEOS[slot];
  const [play, setPlay] = useState(false);
  if (!id) return null;
  const p = pic(poster);
  return (
    <figure className={`${s.video} ${className ?? ""}`}>
      <div className={s.screen}>
        {play ? (
          <iframe
            src={`https://www.youtube-nocookie.com/embed/${encodeURIComponent(id)}?autoplay=1&rel=0`}
            title={title}
            allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
            referrerPolicy="strict-origin-when-cross-origin"
            allowFullScreen
          />
        ) : (
          <button type="button" className={s.facade} onClick={() => setPlay(true)}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={p.src} width={p.w} height={p.h} alt="" loading="lazy" decoding="async" />
            <span className={s.play}>
              <svg width="20" height="22" viewBox="0 0 20 22" aria-hidden="true">
                <path d="M2 2 L18 11 L2 20 Z" fill="currentColor" />
              </svg>
              Play the video: {title}
            </span>
          </button>
        )}
      </div>
      {children && <figcaption className={s.caption}>{children}</figcaption>}
    </figure>
  );
}
