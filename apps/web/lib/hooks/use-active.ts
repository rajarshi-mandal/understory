"use client";

import { useEffect, useState, type RefObject } from "react";

export function watchActivity(element: Element, onChange: (active: boolean) => void): () => void {
  let onScreen = true;
  const update = () => onChange(onScreen && document.visibilityState === "visible");
  const observer = new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting;
    update();
  });
  observer.observe(element);
  document.addEventListener("visibilitychange", update);
  return () => {
    observer.disconnect();
    document.removeEventListener("visibilitychange", update);
  };
}

export function useActive(ref: RefObject<Element | null>): boolean {
  const [active, setActive] = useState(true);
  useEffect(() => {
    const element = ref.current;
    return element ? watchActivity(element, setActive) : undefined;
  }, [ref]);
  return active;
}
