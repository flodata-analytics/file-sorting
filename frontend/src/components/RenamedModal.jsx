import { useEffect, useMemo, useState } from "react";
import { ArrowDownWideNarrow, ExternalLink, FolderOpen, Search, Sparkles } from "lucide-react";
import Modal from "./Modal.jsx";
import { api, iconFor, n, prettyName } from "../lib.js";

const ext = (name = "") => (name.match(/\.(\w{1,4})$/)?.[1] || "file").toUpperCase();

/** How well the old name fitted its content: red when it said nothing, amber when it was weak. */
function FitBar({ score }) {
  if (score == null) return null;
  const tone = score < 30
    ? { bar: "bg-red-500 dark:bg-red-400", text: "text-red-700 dark:text-red-400" }
    : { bar: "bg-amber-500 dark:bg-amber-400", text: "text-amber-700 dark:text-amber-400" };
  return (
    <span className="flex shrink-0 items-center gap-1.5"
      title={`The old name described this file ${score}% well (100% = it said exactly what the file is). Below 60% it gets a new name.`}>
      <span className="text-[10.5px] text-zinc-500 dark:text-zinc-400">Old name match</span>
      <span className="h-1.5 w-12 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
        <span className={`block h-full rounded-full ${tone.bar}`} style={{ width: `${Math.max(score, 4)}%` }} />
      </span>
      <span className={`num w-8 text-[11px] font-semibold ${tone.text}`}>{score}%</span>
    </span>
  );
}

/** Every sorted copy that got a new name: new name first, the old one underneath, and why it was renamed. */
export default function RenamedModal({ job, onClose, notify }) {
  const [files, setFiles] = useState(null);
  const [q, setQ] = useState("");
  const [order, setOrder] = useState("score"); // "score": worst old names first · "folder"

  useEffect(() => {
    api(`/jobs/${job.id}/renamed`).then(setFiles).catch((e) => notify(e.message));
  }, [job.id, job.renamed]); // eslint-disable-line react-hooks/exhaustive-deps

  const open = (path) => api("/open", { method: "POST", body: { path } }).catch((e) => notify(e.message));

  const shown = useMemo(() => {
    const list = (files ?? []).filter((f) =>
      !q || `${f.name} ${f.original_name} ${f.folder} ${f.summary}`.toLowerCase().includes(q.toLowerCase()));
    return [...list].sort((a, b) => order === "folder"
      ? a.folder.localeCompare(b.folder) || a.name.localeCompare(b.name)
      : (a.name_score ?? 0) - (b.name_score ?? 0) || a.name.localeCompare(b.name));
  }, [files, q, order]);

  const folders = new Set((files ?? []).map((f) => f.folder)).size;
  const scored = (files ?? []).filter((f) => f.name_score != null);
  const avg = scored.length ? Math.round(scored.reduce((s, f) => s + f.name_score, 0) / scored.length) : null;

  return (
    <Modal
      wide
      title={
        <span className="flex items-center gap-2">
          <span className="grid h-7 w-7 place-items-center rounded-lg bg-zinc-950 text-white dark:bg-white dark:text-black">
            <Sparkles size={14} />
          </span>
          Renamed files
        </span>
      }
      subtitle="Sorted copies whose names did not say what they are got a clearer one. Your original files keep their names."
      onClose={onClose}
    >
      {/* summary + tools */}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap gap-1.5 text-[11.5px]">
          <span className="rounded-full border border-zinc-200 px-2.5 py-1 dark:border-zinc-800">
            <b className="num font-semibold">{files ? n(files.length) : "…"}</b> renamed
          </span>
          <span className="rounded-full border border-zinc-200 px-2.5 py-1 dark:border-zinc-800">
            in <b className="num font-semibold">{n(folders)}</b> {folders === 1 ? "folder" : "folders"}
          </span>
          {avg != null && (
            <span className="rounded-full border border-zinc-200 px-2.5 py-1 dark:border-zinc-800">
              old names matched <b className="num font-semibold">{avg}%</b> on average
            </span>
          )}
        </div>
        <div className="ml-auto flex items-center gap-2">
          <label className="relative">
            <Search size={13} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-zinc-400" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search names…"
              className="w-48 rounded-lg border border-zinc-200 bg-white py-1.5 pl-8 pr-3 text-[12.5px] outline-none placeholder:text-zinc-400 focus:border-zinc-950 dark:border-zinc-800 dark:bg-zinc-950 dark:focus:border-white" />
          </label>
          <button onClick={() => setOrder((o) => (o === "score" ? "folder" : "score"))}
            title="Change the order"
            className="flex items-center gap-1.5 rounded-lg border border-zinc-200 px-2.5 py-1.5 text-[12px] font-medium hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-900">
            <ArrowDownWideNarrow size={13} /> {order === "score" ? "Worst names first" : "By folder"}
          </button>
        </div>
      </div>

      {/* what the % means */}
      <p className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-zinc-50 px-3 py-2 text-[11.5px] text-zinc-600 dark:bg-zinc-900/60 dark:text-zinc-400">
        <span><b className="font-semibold text-zinc-800 dark:text-zinc-200">Old name match</b> = how well the original file name described what is inside (100% = it said exactly what the file is).</span>
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-red-500" /> 0–29%: said nothing</span>
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-amber-500" /> 30–59%: vague or wrong</span>
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-green-500" /> 60% or more: kept as is</span>
      </p>

      {/* the list */}
      <ul className="space-y-1.5">
        {shown.map((f) => {
          const Icon = iconFor(f.folder);
          return (
            <li key={f.id}
              className="group flex items-center gap-3 rounded-xl border border-zinc-200 bg-white px-3 py-2.5 transition hover:border-zinc-300 hover:shadow-sm dark:border-zinc-800/80 dark:bg-zinc-900/40 dark:hover:border-zinc-700">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-zinc-200 bg-zinc-50 font-mono text-[9px] font-bold text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
                {ext(f.name)}
              </span>

              <div className="min-w-0 flex-1">
                <div className="truncate text-[13px] font-semibold leading-snug" title={f.dest}>
                  {f.name.replace(/\.\w{1,4}$/, "")}
                </div>
                <div className="mt-0.5 flex min-w-0 items-center gap-1.5 text-[11.5px] text-zinc-500 dark:text-zinc-400">
                  <span className="shrink-0">was</span>
                  <span className="truncate font-mono text-[11px] text-zinc-600 dark:text-zinc-300" title={f.src}>{f.original_name}</span>
                </div>
                {f.summary && (
                  <div className="mt-0.5 truncate text-[11.5px] text-zinc-400 dark:text-zinc-500" title={f.summary}>{f.summary}</div>
                )}
              </div>

              <div className="hidden shrink-0 flex-col items-end gap-1.5 sm:flex">
                <span className="flex max-w-[200px] items-center gap-1.5 rounded-md bg-zinc-100 px-2 py-0.5 text-[11px] font-medium text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                  <Icon size={11} className="shrink-0" />
                  <span className="truncate">{prettyName(f.folder)}</span>
                </span>
                <FitBar score={f.name_score} />
              </div>

              <div className="flex shrink-0 gap-0.5">
                <button onClick={() => open(f.dest)} title="Open the file"
                  className="grid h-8 w-8 place-items-center rounded-lg text-zinc-500 hover:bg-zinc-100 hover:text-zinc-950 dark:hover:bg-zinc-800 dark:hover:text-white">
                  <ExternalLink size={14} />
                </button>
                <button onClick={() => open(f.dest.replace(/[\\/][^\\/]+$/, ""))} title="Open its folder"
                  className="grid h-8 w-8 place-items-center rounded-lg text-zinc-500 hover:bg-zinc-100 hover:text-zinc-950 dark:hover:bg-zinc-800 dark:hover:text-white">
                  <FolderOpen size={14} />
                </button>
              </div>
            </li>
          );
        })}
      </ul>

      {files && !shown.length && (
        <div className="rounded-xl border border-dashed border-zinc-200 py-10 text-center text-[12.5px] text-zinc-500 dark:border-zinc-800">
          {files.length ? "Nothing matches your search." : "No files renamed yet: every name so far fits its content."}
        </div>
      )}
      {!files && <div className="py-10 text-center text-[12.5px] text-zinc-500">Loading…</div>}
    </Modal>
  );
}
