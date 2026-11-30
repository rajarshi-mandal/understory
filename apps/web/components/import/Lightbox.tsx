"use client";

import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { displayUrl } from "@/lib/import/client";
import type { ImportPhoto } from "@/lib/import/types";

const COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
const facing = (degrees: number) => COMPASS[Math.round((((degrees % 360) + 360) % 360) / 45) % 8];

export function Lightbox({
  importId,
  photos,
  index,
  onIndex,
  onClose,
}: {
  importId: string;
  photos: ImportPhoto[];
  index: number;
  onIndex: (index: number) => void;
  onClose: () => void;
}) {
  const photo = photos[index];
  const [loaded, setLoaded] = useState<string | null>(null);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" || event.key === " ") onClose();
      else if (event.key === "ArrowRight") onIndex((index + 1) % photos.length);
      else if (event.key === "ArrowLeft") onIndex((index - 1 + photos.length) % photos.length);
      else return;
      event.preventDefault();
      event.stopPropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [index, photos.length, onIndex, onClose]);

  if (!photo) return null;
  const taken = photo.taken ? new Date(photo.taken) : null;
  const caption = [
    photo.heading_deg != null ? `facing ${facing(photo.heading_deg)}` : null,
    taken
      ? `at ${taken.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", second: "2-digit", timeZone: "America/New_York" })} on ${taken.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "America/New_York" })}`
      : null,
  ].filter(Boolean);
  return (
    <motion.div
      className="fixed inset-0 z-[80] flex flex-col bg-[#060b08]/90 backdrop-blur-sm"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      onClick={onClose}
      role="dialog"
      aria-label={`Photo ${index + 1} of ${photos.length}`}
    >
      <div className="relative min-h-0 flex-1">
        <img
          key={photo.id}
          src={displayUrl(importId, photo.id)}
          alt={photo.filename}
          onLoad={() => setLoaded(photo.id)}
          className={`absolute inset-0 m-auto max-h-full max-w-full object-contain p-4 transition-opacity duration-300 sm:p-10 ${
            loaded === photo.id ? "opacity-100" : "opacity-0"
          }`}
        />
        {loaded !== photo.id ? <p className="eyebrow absolute inset-0 grid place-items-center text-white/60 normal-case tracking-[0.04em]">Loading</p> : null}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-5 font-mono text-[0.7rem] text-white/70" onClick={(e) => e.stopPropagation()}>
        <span>{caption.length ? `Taken ${caption.join(" ")}` : null}</span>
        <span className="flex gap-2">
          <button type="button" onClick={() => onIndex((index - 1 + photos.length) % photos.length)} className="h-8 rounded-full border border-white/25 px-3 text-white">
            ←
          </button>
          <button type="button" onClick={() => onIndex((index + 1) % photos.length)} className="h-8 rounded-full border border-white/25 px-3 text-white">
            →
          </button>
          <button type="button" onClick={onClose} className="h-8 rounded-full bg-white px-3 text-[#060b08]">
            Close
          </button>
        </span>
      </div>
    </motion.div>
  );
}
