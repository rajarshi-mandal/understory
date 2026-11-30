import Link from "next/link";
import { LogoMark } from "./Logo";

const PAGES = [
  { href: "/", label: "Story" },
  { href: "/explore", label: "Explore" },
  { href: "/import", label: "Import" },
  { href: "/planner", label: "Planner" },
  { href: "/workdays", label: "Workdays" },
  { href: "/research", label: "Research" },
];

const CREDITS = [
  "Lanternfly listings from the Massachusetts Department of Agricultural Resources",
  "Town lines and conservation land from MassGIS and the Town of Lexington",
  "Trails from the Town of Lexington and © OpenStreetMap contributors",
  "Plant and insect sightings from iNaturalist contributors",
  "Basemap from OpenFreeMap and © OpenStreetMap contributors",
  "Elevation from Mapzen Terrain Tiles and USGS 3DEP",
];

export function SiteFooter() {
  return (
    <footer className="border-t border-hairline">
      <div className="mx-auto grid max-w-[90rem] gap-12 px-4 pt-16 pb-10 sm:px-6 md:grid-cols-[1.2fr_0.7fr_2fr] lg:px-10">
        <div className="max-w-sm">
          <LogoMark className="size-9" />
          <p className="font-display mt-5 text-2xl leading-snug tracking-[-0.01em] text-balance">
            For the people who look after the woods.
          </p>
          <p className="mt-4 text-sm leading-relaxed text-fg-muted">
            Created and maintained by Rajarshi Mandal.
          </p>
        </div>
        <nav aria-label="Footer">
          <p className="eyebrow">Pages</p>
          <ul className="mt-4 space-y-2.5">
            {PAGES.map(({ href, label }) => (
              <li key={href}>
                <Link href={href} className="text-sm text-fg-muted transition-colors hover:text-fg">
                  {label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <div>
          <p className="eyebrow">Data</p>
          <ul className="mt-4 list-disc space-y-2 pl-4 text-sm leading-snug text-fg-muted marker:text-fg-faint">
            {CREDITS.map((credit) => (
              <li key={credit}>{credit}</li>
            ))}
          </ul>
        </div>
      </div>
      <div className="mx-auto max-w-[90rem] border-t border-hairline pb-10" />
    </footer>
  );
}
