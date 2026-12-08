import { useEffect, useState } from "react";
import { AudioLines, ExternalLink, FileText, FolderOpen, Image, Video } from "lucide-react";
import Modal from "./Modal.jsx";
import { api, bytes, duration, n } from "../lib.js";

const ICON = { photo: Image, video: Video, audio: AudioLines };

/** Browse one sorted folder: every file with Claude's summary; open it or move it elsewhere. */
export default function FolderModal({ job, folder, onClose, notify, onChanged }) {
  const [files, setFiles] = useState(null);
  const [q, setQ] = useState("");
  const canMove = !["queued", "running"].includes(job.status);
  const special = [{ key: "_review", name: "Needs review" }, { key: "_duplicates", name: "Duplicates" }];
  // a photo can only move to photo folders, a song only to audio folders, and so on
  const targetsFor = (f) => [...job.all_folders.filter((t) => (t.kind || "document") === (f.kind || "document")), ...special];

  const load = () => api(`/jobs/${job.id}/folder/${folder.key}`).then(setFiles).catch((e) => notify(e.message));
  useEffect(() => { load(); }, [folder.key, job.version]); // eslint-disable-line react-hooks/exhaustive-deps

  const move = async (f, to) => {
    try {
      await api(`/jobs/${job.id}/move`, { method: "POST", body: { file_id: f.id, to } });
      notify(`Moved ${f.name} to ${targetsFor(f).find((t) => t.key === to)?.name}.`);
      onChanged?.();
    } catch (e) {
      notify(e.message);
    }
  };
  const open = (path) => api("/open", { method: "POST", body: { path } }).catch((e) => notify(e.message));

  const shown = (files ?? []).filter((f) =>
    !q || `${f.name} ${f.original_name || ""} ${f.summary}`.toLowerCase().includes(q.toLowerCase()));
  const dir = files?.[0]?.dest?.replace(/[\\/][^\\/]+$/, "");

  return (
    <Modal
      wide
      title={folder.name}
      subtitle={files ? `${n(files.length)} ${files.length === 1 ? "file" : "files"} · ${bytes(files.reduce((s, f) => s + f.bytes, 0))}` : "Loading…"}
      onClose={onClose}
      footer={
        <>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search names and summaries…"
            className="w-64 rounded-lg border border-zinc-200 bg-white px-3 py-1.5 text-[12.5px] outline-none focus:border-zinc-950 dark:border-zinc-800 dark:bg-zinc-950" />
          {dir && (
            <button onClick={() => open(dir)}
              className="ml-auto flex items-center gap-1.5 rounded-lg border border-zinc-200 px-3 py-1.5 text-[12.5px] font-medium dark:border-zinc-800">
              <FolderOpen size={13} /> Open this folder
            </button>
          )}
        </>
      }
    >
      <ul className="divide-y divide-zinc-100 dark:divide-zinc-900">
        {shown.map((f) => {
          const Icon = ICON[f.kind] ?? FileText;
          return (
          <li key={f.id} className="flex items-center gap-3 py-2.5">
            <Icon size={16} className="shrink-0 text-zinc-400" />
            <div className="min-w-0 flex-1">
              <div className="truncate font-mono text-[12px]" title={f.src}>
                {f.name}
                {f.original_name && <span className="font-sans text-[11px] text-zinc-400"> · renamed from {f.original_name}</span>}
                {f.name_score != null && (
                  <span title="How well the original file name described what is inside (100% = exactly). Below 60% it gets a new name."
                    className={`ml-1.5 rounded px-1 font-sans text-[10.5px] font-semibold ${f.name_score >= 60
                      ? "bg-green-50 text-green-700 dark:bg-green-500/10 dark:text-green-400"
                      : "bg-red-50 text-red-700 dark:bg-red-500/10 dark:text-red-400"}`}>
                    {f.original_name ? "old name match" : "name match"} {f.name_score}%
                  </span>
                )}
              </div>
              <div className="truncate text-[12px] text-zinc-500" title={f.summary}>
                {f.summary || "–"}
                <span className="text-zinc-400"> · {f.pages ? `${f.pages} ${f.pages === 1 ? "page" : "pages"} · ` : ""}{f.duration ? `${duration(f.duration)} · ` : ""}{bytes(f.bytes)}</span>
                {f.note && <span className="text-zinc-400"> · {f.note}</span>}
              </div>
            </div>
            <button onClick={() => open(f.dest)} title="Open the file"
              className="grid h-7 w-7 place-items-center rounded-md text-zinc-500 hover:bg-zinc-100 hover:text-zinc-950 dark:hover:bg-zinc-900 dark:hover:text-white">
              <ExternalLink size={13} />
            </button>
            <select value={folder.key} disabled={!canMove} onChange={(e) => move(f, e.target.value)}
              title={canMove ? "Move to another folder" : "Available when sorting has finished"}
              className="w-44 rounded-md border border-zinc-200 bg-white px-2 py-1 text-[12px] disabled:opacity-40 dark:border-zinc-800 dark:bg-zinc-950">
              {targetsFor(f).map((t) => <option key={t.key} value={t.key}>{t.key === folder.key ? `In: ${t.name}` : `Move to ${t.name}`}</option>)}
            </select>
          </li>
          );
        })}
        {files && !shown.length && <li className="py-6 text-center text-[12.5px] text-zinc-500">Nothing here.</li>}
      </ul>
    </Modal>
  );
}
