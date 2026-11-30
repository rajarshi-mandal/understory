"use client";

import { animate, useMotionValue, useMotionValueEvent } from "motion/react";
import { useEffect, useState } from "react";
import { Figures } from "./Figures";

const format = new Intl.NumberFormat("en-US");

export function Counter({ value, className, duration = 0.9 }: { value: number; className?: string; duration?: number }) {
  const current = useMotionValue(value);
  const [shown, setShown] = useState(value);
  useMotionValueEvent(current, "change", (v) => setShown(Math.round(v)));

  useEffect(() => {
    const controls = animate(current, value, { duration, ease: [0.22, 1, 0.36, 1] });
    return () => controls.stop();
  }, [current, value, duration]);

  return (
    <span className={className}>
      <Figures>{format.format(shown)}</Figures>
    </span>
  );
}
