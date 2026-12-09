import { FolderOpen, Play, Square, Trash2, Sparkles, Type, LoaderCircle, Pencil, ShieldCheck } from "lucide-react";
import FolderChips from "./FolderChips.jsx";
import { bytes, duration, KINDS, n } from "../lib.js";

const DEFAULT_FORMATS = {
  document: [".pdf", ".docx", ".doc", ".pptx", ".pptm", ".ppt", ".xlsx", ".xlsm", ".xls", ".csv"],
  photo: [".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".bmp", ".tif", ".tiff"],
  video: [".mp4", ".mov", ".m4v", ".3gp", ".avi", ".mkv", ".webm"],
  audio: [".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg", ".opus"],
};

export function Segmented({ value, onChange, options, disabled }) {
  return (
    <div className={`inline-flex rounded-lg border border-zinc-200 p-0.5 dark:border-zinc-800 ${disabled ? "opacity-40" : ""}`}>
      {options.map(([v, label, Icon]) => (
        <button
          key={v}
          type="button"
          disabled={disabled}
          onClick={() => onChange(v)}
          className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] font-medium transition ${
            value === v
              ? "bg-zinc-950 text-white dark:bg-white dark:text-black"
              : "text-zinc-600 hover:text-zinc-950 dark:text-zinc-400 dark:hover:text-white"
          }`}
        >
          {Icon && <Icon size={12} />}
          {label}
        </button>
      ))}
    </div>
  );
}

function PathField({ label, value, onChange, onBrowse, placeholder, hint, disabled }) {
  return (
    <label className="block min-w-0 flex-1">
      <span className="label">{label}</span>
      <div className="mt-1 flex gap-1.5">
        <input
          value={value}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          spellCheck={false}
          className="min-w-0 flex-1 rounded-lg border border-zinc-200 bg-white px-3 py-2 font-mono text-[12.5px] outline-none placeholder:text-zinc-400 focus:border-zinc-950 disabled:opacity-60 dark:border-zinc-800 dark:bg-zinc-950 dark:focus:border-white"
        />
        <button
          type="button"
          onClick={onBrowse}
          disabled={disabled}
          className="flex items-center gap-1.5 rounded-lg border border-zinc-200 px-3 text-[12px] font-medium hover:bg-zinc-50 disabled:opacity-50 dark:border-zinc-800 dark:hover:bg-zinc-900"
        >
          <FolderOpen size={13} /> Browse
        </button>
      </div>
      <div className="mt-1 h-4 truncate text-[11px]">{hint}</div>
    </label>
  );
}

// Claude models to choose from. `speed`: rough seconds per batch of files, for the time estimate.
export const MODELS = [
  { id: "haiku", label: "Haiku", speed: 25, tags: [["Cheapest", "good"], ["Fastest", "good"], ["Lower accuracy", "bad"]] },
  { id: "sonnet", label: "Sonnet", speed: 40, tags: [["Medium cost", "ok"], ["Fast", "good"], ["High accuracy", "good"]] },
  { id: "opus", label: "Opus", speed: 70, tags: [["Costliest", "bad"], ["Slowest", "bad"], ["Best accuracy", "good"]] },
];
// green = good, yellow = in between, red = the trade-off; readable in both themes
const TAG_TONE = {
  good: "border-green-200 bg-green-50 text-green-700 dark:border-green-500/30 dark:bg-green-500/10 dark:text-green-400",
  ok: "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-400",
  bad: "border-red-200 bg-red-50 text-red-700 dark:border-red-500/30 dark:bg-red-500/10 dark:text-red-400",
};
const modelOf = (id) => MODELS.find((m) => m.id === id) || MODELS[1];

const estimate = (count, mode, health, model) => {
  if (!count) return null;
  if (mode === "keywords") return Math.max(count / 300, 2);
  const batches = Math.ceil(count / (health?.batch || 25));
  return Math.ceil(batches / (health?.workers || 4)) * modelOf(model).speed + 10;
};

export default function ConfigPanel({
  cfg, setCfg, source, health, categories, running, canRemove, busy,
  onStart, onStop, onRemove, onBrowse, onEditFolders, resumeLeft, hasKind,
}) {
  const set = (k) => (v) => setCfg((c) => ({ ...c, [k]: v }));
  const selectedKinds = cfg.kinds ?? KINDS.map(([k]) => k);
  const toggleKind = (kind) => {
    const next = selectedKinds.includes(kind)
      ? selectedKinds.filter((k) => k !== kind)
      : KINDS.map(([k]) => k).filter((k) => k === kind || selectedKinds.includes(k));
    set("kinds")(next);
  };
  const selectedTotal = source?.exists
    ? (source.kinds ? selectedKinds.reduce((s, k) => s + (source.kinds[k] || 0), 0) : source.count)
    : 0;
  const count = source?.exists ? (cfg.limit ? Math.min(cfg.limit, selectedTotal) : selectedTotal) : 0;
  const model = modelOf(cfg.model || health?.model);
  const eta = estimate(count, cfg.mode, health, model.id);

  const sourceHint = !cfg.source ? (
    <span className="text-zinc-400">Paste a folder path or click Browse</span>
  ) : source === null ? (
    <span className="text-zinc-400">Checking…</span>
  ) : source.exists ? (
    <span className="flex items-center gap-1.5 text-zinc-700 dark:text-zinc-300">
      <span className="relative flex h-1.5 w-1.5">
        <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-zinc-950 opacity-50 dark:bg-white" />
        <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-zinc-950 dark:bg-white" />
      </span>
      <b className="num">{n(source.count)}</b> files found · {bytes(source.bytes)} · updating live
    </span>
  ) : (
    <span className="text-zinc-950 underline decoration-dotted dark:text-white">Folder not found</span>
  );

  const destHint = (
    <span className="text-zinc-400">
      {cfg.destination ? "Sorted copies go here" : `Default: ${source?.default_destination ?? "<source> (sorted)"}`}
    </span>
  );

  const claudeMissing = cfg.mode === "claude" && health && !health.claude_code;
  const shown = cfg.mode === "keywords" ? null : categories.filter((c) => hasKind(c.kind));

  return (
    <div className="rounded-xl border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-950">
      <div className="flex flex-col gap-3 lg:flex-row">
        <PathField label="Folder to sort" value={cfg.source} onChange={set("source")} onBrowse={() => onBrowse("source")}
          placeholder="D:\My files" hint={sourceHint} disabled={running} />
        <PathField label="Put sorted copies in" value={cfg.destination} onChange={set("destination")}
          onBrowse={() => onBrowse("destination")} placeholder="(optional)" hint={destHint} disabled={running} />
      </div>

      {/* folders */}
      <div className="mt-1 flex items-start gap-3 border-t border-zinc-100 pt-3 dark:border-zinc-900">
        <span className="label mt-1.5 shrink-0">Folders</span>
        {shown ? <FolderChips folders={shown} /> : (
          <span className="min-w-0 flex-1 py-1 text-[11.5px] text-zinc-500">
            Keyword mode uses fixed folders and goes by names and file details only. Switch to Claude to use your own.
          </span>
        )}
        {shown && (
          <button type="button" onClick={onEditFolders} disabled={running}
            className="flex shrink-0 items-center gap-1.5 rounded-lg border border-zinc-200 px-3 py-1.5 text-[12px] font-medium hover:bg-zinc-50 disabled:opacity-40 dark:border-zinc-800 dark:hover:bg-zinc-900">
            <Pencil size={12} /> Edit folders
          </button>
        )}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-3">
        <div className="flex items-center gap-2">
          <span className="label">Engine</span>
          <Segmented value={cfg.mode} onChange={set("mode")} disabled={running}
            options={[["claude", "Claude (your plan)", Sparkles], ["keywords", "Keywords (free)", Type]]} />
        </div>
        {cfg.mode === "claude" && (
          <div className="flex items-center gap-2">
            <span className="label">Model</span>
            <Segmented value={model.id} onChange={set("model")} disabled={running}
              options={MODELS.map((m) => [m.id, m.label])} />
            <span className="flex flex-wrap gap-1">
              {model.tags.map(([text, tone]) => (
                <span key={text} className={`rounded-md border px-1.5 py-0.5 text-[11px] font-semibold ${TAG_TONE[tone]}`}>{text}</span>
              ))}
            </span>
          </div>
        )}
        {cfg.mode === "claude" && (
          <label className="flex cursor-pointer items-center gap-2 text-[12px] text-zinc-600 dark:text-zinc-400"
            title="Sorted copies named like xyz.pdf or scan001.pdf get a clear name, e.g. Receipt - Airtel bill - 2026-03-12.pdf. Your originals keep their names.">
            <input type="checkbox" checked={!!cfg.rename} disabled={running}
              onChange={(e) => set("rename")(e.target.checked)} className="accent-zinc-950 dark:accent-white" />
            Rename unclear file names
          </label>
        )}
        <label className="flex cursor-pointer items-center gap-2 text-[12px] text-zinc-600 dark:text-zinc-400">
          <input type="checkbox" checked={!!cfg.limit} disabled={running}
            onChange={(e) => set("limit")(e.target.checked ? 50 : 0)} className="accent-zinc-950 dark:accent-white" />
          Try 50 files first
        </label>
        <label className="flex cursor-pointer items-center gap-2 text-[12px] text-zinc-600 dark:text-zinc-400">
          <input type="checkbox" checked={cfg.recursive} disabled={running}
            onChange={(e) => set("recursive")(e.target.checked)} className="accent-zinc-950 dark:accent-white" />
          Include subfolders
        </label>
      </div>

      {/* file types to include */}
      <div className="mt-3 flex flex-col gap-2 border-t border-zinc-100 pt-3 sm:flex-row sm:items-start sm:gap-3 dark:border-zinc-900">
        <span className="label mt-1.5 shrink-0">File types</span>
        <div className="grid min-w-0 flex-1 grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
          {KINDS.map(([kind, label]) => {
            const checked = selectedKinds.includes(kind);
            const exts = (health?.formats?.[kind] || DEFAULT_FORMATS[kind]).join(", ");
            const kindCount = source?.exists ? (source.kinds?.[kind] ?? 0) : null;
            return (
              <label
                key={kind}
                className={`flex cursor-pointer items-start gap-2 rounded-lg border px-2.5 py-2 transition ${
                  checked
                    ? "border-zinc-300 bg-zinc-50/70 dark:border-zinc-700 dark:bg-zinc-900/50"
                    : "border-zinc-200 opacity-55 dark:border-zinc-800"
                } ${running ? "cursor-default opacity-70" : ""}`}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={running}
                  onChange={() => toggleKind(kind)}
                  className="mt-0.5 shrink-0 accent-zinc-950 dark:accent-white"
                />
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5 text-[12px] font-medium text-zinc-900 dark:text-zinc-100">
                    {label}
                    {kindCount !== null && (
                      <span className="num rounded border border-zinc-200 px-1 font-mono text-[10px] font-semibold text-zinc-500 dark:border-zinc-700 dark:text-zinc-400">
                        {n(kindCount)}
                      </span>
                    )}
                  </span>
                  <span className="mt-0.5 block break-words font-mono text-[10.5px] leading-snug text-zinc-500 dark:text-zinc-400">
                    {exts}
                  </span>
                </span>
              </label>
            );
          })}
        </div>
      </div>

      {!selectedKinds.length && (
        <p className="mt-2 text-[11.5px] text-amber-700 dark:text-amber-400">
          Select at least one file type to sort.
        </p>
      )}

      <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
        {eta && !running && (
          <span className="text-[11.5px] text-zinc-500">
            {n(count)} files · about {duration(eta)}
          </span>
        )}
        <button type="button" onClick={onRemove} disabled={running || !canRemove || busy}
          title="Deletes the sorted copies. Your original files are never touched."
          className="flex items-center gap-1.5 rounded-lg border border-zinc-200 px-3 py-2 text-[12.5px] font-medium hover:bg-zinc-50 disabled:opacity-40 dark:border-zinc-800 dark:hover:bg-zinc-900">
          <Trash2 size={13} /> Remove sorted copies
        </button>
        {running ? (
          <button type="button" onClick={onStop}
            className="flex items-center gap-1.5 rounded-lg border border-zinc-950 px-4 py-2 text-[12.5px] font-semibold dark:border-white">
            <Square size={12} fill="currentColor" /> Stop
          </button>
        ) : (
          <button type="button" onClick={onStart} disabled={!source?.exists || !selectedTotal || !selectedKinds.length || busy || claudeMissing}
            className="flex items-center gap-1.5 rounded-lg bg-zinc-950 px-4 py-2 text-[12.5px] font-semibold text-white hover:bg-zinc-800 disabled:opacity-30 dark:bg-white dark:text-black dark:hover:bg-zinc-200">
            {busy ? <LoaderCircle size={14} className="animate-spin" /> : <Play size={13} fill="currentColor" />}
            {resumeLeft ? `Continue sorting · ${n(resumeLeft)} left` : "Start sorting"}
          </button>
        )}
      </div>

      <p className="mt-3 flex items-center gap-1.5 text-[11.5px] text-zinc-500">
        <ShieldCheck size={13} className="shrink-0" />
        <span>
          Your files are only read, never changed{cfg.mode === "claude" && cfg.rename ? " (only the sorted copies get new names)" : ""}.
          {cfg.mode === "claude" && health?.claude_code && " Uses your Claude plan, no API key."}
        </span>
      </p>

      {cfg.mode === "claude" && selectedKinds.includes("audio") && source?.kinds?.audio > 0 && (
        <p className="mt-1.5 text-[11.5px] text-zinc-500">
          Audio without artist details is listened to on this computer, which takes longer.
          {!health?.speech_cached && " The first time, a one-time download of about 500 MB is needed."}
        </p>
      )}

      {claudeMissing && (
        <p className="mt-2 rounded-lg border border-dashed border-zinc-300 px-3 py-2 text-[12px] text-zinc-600 dark:border-zinc-700 dark:text-zinc-400">
          Claude Code was not found on this computer. Install it from claude.com/claude-code, run <code className="font-mono">claude</code> once
          to sign in, then restart the backend. Or switch the engine to <b>Keywords (free)</b>.
        </p>
      )}
    </div>
  );
}
