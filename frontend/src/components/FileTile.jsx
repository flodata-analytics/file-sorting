import { motion } from "motion/react";

const ext = (name = "") => (name.match(/\.(\w{1,4})$/)?.[1] || "PDF").toUpperCase();

/** A tiny monochrome "page" tile, labelled with the file type (PDF, DOCX, XLSX...). `waiting`: its page is still flying in from the globe, so keep the spot empty. */
export default function FileTile({ file, floating = false, style, dim = false, waiting = false, thumb }) {
  return (
    <motion.div
      data-tile={file.id}
      title={file.reason ? `${file.name}\n${file.reason}` : file.name}
      initial={{ opacity: 0, scale: 0.4 }}
      animate={
        waiting
          ? { opacity: 0, scale: 0.4 }
          : floating
          ? { opacity: 1, scale: 1, y: [0, -6, 0], rotate: [-3, 3, -3] }
          : { opacity: dim ? 0.55 : 1, scale: 1, y: 0, rotate: 0 }
      }
      exit={{ opacity: 0, scale: 0.4 }}
      transition={
        waiting
          ? { duration: 0 }
          : floating
          ? { y: { duration: 2.2, repeat: Infinity, ease: "easeInOut" },
              rotate: { duration: 3, repeat: Infinity, ease: "easeInOut" },
              default: { type: "spring", stiffness: 260, damping: 24 } }
          : { type: "spring", stiffness: 260, damping: 26 }
      }
      style={style}
      className="relative h-9 w-7 shrink-0 rounded-[3px] border border-zinc-300 bg-white shadow-[0_1px_0_rgba(0,0,0,0.04)] dark:border-zinc-700 dark:bg-zinc-900"
    >
      {/* folded corner */}
      <span className="absolute right-0 top-0 h-2 w-2 rounded-bl-[2px] border-b border-l border-zinc-300 bg-zinc-100 dark:border-zinc-700 dark:bg-zinc-800" />
      {/* text lines */}
      <span className="absolute left-1 right-2.5 top-1.5 h-[2px] rounded bg-zinc-800 dark:bg-zinc-200" />
      <span className="absolute left-1 right-1 top-3.5 h-px bg-zinc-300 dark:bg-zinc-600" />
      <span className="absolute left-1 right-1.5 top-[18px] h-px bg-zinc-300 dark:bg-zinc-600" />
      <span className="absolute left-1 right-2 top-[22px] h-px bg-zinc-300 dark:bg-zinc-600" />
      <span className="absolute bottom-1 left-1 text-[5.5px] font-bold leading-none tracking-wide text-zinc-500">{ext(file.name)}</span>
      {/* the real first page, over the drawn one */}
      {thumb && (
        <img src={thumb} alt="" loading="lazy" decoding="async" draggable={false}
          onError={(e) => { e.currentTarget.style.display = "none"; }}
          className="absolute inset-0 h-full w-full rounded-[2px] bg-white object-cover object-top" />
      )}
    </motion.div>
  );
}
