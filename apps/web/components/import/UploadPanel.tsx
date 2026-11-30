"use client";

import { motion } from "motion/react";
import { Counter } from "@/components/ui/Counter";
import type { UploadProgress } from "@/lib/import/client";
import type { ImportProgress } from "@/lib/import/types";

const bytes = (n: number) => (n >= 1e9 ? `${(n / 1e9).toFixed(2)} GB` : `${Math.max(0.1, n / 1e6).toFixed(1)} MB`);

function Bar({ value, tone = "bg-fg" }: { value: number; tone?: string }) {
  return (
    <div className="h-1.5 overflow-hidden rounded-full bg-fg/[0.08]">
      <motion.div
        className={`h-full rounded-full ${tone}`}
        initial={false}
        animate={{ width: `${Math.round(Math.min(1, Math.max(0, value)) * 100)}%` }}
        transition={{ type: "spring", duration: 0.5, bounce: 0 }}
      />
    </div>
  );
}

export function UploadPanel({ progress, server }: { progress: UploadProgress; server: ImportProgress | null }) {
  const uploaded = progress.bytes ? progress.sentBytes / progress.bytes : 0;
  const decoded = server && server.photos ? server.decoded / server.photos : 0;
  return (
    <section className="glass rounded-[1.6rem] p-5 sm:p-8" aria-live="polite">
      <p className="eyebrow">Importing</p>
      <h2 className="font-display mt-3 text-[2.15rem] leading-none tracking-[-0.035em] sm:text-[2.6rem]">
        <Counter value={progress.sent} /> <span className="text-fg-faint">of {progress.files} photos</span>
      </h2>
      <div className="mt-6 space-y-5">
        <div>
          <div className="mb-2 flex justify-between text-[0.8rem]">
            <span>Uploading</span>
            <span className="font-mono tabular text-fg-muted">
              {bytes(progress.sentBytes)} of {bytes(progress.bytes)}
            </span>
          </div>
          <Bar value={uploaded} />
        </div>
        <div>
          <div className="mb-2 flex justify-between text-[0.8rem]">
            <span>Reading time, GPS, and exposure</span>
            <span className="font-mono tabular text-fg-muted">
              {server ? `${server.decoded} of ${progress.files}` : "waiting"}
            </span>
          </div>
          <Bar value={decoded} tone="bg-accent" />
        </div>
      </div>
      <p className="mt-6 text-[0.8rem] leading-relaxed text-fg-faint">
        Next, Understory groups the photos into plants and asks the vision model for a suggestion per plant. You can start
        reviewing while it works.
      </p>
      {progress.skipped.length ? (
        <p className="mt-3 text-[0.75rem] text-fg-faint">
          Skipped {progress.skipped.length} file{progress.skipped.length === 1 ? "" : "s"} that aren’t photos.
        </p>
      ) : null}
    </section>
  );
}
