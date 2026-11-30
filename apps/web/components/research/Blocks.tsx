import katex from "katex";
import "katex/dist/katex.min.css";
import Image, { type StaticImageData } from "next/image";

function Caption({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <figcaption className="mt-3 text-[0.85rem] leading-relaxed">
      <span className="font-medium">
        Figure {n}. {title}
      </span>{" "}
      <span className="text-fg-muted">{children}</span>
    </figcaption>
  );
}

export function Figure({
  n,
  image,
  alt,
  title,
  children,
  priority,
}: {
  n: number;
  image: StaticImageData;
  alt: string;
  title: string;
  children: React.ReactNode;
  priority?: boolean;
}) {
  return (
    <figure>
      <div className="overflow-hidden rounded-2xl border border-hairline bg-paper">
        <Image
          src={image}
          alt={alt}
          placeholder="blur"
          priority={priority}
          sizes="(min-width: 50rem) 46rem, 100vw"
          className="h-auto w-full dark:brightness-[0.94]"
        />
      </div>
      <Caption n={n} title={title}>
        {children}
      </Caption>
    </figure>
  );
}

export function GraphicFigure({
  n,
  title,
  caption,
  children,
}: {
  n: number;
  title: string;
  caption: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <figure>
      <div className="rounded-2xl border border-hairline px-4 py-6 sm:p-8">{children}</div>
      <Caption n={n} title={title}>
        {caption}
      </Caption>
    </figure>
  );
}

export function MetricTable({ rows }: { rows: { metric: string; definition: string; value: string }[] }) {
  return (
    <table className="w-full border-collapse text-left text-[0.85rem]">
      <thead>
        <tr className="border-b border-hairline-strong">
          <th className="eyebrow py-2 pr-4 text-[0.75rem] font-normal text-map-new">Metric</th>
          <th className="eyebrow hidden py-2 pr-4 text-[0.75rem] font-normal text-map-new sm:table-cell">Definition</th>
          <th className="eyebrow py-2 text-right text-[0.75rem] font-normal text-map-new">Result</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ metric, definition, value }) => (
          <tr key={metric} className="border-b border-hairline align-top">
            <td className="py-3 pr-4">{metric}</td>
            <td className="hidden py-3 pr-4 text-fg-muted sm:table-cell">{definition}</td>
            <td className="font-mono tabular py-3 text-right whitespace-nowrap">{value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function DataTable({
  columns,
  rows,
  highlight,
  caption,
}: {
  columns: string[];
  rows: (string | number)[][];
  highlight?: number;
  caption: React.ReactNode;
}) {
  return (
    <figure>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-[0.82rem]">
          <thead>
            <tr className="border-b border-hairline-strong align-bottom">
              {columns.map((column, i) => (
                <th key={column} className={`eyebrow py-2 text-[0.75rem] font-normal text-map-new ${i ? "pl-4 text-right" : "pr-4"}`}>
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, r) => (
              <tr key={String(row[0])} className={`border-b border-hairline ${r === highlight ? "font-medium" : ""}`}>
                {row.map((cell, i) => (
                  <td key={i} className={i ? "font-mono tabular py-2.5 pl-4 text-right whitespace-nowrap" : "py-2.5 pr-4"}>
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <figcaption className="mt-3 text-[0.8rem] leading-relaxed text-fg-muted">{caption}</figcaption>
    </figure>
  );
}

const render = (tex: string, displayMode: boolean) =>
  katex.renderToString(tex, { displayMode, throwOnError: true, output: "htmlAndMathml" });

export function Equation({ tex }: { tex: string }) {
  return (
    <div
      className="overflow-x-auto overflow-y-hidden py-3 text-[clamp(0.8rem,3.3vw,1.2rem)] [&_.katex-display]:my-0"
      dangerouslySetInnerHTML={{ __html: render(tex, true) }}
    />
  );
}

export function Tex({ children }: { children: string }) {
  return (
    <span
      className="whitespace-nowrap text-fg [&_.katex]:text-[1.08em]"
      dangerouslySetInnerHTML={{ __html: render(children, false) }}
    />
  );
}
