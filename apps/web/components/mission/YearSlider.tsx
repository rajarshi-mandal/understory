"use client";

import { useEffect, useEffectEvent } from "react";
import { FORECAST_BASE_YEAR, FORECAST_LAST_YEAR } from "@/lib/forecast/settings";

const SPAN = FORECAST_LAST_YEAR - FORECAST_BASE_YEAR;
const YEARS = Array.from({ length: SPAN + 1 }, (_, i) => FORECAST_BASE_YEAR + i);
const PLAY_SECONDS_PER_YEAR = 1.4;
const RAMP = "linear-gradient(90deg, rgb(224 176 0 / 0.5), #e8762b 45%, #d7263d 80%, #ff5c6e)";

export function YearSlider({
  value,
  onChange,
  playing,
  onPlayingChange,
  caption = "Invasion probability",
  disabled,
  className,
  onPlay,
}: {
  value: number;
  onChange: (yearsAhead: number) => void;
  playing: boolean;
  onPlayingChange: (playing: boolean) => void;
  onPlay?: () => void;
  caption?: string;
  disabled?: boolean;
  className?: string;
}) {
  const advance = useEffectEvent((seconds: number) => {
    const next = value + seconds / PLAY_SECONDS_PER_YEAR;
    if (next >= SPAN) onPlayingChange(false);
    onChange(Math.min(SPAN, next));
  });

  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    let frame = requestAnimationFrame(function tick(now) {
      advance((now - last) / 1000);
      last = now;
      frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  const togglePlay = () => {
    if (!playing && value >= SPAN) onChange(0);
    if (!playing) onPlay?.();
    onPlayingChange(!playing);
  };

  const year = Math.round(FORECAST_BASE_YEAR + value);
  const today = value < 0.02;

  return (
    <div className={`glass flex w-full items-center gap-3 rounded-[1.4rem] py-2.5 pr-5 pl-2.5 ${className ?? ""}`}>
      <button
        type="button"
        onClick={togglePlay}
        disabled={disabled}
        aria-label={playing ? "Pause forecast" : "Play forecast"}
        className="grid size-10 shrink-0 place-items-center rounded-full bg-fg text-bg transition-transform hover:scale-105 active:scale-95 disabled:opacity-40"
      >
        {playing ? (
          <svg viewBox="0 0 16 16" className="size-3.5" aria-hidden="true">
            <rect x="3" y="2.5" width="3.5" height="11" rx="1" fill="currentColor" />
            <rect x="9.5" y="2.5" width="3.5" height="11" rx="1" fill="currentColor" />
          </svg>
        ) : (
          <svg viewBox="0 0 16 16" className="ml-0.5 size-3.5" aria-hidden="true">
            <path d="M4 2.6v10.8a.6.6 0 0 0 .9.5l8.6-5.4a.6.6 0 0 0 0-1L4.9 2.1a.6.6 0 0 0-.9.5Z" fill="currentColor" />
          </svg>
        )}
      </button>

      <div className="min-w-0 flex-1">
        <input
          type="range"
          min={0}
          max={SPAN}
          step={0.01}
          value={value}
          disabled={disabled}
          onChange={(event) => {
            onPlayingChange(false);
            onChange(Number(event.target.value));
          }}
          aria-label="Forecast year"
          aria-valuetext={today ? `${FORECAST_BASE_YEAR}, today` : `${year} forecast`}
          className="year-range w-full"
          style={{ "--fill": `${(value / SPAN) * 100}%` } as React.CSSProperties}
        />
        <div className="mt-1 flex justify-between font-mono text-[0.62rem] text-fg-faint">
          {YEARS.map((y) => (
            <span key={y} className={y === year ? "text-fg" : undefined}>
              {y === FORECAST_BASE_YEAR ? "Now" : y}
            </span>
          ))}
        </div>
      </div>

      <div className="hidden w-32 shrink-0 sm:block">
        <p className="font-mono tabular text-[1.35rem] leading-none tracking-[-0.03em]">{year}</p>
        <p className="mt-1 truncate text-[0.66rem] text-fg-muted">{today ? "Observed today" : caption}</p>
        <div className="mt-1.5 h-1 rounded-full" style={{ background: RAMP, opacity: today ? 0.3 : 1 }} />
      </div>
    </div>
  );
}
