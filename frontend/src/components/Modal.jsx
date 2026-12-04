import { useEffect } from "react";
import { motion } from "motion/react";
import { X } from "lucide-react";

export default function Modal({ title, subtitle, onClose, children, footer, wide }) {
  useEffect(() => {
    const k = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-black/40 p-4 backdrop-blur-[2px]" onMouseDown={onClose}>
      <motion.div
        initial={{ opacity: 0, y: 10, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        onMouseDown={(e) => e.stopPropagation()}
        className={`flex max-h-[85vh] w-full ${wide ? "max-w-4xl" : "max-w-2xl"} flex-col rounded-2xl border border-zinc-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-950`}
      >
        <div className="flex items-start gap-3 border-b border-zinc-100 px-5 py-4 dark:border-zinc-900">
          <div className="min-w-0">
            <h2 className="text-[16px] font-semibold">{title}</h2>
            {subtitle && <p className="mt-0.5 text-[12px] text-zinc-500">{subtitle}</p>}
          </div>
          <button onClick={onClose} className="ml-auto rounded-md p-1 hover:bg-zinc-100 dark:hover:bg-zinc-900" aria-label="Close">
            <X size={16} />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex items-center gap-2 border-t border-zinc-100 px-5 py-3 dark:border-zinc-900">{footer}</div>}
      </motion.div>
    </div>
  );
}
