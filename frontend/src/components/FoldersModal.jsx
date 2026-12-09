import { useState } from "react";
import { GripVertical, LoaderCircle, Plus, Sparkles, Trash2, RotateCcw } from "lucide-react";
import Modal from "./Modal.jsx";
import { Segmented } from "./ConfigPanel.jsx";
import { api, compact, KINDS } from "../lib.js";

const input =
  "w-full rounded-md border border-zinc-200 bg-white px-2 py-1.5 text-[12.5px] outline-none focus:border-zinc-950 dark:border-zinc-800 dark:bg-zinc-950 dark:focus:border-white";

export default function FoldersModal({ initial, defaults, source, recursive, model, onSave, onClose, notify }) {
  const [rows, setRows] = useState(initial.map((c) => ({ ...c })));
  const [tab, setTab] = useState("document");
  const [groupBy, setGroupBy] = useState("type");
  const [suggesting, setSuggesting] = useState(false);
  const [note, setNote] = useState(null);

  const kindOf = (r) => r.kind || "document";
  const set = (i, k, v) => setRows((r) => r.map((row, j) => (j === i ? { ...row, [k]: v } : row)));
  // [row, its place in the whole list] for the tab on screen
  const visible = rows.map((r, i) => [r, i]).filter(([r]) => kindOf(r) === tab);
  const replaceKind = (kind, list) => setRows((r) => [...r.filter((x) => kindOf(x) !== kind), ...list]);
  const addFolder = () => setRows((rs) => {
    const at = visible.length ? visible[visible.length - 1][1] : rs.length;  // above the catch-all
    return [...rs.slice(0, at), { key: "", label: "", rule: "", kind: tab }, ...rs.slice(at)];
  });

  const suggest = async () => {
    setSuggesting(true);
    setNote(null);
    try {
      const r = await api("/suggest", { method: "POST", body: { source, group_by: groupBy, recursive, model } });
      const suggestedKinds = new Set(r.folders.map((f) => kindOf(f)));
      setRows((rs) => [...rs.filter((x) => !suggestedKinds.has(kindOf(x))), ...r.folders]);
      setNote(`Claude looked at ${r.sampled} of your files and suggested ${r.folders.length} folders ` +
        `(${compact(r.tokens_in + r.tokens_out)} tokens). Edit anything, then Save.`);
    } catch (e) {
      notify(e.message);
    } finally {
      setSuggesting(false);
    }
  };

  const save = async () => {
    try {
      const saved = await api("/categories", { method: "PUT", body: rows.filter((r) => r.label.trim()) });
      onSave(saved);
    } catch (e) {
      notify(e.message);
    }
  };

  return (
    <Modal
      wide
      title="Folders"
      subtitle="Claude puts each file into one of these. The rule is what Claude reads to decide. The last folder of each type catches everything else."
      onClose={onClose}
      footer={
        <>
          <button onClick={() => replaceKind(tab, defaults.filter((c) => kindOf(c) === tab).map((c) => ({ ...c })))}
            className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-[12px] text-zinc-500 hover:text-zinc-950 dark:hover:text-white">
            <RotateCcw size={12} /> Standard folders
          </button>
          <button onClick={onClose} className="ml-auto rounded-lg border border-zinc-200 px-3 py-1.5 text-[12.5px] dark:border-zinc-800">
            Cancel
          </button>
          <button onClick={save}
            className="rounded-lg bg-zinc-950 px-4 py-1.5 text-[12.5px] font-semibold text-white dark:bg-white dark:text-black">
            Save folders
          </button>
        </>
      }
    >
      <div className="mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-dashed border-zinc-300 p-3 dark:border-zinc-700">
        <Sparkles size={15} />
        <div className="min-w-0 flex-1 text-[12.5px]">
          <b>Not sure what's in there?</b> Let Claude look at a sample of your files and suggest folders.
        </div>
        <Segmented value={groupBy} onChange={setGroupBy}
          options={[["type", "By document type"], ["client", "By client / project"]]} />
        <button onClick={suggest} disabled={suggesting || !source}
          className="flex items-center gap-1.5 rounded-lg bg-zinc-950 px-3 py-1.5 text-[12px] font-semibold text-white disabled:opacity-40 dark:bg-white dark:text-black">
          {suggesting ? <LoaderCircle size={13} className="animate-spin" /> : <Sparkles size={12} />}
          {suggesting ? "Looking…" : "Suggest folders"}
        </button>
        {!source && <span className="w-full text-[11px] text-zinc-500">Choose a folder first.</span>}
        {note && <span className="w-full text-[11.5px] text-zinc-600 dark:text-zinc-400">{note}</span>}
      </div>

      <div className="mb-3">
        <Segmented value={tab} onChange={setTab} options={KINDS} />
      </div>

      <div className="grid grid-cols-[16px_200px_1fr_28px] items-center gap-x-2 gap-y-1.5">
        <span />
        <span className="label">Folder name</span>
        <span className="label">What goes in it</span>
        <span />
        {visible.map(([r, i]) => (
          <div key={i} className="contents">
            <GripVertical size={13} className="text-zinc-300 dark:text-zinc-700" />
            <input className={input} value={r.label} onChange={(e) => set(i, "label", e.target.value)} />
            <input className={input} value={r.rule} onChange={(e) => set(i, "rule", e.target.value)}
              placeholder="e.g. bills from suppliers asking for payment" />
            <button onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))} disabled={visible.length <= 1}
              className="grid h-7 w-7 place-items-center rounded-md text-zinc-400 hover:bg-zinc-100 hover:text-zinc-950 disabled:opacity-30 dark:hover:bg-zinc-900 dark:hover:text-white"
              aria-label="Remove folder">
              <Trash2 size={13} />
            </button>
          </div>
        ))}
      </div>
      <button
        onClick={addFolder}
        className="mt-3 flex items-center gap-1.5 rounded-lg border border-zinc-200 px-3 py-1.5 text-[12px] font-medium hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-900">
        <Plus size={13} /> Add folder
      </button>
    </Modal>
  );
}
