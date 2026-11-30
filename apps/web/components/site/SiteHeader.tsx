"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { Wordmark } from "./Logo";
import { ThemeToggle } from "./ThemeToggle";

const NAV = [
  { href: "/", label: "Story" },
  { href: "/explore", label: "Explore" },
  { href: "/import", label: "Import" },
  { href: "/planner", label: "Planner" },
  { href: "/workdays", label: "Workdays" },
  { href: "/research", label: "Research" },
] as const;

const isCurrent = (href: string, pathname: string) => pathname === href || (href === "/workdays" && pathname === "/live");

const spring = { type: "spring", duration: 0.4, bounce: 0.18 } as const;

export function SiteHeader({ variant }: { variant: "editorial" | "app" }) {
  const pathname = usePathname();
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    if (variant !== "editorial") return;
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [variant]);

  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && setMenuOpen(false);
    document.documentElement.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.documentElement.style.overflow = "";
      window.removeEventListener("keydown", onKey);
    };
  }, [menuOpen]);

  const links = (
    <ul className="flex items-center gap-1">
      {NAV.map(({ href, label }) => {
        const active = isCurrent(href, pathname);
        return (
          <li key={href} className="relative">
            <Link
              href={href}
              aria-current={active ? "page" : undefined}
              className={`relative block rounded-full px-3.5 py-2 text-[0.875rem] tracking-[-0.005em] transition-colors duration-300 ${
                active ? "text-fg" : "text-fg-muted hover:text-fg"
              }`}
            >
              {active ? (
                <motion.span
                  layoutId={`nav-active-${variant}`}
                  transition={spring}
                  className="absolute inset-0 -z-10 rounded-full bg-fg/[0.07]"
                />
              ) : null}
              {label}
            </Link>
          </li>
        );
      })}
    </ul>
  );

  const menuButton = (
    <button
      type="button"
      onClick={() => setMenuOpen((open) => !open)}
      aria-expanded={menuOpen}
      aria-controls="site-menu"
      aria-label={menuOpen ? "Close menu" : "Open menu"}
      className="grid size-10 place-items-center rounded-full text-fg md:hidden"
    >
      <span className="relative block h-3 w-5">
        <span
          className={`absolute left-0 h-[1.5px] w-5 rounded-full bg-current transition-transform duration-300 ease-[var(--ease-out-quint)] ${
            menuOpen ? "top-[5px] rotate-45" : "top-0"
          }`}
        />
        <span
          className={`absolute left-0 h-[1.5px] w-5 rounded-full bg-current transition-transform duration-300 ease-[var(--ease-out-quint)] ${
            menuOpen ? "top-[5px] -rotate-45" : "top-[10px]"
          }`}
        />
      </span>
    </button>
  );

  return (
    <>
      {variant === "editorial" ? (
        <header
          className={`fixed inset-x-0 top-0 border-b transition-[background-color,border-color,backdrop-filter] duration-500 ${
            menuOpen ? "z-[70]" : "z-50"
          } ${
            scrolled && !menuOpen
              ? "border-hairline bg-bg/75 backdrop-blur-xl backdrop-saturate-150"
              : "border-transparent bg-transparent"
          }`}
        >
          <nav
            aria-label="Main"
            className="mx-auto flex h-16 max-w-[90rem] items-center justify-between px-4 sm:px-6 lg:px-10"
          >
            <Link href="/" aria-label="Understory home" onClick={() => setMenuOpen(false)}>
              <Wordmark />
            </Link>
            <div className="hidden items-center gap-2 md:flex">
              {links}
              <span className="mx-1 h-5 w-px bg-hairline" aria-hidden="true" />
              <ThemeToggle />
            </div>
            {menuButton}
          </nav>
        </header>
      ) : (
        <header
          className={`pointer-events-none absolute inset-x-0 top-0 flex items-start justify-between gap-3 p-3 sm:p-4 ${
            menuOpen ? "z-[70]" : "z-40"
          }`}
        >
          <Link
            href="/"
            aria-label="Understory home"
            className="glass pointer-events-auto flex h-12 items-center rounded-full pr-5 pl-3"
          >
            <Wordmark />
          </Link>
          <nav aria-label="Main" className="glass pointer-events-auto hidden h-12 items-center rounded-full px-1.5 md:flex">
            {links}
            <span className="mx-1 h-5 w-px bg-hairline" aria-hidden="true" />
            <ThemeToggle />
          </nav>
          <div className="glass pointer-events-auto rounded-full md:hidden">{menuButton}</div>
        </header>
      )}

      <AnimatePresence>
        {menuOpen ? (
          <motion.div
            id="site-menu"
            key="menu"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.25 }}
            className="fixed inset-0 z-[60] bg-bg/90 backdrop-blur-2xl md:hidden"
          >
            <nav aria-label="Menu" className="flex h-full flex-col justify-between px-6 pt-24 pb-10">
              <ul className="space-y-1">
                {NAV.map(({ href, label }, i) => (
                  <motion.li
                    key={href}
                    initial={{ opacity: 0, y: 18 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ ...spring, delay: 0.04 * i }}
                  >
                    <Link
                      href={href}
                      onClick={() => setMenuOpen(false)}
                      aria-current={isCurrent(href, pathname) ? "page" : undefined}
                      className="font-display block py-2 text-[2.6rem] leading-tight tracking-[-0.02em] aria-[current=page]:italic"
                    >
                      {label}
                    </Link>
                  </motion.li>
                ))}
              </ul>
              <div className="flex items-center justify-between border-t border-hairline pt-5">
                <p className="eyebrow normal-case tracking-[0.04em]">Lexington, MA</p>
                <ThemeToggle />
              </div>
            </nav>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </>
  );
}
