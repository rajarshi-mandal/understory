import { Fragment } from "react";

export function Figures({ children }: { children: string }) {
  return children.split(",").map((part, i) => (
    <Fragment key={i}>
      {i ? <span className="-mx-[0.17em]">,</span> : null}
      {part}
    </Fragment>
  ));
}
