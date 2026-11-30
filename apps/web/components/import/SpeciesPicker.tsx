"use client";

import { motion } from "motion/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { SpeciesDot } from "@/components/ui/Species";
import type { Suggestion } from "@/lib/import/types";
import { GROUP_LABELS, SPECIES_KEYS, speciesInfo, type SpeciesGroup } from "@/lib/species";

const fold = (text: string) => text.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

export function SpeciesPicker({
  plantNumber,
  suggestion,
  onSelect,
  onClose,
}: {
  plantNumber: number;
  suggestion: Suggestion | null;
  onSelect: (species: string) => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const list = useRef<HTMLUListElement>(null);
  const model = useMemo(() => new Map(suggestion?.top.map((t) => [t.species, t.p])), [suggestion]);

  const options = useMemo(() => {
    const q = fold(query.trim());
    const matches = SPECIES_KEYS.filter((key) => {
      if (!q) return true;
      const info = speciesInfo(key);
      return [info.label, info.scientific, key.replaceAll("_", " ")].some((text) => fold(text).includes(q));
    });
    return q
      ? matches.sort(
          (a, b) =>
            Number(fold(speciesInfo(b).label).startsWith(q)) - Number(fold(speciesInfo(a).label).startsWith(q)) ||
            (model.get(b) ?? 0) - (model.get(a) ?? 0),
        )
      : matches;
  }, [query, model]);

  useEffect(() => {
    list.current?.querySelector(`[data-index="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const onKey = (event: React.KeyboardEvent) => {
    if (event.key === "ArrowDown") setActive((i) => Math.min(options.length - 1, i + 1));
    else if (event.key === "ArrowUp") setActive((i) => Math.max(0, i - 1));
    else if (event.key === "Enter" && options[active]) onSelect(options[active]);
    else if (event.key === "Escape") onClose();
    else return;
    event.preventDefault();
    event.stopPropagation();
  };

  const groupOf = (key: string): SpeciesGroup => speciesInfo(key).group;
  return (
    <motion.div
      className="fixed inset-0 z-[80] bg-bg/40 px-3 pt-[12vh] backdrop-blur-[3px]"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      onMouseDown={onClose}
    >
      <motion.div
        role="dialog"
        aria-label={`Species for plant ${plantNumber}`}
        initial={{ y: -12, scale: 0.98 }}
        animate={{ y: 0, scale: 1 }}
        transition={{ type: "spring", duration: 0.35, bounce: 0.15 }}
        className="glass mx-auto flex max-h-[70vh] w-full max-w-[32rem] flex-col overflow-hidden rounded-[1.4rem]"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="flex items-center gap-3 border-b border-hairline px-4">
          <span className="font-mono text-[0.7rem] text-fg-faint">#{plantNumber}</span>
          <input
            autoFocus
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
            }}
            onKeyDown={onKey}
            placeholder="Search species, common or scientific name"
            aria-label="Search species"
            role="combobox"
            aria-expanded="true"
            aria-controls="species-options"
            aria-activedescendant={options[active] ? `species-${options[active]}` : undefined}
            className="h-14 min-w-0 flex-1 bg-transparent text-[1rem] placeholder:text-fg-faint focus:outline-none"
          />
          <kbd className="font-mono text-[0.62rem] text-fg-faint">esc</kbd>
        </div>
        <ul ref={list} id="species-options" role="listbox" className="no-scrollbar overflow-y-auto p-2">
          {options.map((key, i) => {
            const info = speciesInfo(key);
            const header = !query && (i === 0 || groupOf(options[i - 1]) !== info.group) ? GROUP_LABELS[info.group] : null;
            const p = model.get(key);
            return (
              <li key={key} role="presentation">
                {header ? <p className="eyebrow px-3 pt-3 pb-1.5 text-[0.6rem]">{header}</p> : null}
                <button
                  id={`species-${key}`}
                  role="option"
                  aria-selected={i === active}
                  data-index={i}
                  type="button"
                  onMouseMove={() => setActive(i)}
                  onClick={() => onSelect(key)}
                  className={`flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left transition-colors ${
                    i === active ? "bg-fg text-bg" : ""
                  }`}
                >
                  <SpeciesDot species={key} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[0.88rem]">{info.label}</span>
                    <span className={`block truncate text-[0.72rem] italic ${i === active ? "text-bg/70" : "text-fg-faint"}`}>
                      {info.scientific}
                    </span>
                  </span>
                  {p !== undefined ? (
                    <span className={`font-mono text-[0.68rem] ${i === active ? "text-bg/70" : "text-fg-muted"}`}>
                      model {Math.round(p * 100)}%
                    </span>
                  ) : null}
                </button>
              </li>
            );
          })}
          {options.length === 0 ? (
            <li className="px-3 py-6 text-center text-[0.85rem] text-fg-faint">
              No match. Use “Other native plant” or “Other invasive plant” for species outside the list.
            </li>
          ) : null}
        </ul>
      </motion.div>
    </motion.div>
  );
}
