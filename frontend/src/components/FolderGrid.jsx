import { useLayoutEffect, useRef, useState } from "react";
import CategoryCard from "./CategoryCard.jsx";
import MorePill, { remember, remembered } from "./MorePill.jsx";
import { n } from "../lib.js";

const MIN_CARD = 240, GAP = 12;  // must match the grid classes below
const ROWS = 2;                  // rows shown while the grid is closed

/** Equal-sized folder cards. Folders with files come first and are never hidden; the rest wait behind Show more. */
export default function FolderGrid({ title, total, cards, tone, onOpen, flying, jobId, collapsible = false }) {
  const ref = useRef(null);
  const [columns, setColumns] = useState(4);
  const [open, setOpen] = useState(() => remembered("cardsOpen"));
  const toggle = () => { remember("cardsOpen", !open); setOpen(!open); };

  useLayoutEffect(() => {
    const el = ref.current;
    const measure = () => setColumns(Math.max(1, Math.floor((el.clientWidth + GAP) / (MIN_CARD + GAP))));
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  const filled = cards.filter((c) => c.count);
  const ordered = collapsible ? [...filled, ...cards.filter((c) => !c.count)] : cards;
  // whole rows only, so the closed grid never ends half way
  const closed = Math.ceil(Math.max(filled.length, columns * ROWS) / columns) * columns;
  const long = collapsible && ordered.length > closed;
  const shown = long && !open ? ordered.slice(0, closed) : ordered;
  const id = `grid-${title.split(" ")[0].toLowerCase()}`;

  return (
    <section>
      <div className="mb-2.5 flex min-h-8 items-center gap-3 px-1">
        <span className="label">{title}</span>
        <span className="label num rounded-full border border-zinc-200 px-2 py-0.5 dark:border-zinc-800">{n(total)}</span>
        <div className="ml-auto">
          {long && <MorePill open={open} hidden={ordered.length - closed} onClick={toggle} controls={id} />}
        </div>
      </div>
      <div ref={ref} id={id} className="grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-3">
        {shown.map((c) => (
          <CategoryCard key={c.key} cat={c} tone={tone ?? (c.count ? "default" : "special")} onOpen={onOpen}
            flying={flying} jobId={jobId} />
        ))}
      </div>
    </section>
  );
}
