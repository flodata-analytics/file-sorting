import { motion } from "motion/react";
import { bytes, compact, n } from "../lib.js";

function Stat({ label, value, suffix, sub, onClick, title }) {
  const Box = onClick ? "button" : "div";
  return (
    <Box type={onClick ? "button" : undefined} onClick={onClick} title={title}
      className={`min-w-0 px-4 py-3 text-left ${onClick ? "cursor-pointer transition hover:bg-zinc-50 dark:hover:bg-zinc-900" : ""}`}>
      <div className="label">{label}</div>
      <div className="num mt-1.5 flex items-baseline gap-1 text-[26px] font-semibold leading-none tracking-tight">
        <motion.span key={String(value)} initial={{ opacity: 0.4, y: 3 }} animate={{ opacity: 1, y: 0 }}>
          {value}
        </motion.span>
        {suffix && <span className="text-sm font-medium text-zinc-400">{suffix}</span>}
      </div>
      <div className="mt-1.5 truncate text-[11px] text-zinc-500 dark:text-zinc-400">{sub}</div>
    </Box>
  );
}

export default function StatsRow({ source, job, onRenamed }) {
  const total = job?.total ?? 0;
  const done = job?.processed ?? 0;
  const pct = total ? Math.round((done / total) * 100) : 0;
  const rate = job && job.elapsed > 0 ? (done / job.elapsed) * 60 : 0;
  const tokens = (job?.tokens_in ?? 0) + (job?.tokens_out ?? 0);
  const keywords = job?.mode === "keywords";
  const renaming = !!job?.rename || job?.renamed > 0;

  return (
    <div className="relative overflow-hidden rounded-xl border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-950">
      <div className={`grid grid-cols-2 divide-zinc-200 sm:grid-cols-3 lg:divide-x dark:divide-zinc-800 ${renaming ? "lg:grid-cols-7" : "lg:grid-cols-6"}`}>
        <Stat
          label="Files in source"
          value={source?.exists ? n(source.count) : "–"}
          sub={source?.exists ? `${bytes(source.bytes)} in total · live` : "Choose a source folder"}
        />
        <Stat
          label="Sorted"
          value={n(done)}
          suffix={total ? `/${n(total)}` : null}
          sub={!job ? "Not started"
            : job.previous ? `${pct}% · paused, ${n(total - done)} left`
            : `${pct}% · ${rate ? `${Math.round(rate)} files/min` : "starting…"}`}
        />
        <Stat
          label="Folders made"
          value={n(job?.folders ?? 0)}
          sub={job?.mode === "keywords" ? "fixed keyword folders" : "from your folder list"}
        />
        <Stat
          label="Duplicates"
          value={n(job?.duplicates ?? 0)}
          sub={job?.dup_bytes ? `${bytes(job.dup_bytes)} if you delete them` : "set aside in _Duplicates"}
        />
        <Stat
          label="Needs review"
          value={n(job?.review ?? 0)}
          sub="unclear or unreadable"
        />
        {renaming && (
          <Stat
            label="Renamed"
            value={n(job.renamed ?? 0)}
            sub={job.previous ? "from the earlier run" : job.renamed ? "click to see old → new names" : "unclear names get a clear one"}
            onClick={onRenamed}
            title="See every file that got a new name"
          />
        )}
        <Stat
          label="Tokens used"
          value={keywords ? "0" : compact(tokens)}
          sub={
            !job ? "Claude reads each file"
              : keywords ? "keyword mode · free"
              : `${compact(job.tokens_in)} in · ${compact(job.tokens_out)} out · your plan (≈$${job.cost_usd.toFixed(2)})`
          }
        />
      </div>
      <motion.div
        className="absolute bottom-0 left-0 h-[2px] bg-zinc-950 dark:bg-white"
        animate={{ width: `${pct}%` }}
        transition={{ type: "spring", stiffness: 80, damping: 20 }}
      />
    </div>
  );
}
