import { useEffect, useRef } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Loader2 } from "lucide-react";

/**
 * A small confirmation pop-up in the dashboard's own style (replaces window.confirm).
 * Cancel has focus by default, so pressing Enter never deletes by accident. Esc or a click outside cancels.
 */
export default function ConfirmDialog({ open, icon: Icon, title, children, confirmLabel = "OK", cancelLabel = "Cancel",
  danger, warn, busy, onConfirm, onCancel }) {
  const cancelRef = useRef(null);
  useEffect(() => {
    if (!open) return;
    cancelRef.current?.focus();
    const k = (e) => e.key === "Escape" && !busy && onCancel();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [open, busy, onCancel]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          key="confirm"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}
          className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4 backdrop-blur-[3px] dark:bg-black/60"
          onMouseDown={() => !busy && onCancel()}
        >
          <motion.div
            role="alertdialog" aria-modal="true" aria-labelledby="confirm-title"
            initial={{ opacity: 0, y: 12, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 8, scale: 0.97 }} transition={{ type: "spring", stiffness: 420, damping: 32 }}
            onMouseDown={(e) => e.stopPropagation()}
            className="w-full max-w-[420px] rounded-2xl border border-zinc-200 bg-white p-5 shadow-2xl dark:border-zinc-800 dark:bg-zinc-950"
          >
            <div className="flex gap-3.5">
              {Icon && (
                <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${
                  danger ? "bg-red-50 text-red-600 dark:bg-red-500/10 dark:text-red-400"
                    : warn ? "bg-amber-50 text-amber-600 dark:bg-amber-500/10 dark:text-amber-400"
                         : "bg-zinc-100 text-zinc-900 dark:bg-zinc-900 dark:text-zinc-100"}`}>
                  <Icon size={18} strokeWidth={2} />
                </span>
              )}
              <div className="min-w-0 flex-1">
                <h2 id="confirm-title" className="text-[15px] font-semibold leading-tight">{title}</h2>
                <div className="mt-1.5 text-[12.5px] leading-relaxed text-zinc-600 dark:text-zinc-400">{children}</div>
              </div>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button ref={cancelRef} onClick={onCancel} disabled={busy}
                className="rounded-lg border border-zinc-200 px-3.5 py-2 text-[12.5px] font-medium outline-none hover:bg-zinc-50 focus-visible:ring-2 focus-visible:ring-zinc-400 disabled:opacity-50 dark:border-zinc-800 dark:hover:bg-zinc-900">
                {cancelLabel}
              </button>
              {onConfirm && <button onClick={onConfirm} disabled={busy}
                className={`flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-[12.5px] font-semibold outline-none focus-visible:ring-2 disabled:opacity-70 ${
                  danger ? "bg-red-600 text-white hover:bg-red-700 focus-visible:ring-red-400 dark:bg-red-500 dark:hover:bg-red-600"
                         : "bg-zinc-950 text-white hover:bg-zinc-800 focus-visible:ring-zinc-400 dark:bg-white dark:text-black dark:hover:bg-zinc-200"}`}>
                {busy && <Loader2 size={13} className="animate-spin" />}
                {confirmLabel}
              </button>}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
