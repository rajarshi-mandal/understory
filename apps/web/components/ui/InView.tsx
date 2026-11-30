"use client";

import { useInView } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { Counter } from "./Counter";

export function InView({ children, className, amount = 0.35 }: { children: React.ReactNode; className?: string; amount?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { once: true, amount });
  return (
    <div ref={ref} data-inview={inView} className={`group ${className ?? ""}`}>
      {children}
    </div>
  );
}

export function InViewCounter({ value, className }: { value: number; className?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true, amount: 0.6 });
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    const box = ref.current?.getBoundingClientRect();
    if (box && (box.top > window.innerHeight || box.bottom < 0)) setArmed(true);
  }, []);
  return (
    <span ref={ref}>
      <Counter key={armed ? "armed" : "server"} value={armed && !inView ? 0 : value} duration={1.6} className={className} />
    </span>
  );
}
