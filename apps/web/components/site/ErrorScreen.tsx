"use client";

import Link from "next/link";
import { LogoMark } from "./Logo";

export function ErrorScreen() {
  return (
    <main className="grid min-h-dvh place-items-center bg-bg px-6 text-fg">
      <div className="max-w-md text-center">
        <LogoMark className="mx-auto size-10" />
        <p className="eyebrow mt-8">Lost the trail</p>
        <h1 className="font-display mt-4 text-[clamp(2.4rem,7vw,3.6rem)] leading-[0.95] tracking-[-0.035em]">
          This view didn’t <em>load</em>.
        </h1>
        <p className="mt-5 text-fg-muted">
          Something went wrong while drawing the page, often a browser short on graphics memory. Reloading usually
          fixes it.
        </p>
        <div className="mt-8 flex justify-center gap-3">
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="inline-flex h-11 items-center rounded-full bg-fg px-5 text-[0.9rem] font-medium text-bg"
          >
            Reload
          </button>
          <Link href="/" className="inline-flex h-11 items-center rounded-full border border-hairline-strong px-5 text-[0.9rem]">
            Back to the story
          </Link>
        </div>
      </div>
    </main>
  );
}
