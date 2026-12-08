import { ChevronDown } from "lucide-react";

/** The rounded "Show more / Show less" button, used for long folder lists. */
export default function MorePill({ open, hidden, onClick, controls }) {
  return (
    <button type="button" onClick={onClick} aria-expanded={open} aria-controls={controls}
      className="flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-zinc-200 bg-white py-1.5 pl-3.5 pr-3 text-[12px] font-semibold transition hover:border-zinc-400 hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900 dark:hover:border-zinc-500 dark:hover:bg-zinc-800">
      {open ? "Show less" : "Show more"}
      {!open && hidden > 0 && (
        <span className="num rounded-full bg-zinc-100 px-1.5 text-[11px] text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300">
          +{hidden}
        </span>
      )}
      <ChevronDown size={14} className={`transition-transform ${open ? "rotate-180" : ""}`} />
    </button>
  );
}

/** A yes/no setting remembered on this computer. */
export const remembered = (key) => {
  try { return localStorage.getItem(key) === "true"; } catch { return false; }
};
export const remember = (key, value) => {
  try { localStorage.setItem(key, String(value)); } catch { /* private window */ }
};
