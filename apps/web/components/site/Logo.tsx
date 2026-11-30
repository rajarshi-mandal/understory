export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={className}>
      <path
        d="M16 3.5c6.2 4.4 7.6 11.6 0 18.6C8.4 15.1 9.8 7.9 16 3.5Z"
        fill="var(--accent)"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinejoin="round"
      />
      <path d="M16 7.5v14" stroke="var(--accent-fg)" strokeWidth="1.2" strokeLinecap="round" opacity="0.7" />
      <path
        d="M3.5 25.2c4.2-2 8.3-2 12.5 0s8.3 2 12.5 0M7 29.2c3-1.4 6-1.4 9 0s6 1.4 9 0"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2.5 ${className ?? ""}`}>
      <LogoMark className="size-7 shrink-0" />
      <span className="font-display text-[1.3rem] leading-none font-medium tracking-[-0.015em]">Understory</span>
    </span>
  );
}
