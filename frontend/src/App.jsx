import { useCallback, useEffect, useRef, useState } from "react";
import { LayoutGroup, motion } from "motion/react";
import { AlertTriangle, FolderOpen, Hourglass, Moon, Sun, Trash2 } from "lucide-react";
import ConfigPanel from "./components/ConfigPanel.jsx";
import StatsRow from "./components/StatsRow.jsx";
import FolderGrid from "./components/FolderGrid.jsx";
import Globe from "./components/Globe.jsx";
import FoldersModal from "./components/FoldersModal.jsx";
import FolderModal from "./components/FolderModal.jsx";
import RenamedModal from "./components/RenamedModal.jsx";
import ConfirmDialog from "./components/ConfirmDialog.jsx";
import { api, duration, KINDS, n } from "./lib.js";

const ALL_KINDS = KINDS.map(([k]) => k);

const saved = (k, d) => {
  try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; }
};

const TERMINAL = ["done", "cancelled", "error"];

export default function App() {
  const [dark, setDark] = useState(() => saved("dark", false));
  const [cfg, setCfg] = useState(() => {
    const init = { source: "", destination: "", mode: "claude", recursive: false, limit: 0, kinds: ALL_KINDS, ...saved("cfg", {}) };
    if (!Array.isArray(init.kinds)) init.kinds = ALL_KINDS;
    return init;
  });
  const selectedKinds = cfg.kinds ?? ALL_KINDS;
  const selectedKindsKey = selectedKinds.join(",");
  const [source, setSource] = useState(null);     // live scan of the source folder
  const [health, setHealth] = useState(null);
  const [categories, setCategories] = useState([]);
  const [keywordFolders, setKeywordFolders] = useState([]);
  const [defaults, setDefaults] = useState([]);
  const [job, setJob] = useState(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState(null);
  const [canRemove, setCanRemove] = useState(() => saved("canRemove", false));
  const [editing, setEditing] = useState(false);
  const [openFolder, setOpenFolder] = useState(null);
  const [showRenamed, setShowRenamed] = useState(false);
  const [flying, setFlying] = useState(() => new Set());   // sorted files whose page is still flying to its card
  const esRef = useRef(null);
  const resumedRef = useRef(null);
  const toastTimer = useRef(null);

  const running = job && !TERMINAL.includes(job.status);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("dark", JSON.stringify(dark));
  }, [dark]);
  useEffect(() => localStorage.setItem("cfg", JSON.stringify(cfg)), [cfg]);
  useEffect(() => localStorage.setItem("canRemove", JSON.stringify(canRemove)), [canRemove]);
  useEffect(() => {
    api("/health").then(setHealth).catch(() => setHealth(null));
    api("/categories").then(setCategories).catch(() => {});
    api("/categories/default").then(setDefaults).catch(() => {});
    api("/categories/keywords").then(setKeywordFolders).catch(() => {});
  }, []);

  const notify = useCallback((msg) => {
    setToast(msg);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 6000);
  }, []);

  // ---- live source detection: debounce on typing, then re-scan every 2s ----
  useEffect(() => {
    if (!cfg.source.trim()) { setSource(null); return; }
    let alive = true;
    const q = new URLSearchParams({ path: cfg.source, recursive: cfg.recursive, destination: cfg.destination });
    const tick = () => api(`/scan?${q}`).then((r) => alive && setSource(r)).catch(() => {});
    setSource(null);
    const t0 = setTimeout(tick, 350);
    const iv = setInterval(tick, 2000);
    return () => { alive = false; clearTimeout(t0); clearInterval(iv); };
  }, [cfg.source, cfg.recursive, cfg.destination]);

  // ---- what an earlier run already sorted from this folder (read from the sorted folder's progress file) ----
  const [previous, setPrevious] = useState(null);
  const jobDone = job ? TERMINAL.includes(job.status) : null;
  useEffect(() => {
    if (jobDone) api("/health").then(setHealth).catch(() => {});
  }, [jobDone]);
  useEffect(() => {
    if (!cfg.source.trim() || !source?.exists || !selectedKinds.length) { setPrevious(null); return; }
    let alive = true;
    const q = new URLSearchParams({ path: cfg.source, recursive: cfg.recursive, destination: cfg.destination });
    selectedKinds.forEach((k) => q.append("kinds", k));
    const t = setTimeout(() => api(`/progress?${q}`).then((r) => alive && setPrevious(r.exists ? r : null)).catch(() => {}), 400);
    return () => { alive = false; clearTimeout(t); };
  }, [cfg.source, cfg.recursive, cfg.destination, source?.exists, jobDone, selectedKindsKey]);

  // ---- a sample of the folder's files, so the globe shows real pages before sorting ----
  const [previews, setPreviews] = useState([]);
  useEffect(() => {
    if (!source?.exists || !source.count || !selectedKinds.length) { setPreviews([]); return; }
    let alive = true;
    const q = new URLSearchParams({ path: cfg.source, recursive: cfg.recursive, destination: cfg.destination });
    selectedKinds.forEach((k) => q.append("kinds", k));
    api(`/previews?${q}`).then((r) => alive && setPreviews(r.files)).catch(() => {});
    return () => { alive = false; };
  }, [source?.exists, source?.count, cfg.source, cfg.recursive, cfg.destination, selectedKindsKey]);

  // ---- live job updates over server-sent events ----
  const follow = useCallback((id) => {
    esRef.current?.close();
    const es = new EventSource(`/api/jobs/${id}/events`);
    esRef.current = es;
    es.onmessage = (e) => {
      const s = JSON.parse(e.data);
      setJob(s);
      if (s.processed > 0) setCanRemove(true);
      // carried on from a stopped run: say so once
      if (s.resumed > 0 && s.status === "running" && resumedRef.current !== s.id) {
        resumedRef.current = s.id;
        notify(`Carrying on from last time: ${s.resumed.toLocaleString()} files were already sorted, so they are skipped.`);
      }
      if (TERMINAL.includes(s.status)) {
        es.close();
        if (s.status === "error" && s.stop) setStopped(s); // plan limit, signed out…: a pop-up that stays
        else if (s.status === "error" && s.error) notify(s.error);
      }
    };
    es.onerror = () => {
      es.close();
      api(`/jobs/${id}`).then(setJob).catch(() => {});
    };
    localStorage.setItem("lastJob", JSON.stringify(id));
  }, [notify]);

  // reconnect to the last sort after a page refresh
  useEffect(() => {
    const id = saved("lastJob", null);
    if (id) api(`/jobs/${id}`).then((s) => { setJob(s); if (!TERMINAL.includes(s.status)) follow(id); }).catch(() => {});
    return () => esRef.current?.close();
  }, [follow]);

  // keep the open folder in sync while files land
  useEffect(() => {
    if (!openFolder || !job) return;
    const fresh = [...job.categories, ...job.special].find((c) => c.key === openFolder.key);
    if (fresh && fresh.count !== openFolder.count) setOpenFolder(fresh);
  }, [job, openFolder]);

  const start = async () => {
    setBusy(true);
    try {
      const { id } = await api("/jobs", { method: "POST", body: cfg });
      setJob(null);
      follow(id);
    } catch (e) {
      notify(e.message);
    } finally {
      setBusy(false);
    }
  };

  const stop = () => job && api(`/jobs/${job.id}/cancel`, { method: "POST" });

  // ---- a sort that stopped early (plan limit, signed out, Claude missing) ----
  const [stopped, setStopped] = useState(null);
  const finishWithKeywords = async () => {
    setBusy(true);
    try {
      const { id } = await api("/jobs", { method: "POST", body: { ...cfg, finish_with_keywords: true } });
      setStopped(null);
      setJob(null);
      follow(id);
    } catch (e) {
      notify(e.message);
    } finally {
      setBusy(false);
    }
  };

  const [askRemove, setAskRemove] = useState(false);
  const removeCopies = async () => {
    setBusy(true);
    try {
      const r = await api("/remove-copies", { method: "POST", body: { source: cfg.source, destination: cfg.destination } });
      notify(`Removed ${n(r.removed)} sorted copies. Your originals are unchanged.`);
      setJob(null);
      setCanRemove(false);
      localStorage.removeItem("lastJob");
    } catch (e) {
      notify(e.message);
    } finally {
      setBusy(false);
      setAskRemove(false);
    }
  };

  const browse = async (field) => {
    try {
      const { path } = await api("/pick-folder", { method: "POST" });
      if (path) setCfg((c) => ({ ...c, [field]: path }));
    } catch (e) {
      notify(e.message);
    }
  };

  const norm = (p = "") => p.trim().replace(/[\\/]+/g, "/").replace(/\/$/, "").toLowerCase();
  const samePath = (a, b) => norm(a) === norm(b);
  // the sort shown: one running now (or just run on this folder), else what an earlier run saved for this folder
  const live = job && (running || samePath(job.source, cfg.source)) ? job : null;
  const view = live ?? (previous ? { ...previous, previous: true, status: "paused" } : null);
  const destination = live?.destination || cfg.destination || source?.default_destination;
  const openDest = () => destination && api("/open", { method: "POST", body: { path: destination } }).catch((e) => notify(e.message));

  // every folder gets a card from the start (empty ones dashed, like Duplicates), in the folder-list order
  const empty = (key, name, kind) => ({ key, name, kind, count: 0, bytes: 0, recent: [] });
  // photo, video and audio folders show only when selected and the chosen folder has such files
  const selectedCount = source?.exists
    ? (source.kinds ? selectedKinds.reduce((s, k) => s + (source.kinds[k] || 0), 0) : source.count)
    : 0;
  const hasKind = (kind) => {
    const k = kind || "document";
    if (!selectedKinds.includes(k)) return false;
    return source?.exists && source.count ? !!source.kinds?.[k] : k === "document";
  };
  const plan = live ? live.all_folders.map((f) => [f.key, f.name, f.kind])
    : (cfg.mode === "claude" ? categories : keywordFolders).map((c) => [c.key, c.label, c.kind]);
  const used = new Map((view?.categories ?? []).map((c) => [c.key, c]));
  const regular = [...plan.filter(([k, , kind]) => used.has(k) || hasKind(kind))
                          .map(([k, name, kind]) => used.get(k) ?? empty(k, name, kind)),
                   ...(view?.categories ?? []).filter((c) => !plan.some(([k]) => k === c.key))];
  const special = view?.special ?? [
    { key: "_duplicates", name: "Duplicates", count: 0, bytes: 0, recent: [] },
    { key: "_review", name: "Needs review", count: 0, bytes: 0, recent: [] },
  ];
  const folderName = (cfg.source || "").split(/[\\/]/).filter(Boolean).pop() || "your files";
  const eta = job && running && job.processed > 0 ? (job.elapsed / job.processed) * (job.total - job.processed) : null;
  const preparing = running && job.total && job.prepared < job.total;

  return (
    <div className="mx-auto flex min-h-full max-w-[1400px] flex-col gap-4 px-5 py-5">
      <header className="flex flex-wrap items-center gap-3">
        <div className="mr-1 flex items-center gap-2.5 border-r border-zinc-200 pr-4 dark:border-zinc-800">
          <img src="/icon.png" alt="" className="h-10 w-10" />
          <div className="leading-tight">
            <h1 className="text-[22px] font-bold tracking-tight">Sortify</h1>
            <p className="text-[10.5px] font-medium text-zinc-500">Powered by Claude</p>
          </div>
        </div>
        <h2 className="text-[15px] font-semibold tracking-tight">Sorting {folderName}</h2>
        {source?.exists && (
          <span className="num rounded-md border border-zinc-200 px-1.5 py-0.5 font-mono text-[11px] font-semibold dark:border-zinc-800">
            {n(live?.total || source.count)}
          </span>
        )}
        <span className="max-w-[40ch] truncate font-mono text-[11.5px] text-zinc-500">{cfg.source}</span>

        <div className="ml-auto flex items-center gap-2">
          {live && (
            <span className="flex items-center gap-2 rounded-full border border-zinc-200 px-3 py-1 text-[12px] dark:border-zinc-800">
              <span className={`h-1.5 w-1.5 rounded-full bg-zinc-950 dark:bg-white ${running ? "animate-pulse" : ""}`} />
              {preparing ? `Reading files ${n(job.prepared)}/${n(job.total)}` : job.phase}
              <span className="text-zinc-400">
                · {duration(job.elapsed)}{eta != null ? ` · ~${duration(eta)} left` : ""}
              </span>
            </span>
          )}
          {!live && previous && (
            <span className="flex items-center gap-2 rounded-full border border-amber-300 bg-amber-50 px-3 py-1 text-[12px] text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300"
              title={previous.saved ? `Progress saved ${previous.saved}` : undefined}>
              <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
              {previous.left ? `Paused · ${n(previous.processed)} of ${n(previous.total)} done · ${n(previous.left)} left`
                             : `All ${n(previous.total)} files already sorted`}
            </span>
          )}
          {view && view.processed > 0 && (
            <button onClick={openDest}
              className="flex items-center gap-1.5 rounded-lg border border-zinc-200 px-3 py-1.5 text-[12px] font-medium hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-900">
              <FolderOpen size={13} /> Open sorted folder
            </button>
          )}
          <button onClick={() => setDark((d) => !d)} aria-label="Toggle theme"
            className="grid h-8 w-8 place-items-center rounded-lg border border-zinc-200 hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-900">
            {dark ? <Sun size={14} /> : <Moon size={14} />}
          </button>
        </div>
      </header>

      <ConfigPanel
        cfg={cfg} setCfg={setCfg} source={source} health={health} categories={categories}
        running={running} busy={busy} canRemove={canRemove || !!previous}
        resumeLeft={!live && previous ? previous.left : null}
        onStart={start} onStop={stop} onRemove={() => setAskRemove(true)} onBrowse={browse}
        onEditFolders={() => setEditing(true)} hasKind={hasKind}
      />

      {live?.warnings?.filter((w) => !w.startsWith("Carrying on")).map((w) => (
        <p key={w} className="flex items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-[12px] text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
          <AlertTriangle size={13} className="shrink-0" /> {w}
        </p>
      ))}

      <StatsRow source={source} job={view} onRenamed={live ? () => setShowRenamed(true) : undefined} />

      <LayoutGroup>
        <Globe job={live} idleCount={!source?.exists ? 0 : previous ? previous.left : (cfg.limit ? Math.min(cfg.limit, selectedCount) : selectedCount)} previews={previews} setHidden={setFlying} pending={flying.size} />

        {regular.length ? (
          <div>
            <FolderGrid collapsible title={`Folders${live?.status === "done" ? " · click one to see every file" : ""}`}
              total={view?.sorted ?? 0} cards={regular} onOpen={live ? setOpenFolder : undefined} flying={flying} jobId={live?.id} />
            {!view && (
              <p className="mt-2.5 px-1 text-[11px] text-zinc-500">
                {cfg.mode === "claude"
                  ? "Claude reads each file, picks one of these folders and writes a one-line summary."
                  : "Keyword mode always uses these fixed folders."}
              </p>
            )}
          </div>
        ) : (
          <div className="grid h-32 place-items-center rounded-xl border border-dashed border-zinc-200 text-center text-[12.5px] text-zinc-400 dark:border-zinc-800">
            Folders fill up here as files are sorted.
          </div>
        )}

        <div>
          <FolderGrid title="Set aside" tone="special" total={(view?.duplicates ?? 0) + (view?.review ?? 0)}
            cards={special} onOpen={live ? setOpenFolder : undefined} flying={flying} jobId={live?.id} />
          <p className="mt-2.5 px-1 text-[11px] leading-relaxed text-zinc-500">
            <b>Duplicates</b>: identical files, the same text saved again, or the same picture resized. One copy is sorted normally.
            <br />
            <b>Needs review</b>: files Claude couldn't label.
          </p>
        </div>
      </LayoutGroup>

      {editing && (
        <FoldersModal
          initial={categories} defaults={defaults} source={source?.exists ? cfg.source : ""} recursive={cfg.recursive} model={cfg.model}
          notify={notify} onClose={() => setEditing(false)}
          onSave={(c) => { setCategories(c); setEditing(false); notify(`Saved ${c.length} folders.`); }}
        />
      )}
      {showRenamed && job && <RenamedModal job={job} notify={notify} onClose={() => setShowRenamed(false)} />}
      {openFolder && job && (
        <FolderModal job={job} folder={openFolder} notify={notify} onClose={() => setOpenFolder(null)}
          onChanged={() => api(`/jobs/${job.id}`).then(setJob).catch(() => {})} />
      )}

      <ConfirmDialog
        open={!!stopped} warn icon={stopped?.stop?.kind === "limit" ? Hourglass : AlertTriangle} busy={busy}
        title={{ limit: "Your Claude plan limit was reached", auth: "Claude needs you to sign in again",
                 missing: "Claude Code is not installed" }[stopped?.stop?.kind] || "Sorting stopped"}
        confirmLabel={busy ? "Starting…" : "Finish the rest with Keywords (free)"}
        cancelLabel={stopped?.stop?.kind === "limit" ? "OK, I'll continue later" : "OK"}
        onConfirm={stopped?.stop?.kind === "limit" ? finishWithKeywords : undefined}
        onCancel={() => setStopped(null)}
      >
        {stopped && (() => {
          const left = Math.max(stopped.total - stopped.processed, 0);
          const kind = stopped.stop.kind;
          return (
            <>
              {kind === "limit" && <>Sorting stopped safely. </>}
              <b className="text-zinc-900 dark:text-zinc-100">{n(stopped.processed)} of {n(stopped.total)}</b> files are sorted and
              stay in their folders; nothing is lost.
              {kind === "limit" && stopped.stop.resets && (
                <span className="mt-2.5 flex items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-[12px] font-medium text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
                  <Hourglass size={13} className="shrink-0" /> Your limit resets {/^\d/.test(stopped.stop.resets) ? "at " : ""}{stopped.stop.resets}
                </span>
              )}
              <span className="mt-2.5 block">
                {kind === "limit" && <>When it resets, press <b>Start sorting</b> again: it carries on with the {n(left)} files left and
                  skips the ones already done. Or finish them now with free keywords (less accurate; Claude re-checks them next time).</>}
                {kind === "auth" && <>Open a terminal, type <code className="rounded bg-zinc-100 px-1 font-mono dark:bg-zinc-900">claude</code>,
                  sign in, then press <b>Start sorting</b> again: it carries on with the {n(left)} files left.</>}
                {kind === "missing" && <>Install Claude Code (claude.com/claude-code), sign in once, then restart the sorter.
                  Or switch the engine to <b>Keywords (free)</b>.</>}
              </span>
              <span className="mt-2 block truncate text-[11px] text-zinc-400" title={stopped.stop.message}>Claude said: {stopped.stop.message}</span>
            </>
          );
        })()}
      </ConfirmDialog>

      <ConfirmDialog
        open={askRemove} danger icon={Trash2} busy={busy}
        title="Delete the sorted copies?"
        confirmLabel={busy ? "Deleting…" : "Delete copies"}
        onConfirm={removeCopies} onCancel={() => setAskRemove(false)}
      >
        {view?.processed ? <>This removes the <b className="text-zinc-900 dark:text-zinc-100">{n(view.processed)} copies</b> made by the last sort</> : <>This removes the copies made by the last sort</>}
{(job?.destination || cfg.destination || source?.default_destination) ? " from:" : "."}
        {(job?.destination || cfg.destination || source?.default_destination) && (
          <span title={job?.destination || cfg.destination || source?.default_destination}
            className="mt-1.5 block truncate rounded-md border border-zinc-200 px-2 py-1 font-mono text-[11px] text-zinc-800 [direction:rtl] dark:border-zinc-800 dark:text-zinc-200">
            {"‎"}{job?.destination || cfg.destination || source?.default_destination}
          </span>
        )}
        <span className="mt-2.5 flex items-center gap-2 rounded-lg bg-zinc-50 px-3 py-2 text-[12px] text-zinc-700 dark:bg-zinc-900 dark:text-zinc-300">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />
          Your original files are not touched.
        </span>
      </ConfirmDialog>

      {toast && (
        <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
          className="fixed bottom-5 left-1/2 z-50 max-w-xl -translate-x-1/2 rounded-xl bg-zinc-950 px-4 py-3 text-[12.5px] text-white shadow-xl dark:bg-white dark:text-black">
          {toast}
        </motion.div>
      )}
    </div>
  );
}
