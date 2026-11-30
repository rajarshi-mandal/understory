"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { ArrowDown } from "./Arrow";

export const PANEL_WIDTH_PX = 400;
export const SHEET_PEEK_PX = 176;

const spring = { type: "spring", duration: 0.4, bounce: 0.12 } as const;

function useMoreBelow() {
  const ref = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState(false);
  useEffect(() => {
    const scroller = ref.current;
    if (!scroller) return;
    const update = () => setMore(scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop > 32);
    const resizes = new ResizeObserver(update);
    const observeChildren = () => {
      resizes.disconnect();
      resizes.observe(scroller);
      for (const child of scroller.children) resizes.observe(child);
    };
    const mutations = new MutationObserver(() => {
      observeChildren();
      update();
    });
    observeChildren();
    mutations.observe(scroller, { childList: true, subtree: true });
    scroller.addEventListener("scroll", update, { passive: true });
    update();
    return () => {
      resizes.disconnect();
      mutations.disconnect();
      scroller.removeEventListener("scroll", update);
    };
  }, []);
  return { ref, more };
}

export function WorkspacePanel({
  label,
  desktop,
  open,
  onToggle,
  header,
  scrollHint = false,
  children,
}: {
  label: string;
  desktop: boolean;
  open: boolean;
  onToggle: () => void;
  header: React.ReactNode;
  scrollHint?: boolean;
  children: React.ReactNode;
}) {
  const { ref: scroller, more: moreBelow } = useMoreBelow();
  const more = scrollHint && moreBelow;
  return (
    <aside
      aria-label={label}
      className="pointer-events-none absolute inset-x-2 bottom-2 z-20 md:top-[76px] md:right-auto md:bottom-4 md:left-4"
      style={desktop ? { width: PANEL_WIDTH_PX } : undefined}
    >
      <motion.div
        initial={false}
        animate={{ height: desktop ? "100%" : open ? "62dvh" : SHEET_PEEK_PX }}
        transition={spring}
        className="glass pointer-events-auto flex flex-col overflow-hidden rounded-[1.6rem]"
      >
        {desktop ? null : (
          <button
            type="button"
            onClick={onToggle}
            aria-expanded={open}
            aria-label={open ? "Collapse panel" : "Expand panel"}
            className="grid h-6 shrink-0 place-items-center"
          >
            <span className="h-1 w-10 rounded-full bg-hairline-strong" />
          </button>
        )}
        <header className="flex shrink-0 items-start justify-between gap-3 px-5 pt-3 md:pt-5">{header}</header>
        <div className="relative min-h-0 flex-1">
          <div
            ref={scroller}
            className="no-scrollbar h-full overflow-y-auto transition-[mask-image]"
            style={more ? { maskImage: "linear-gradient(to bottom, black calc(100% - 5rem), transparent)" } : undefined}
          >
            {children}
          </div>
          <AnimatePresence>
            {more ? (
              <motion.button
                type="button"
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: 6 }}
                transition={spring}
                onClick={() => scroller.current?.scrollBy({ top: scroller.current.clientHeight * 0.7, behavior: "smooth" })}
                className="glass absolute bottom-3 left-1/2 flex h-8 -translate-x-1/2 items-center gap-1.5 rounded-full px-3.5 text-[0.75rem] text-fg-muted transition-colors hover:text-fg"
              >
                Scroll for more
                <ArrowDown className="size-3.5" />
              </motion.button>
            ) : null}
          </AnimatePresence>
        </div>
      </motion.div>
    </aside>
  );
}
