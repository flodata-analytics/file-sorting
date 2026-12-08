import { AnimatePresence, motion } from "motion/react";
import FileTile from "./FileTile.jsx";
import { bytes, iconFor, kindLabel, n, prettyName } from "../lib.js";

const TILES = 5; // one row of file tiles on the narrowest card, so every card is the same height

export default function CategoryCard({ cat, tone = "default", onOpen, flying, jobId }) {
  const Icon = iconFor(cat.name, cat.kind);
  const tiles = cat.recent.slice(-TILES);
  const hidden = cat.count - tiles.length;
  const last = cat.recent[cat.recent.length - 1];
  // files still flying in from the globe are not counted until they land
  const count = cat.count - cat.recent.filter((f) => flying?.has(f.id)).length;
  const special = tone === "special";
  return (
    <motion.div
      data-folder={cat.key}
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ type: "spring", stiffness: 300, damping: 30 }}
      onClick={cat.count && onOpen ? () => onOpen(cat) : undefined}
      title={cat.count && onOpen ? "Click to see every file" : undefined}
      className={`min-w-0 rounded-xl border p-3 ${cat.count && onOpen ? "cursor-pointer hover:border-zinc-400 dark:hover:border-zinc-600" : ""} ${
        special
          ? "border-dashed border-zinc-300 bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-950"
          : "border-zinc-200 bg-white shadow-[0_1px_2px_rgba(0,0,0,0.04)] dark:border-zinc-800 dark:bg-zinc-950"
      }`}
    >
      <div className="mb-2.5 flex items-center gap-2">
        <span className="grid h-6 w-6 place-items-center rounded-md bg-zinc-950 text-white dark:bg-white dark:text-black">
          <Icon size={13} strokeWidth={2.2} />
        </span>
        <span className="truncate text-[13px] font-semibold">{prettyName(cat.name)}</span>
        <motion.span
          key={count}
          initial={{ scale: 1.35 }}
          animate={{ scale: 1 }}
          className="num ml-auto rounded-md border border-zinc-200 px-1.5 py-0.5 font-mono text-[11px] font-semibold dark:border-zinc-800"
        >
          {n(count)}
        </motion.span>
      </div>
      <div data-slots className="flex h-9 items-center gap-1.5 overflow-hidden">
        <AnimatePresence initial={false}>
          {tiles.map((f) => (
            <FileTile key={f.id} file={f} dim={special} waiting={flying?.has(f.id)}
              thumb={jobId ? `/api/jobs/${jobId}/thumb/${f.id}` : f.path ? `/api/thumb?path=${encodeURIComponent(f.path)}` : undefined} />
          ))}
        </AnimatePresence>
        {!tiles.length && <span className="text-[11px] text-zinc-400 dark:text-zinc-600">No files yet</span>}
        {hidden > 0 && (
          <span className="grid h-9 min-w-9 place-items-center rounded-[3px] border border-zinc-200 px-1 font-mono text-[10px] text-zinc-500 dark:border-zinc-800">
            +{n(hidden)}
          </span>
        )}
      </div>
      <div className="mt-2 text-[11px] leading-4 text-zinc-500 dark:text-zinc-400">
        <span className="block truncate">{kindLabel(cat.kind) ? `${kindLabel(cat.kind)} · ` : ""}{bytes(cat.bytes)}</span>
        {/* always two lines, filled or not, to keep the cards level */}
        <span className="block h-4 truncate font-mono text-[10.5px] text-zinc-700 dark:text-zinc-300" title={last?.name}>
          {last?.name}
        </span>
        <span className="block h-4 truncate" title={last?.reason}>{last?.reason}</span>
      </div>
    </motion.div>
  );
}
