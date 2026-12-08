import { useState } from "react";
import MorePill, { remember, remembered } from "./MorePill.jsx";
import { KINDS } from "../lib.js";

const PREVIEW = 6; // chips shown while the list is closed

function Chip({ folder }) {
  return (
    <span title={folder.rule}
      className="rounded-md border border-zinc-200 px-2 py-1 text-[11.5px] text-zinc-700 dark:border-zinc-800 dark:text-zinc-300">
      {folder.label}
    </span>
  );
}

/** The folder list above the settings: a short line when closed, grouped by type when open.
 *  The Show more / Show less pill stays on the right. */
export default function FolderChips({ folders }) {
  const [open, setOpen] = useState(() => remembered("foldersOpen"));
  const toggle = () => { remember("foldersOpen", !open); setOpen(!open); };

  const groups = KINDS
    .map(([kind, name]) => ({ kind, name, list: folders.filter((f) => (f.kind || "document") === kind) }))
    .filter((g) => g.list.length);
  const long = folders.length > PREVIEW;
  const mixed = groups.length > 1;
  const expanded = long && open;

  return (
    <div className="flex min-w-0 flex-1 items-start gap-3">
      <div id="folder-list" className="min-w-0 flex-1">
        {expanded ? (
          <div className="flex flex-col gap-2.5">
            {groups.map((g) => (
              <div key={g.kind} className="flex flex-col gap-1.5 sm:flex-row sm:gap-3">
                {mixed && (
                  <span className="w-24 shrink-0 pt-1 text-[11.5px] font-semibold text-zinc-500">
                    {g.name} <span className="num font-normal text-zinc-400">{g.list.length}</span>
                  </span>
                )}
                <div className="flex min-w-0 flex-1 flex-wrap gap-1.5">
                  {g.list.map((f) => <Chip key={f.key} folder={f} />)}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-1.5">
            {folders.slice(0, long ? PREVIEW : folders.length).map((f) => <Chip key={f.key} folder={f} />)}
            {long && mixed && (
              <span className="num ml-1 text-[11px] text-zinc-400">
                {groups.map((g) => `${g.list.length} ${g.name.toLowerCase()}`).join(" · ")}
              </span>
            )}
          </div>
        )}
      </div>
      {long && <MorePill open={open} hidden={folders.length - PREVIEW} onClick={toggle} controls="folder-list" />}
    </div>
  );
}
