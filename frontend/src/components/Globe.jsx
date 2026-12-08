import { useEffect, useLayoutEffect, useRef } from "react";
import { CheckCircle2 } from "lucide-react";
import { n } from "../lib.js";

/*
 * The middle stage: every file still to sort is a tiny page on a slowly turning globe.
 * When a file is sorted, one page leaves the globe and flies into its folder card.
 * Drawn straight to the DOM each frame (no React re-render), like the photo-sorter demo it is based on.
 */

const MAX_TILES = 320;
const TILE_W = 18, TILE_H = 24;             // globe tile size; cards show 28 x 36 pages
const TERMINAL = ["done", "cancelled", "error"];
const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// a page on the globe: the file's real first page, over a drawn placeholder while it loads
function makeTile(i, url) {
  const img = document.createElement("img");
  img.className = `gtile v${i % 3}`;
  img.alt = "";
  img.decoding = "async";
  img.draggable = false;
  if (url) {
    img.onload = () => img.classList.add("loaded");
    img.onerror = () => img.removeAttribute("src");   // keep the drawn page
    img.src = url;
  }
  return img;
}
const pathThumb = (path) => `/api/thumb?path=${encodeURIComponent(path)}`;

export default function Globe({ job, idleCount = 0, previews = [], setHidden, pending = 0 }) {
  const stageRef = useRef(null);
  const sphereRef = useRef(null);
  const flyRef = useRef(null);
  const props = useRef({});
  props.current = { job, idleCount, previews, setHidden };
  const st = useRef({ tiles: [], byFile: new Map(), built: -1, key: "", jobId: null, seen: new Set(), queue: [], landed: [] }).current;

  // ---- spot newly sorted files in each snapshot and queue them for a flight ----
  // (a layout effect, so their card spots are hidden before the browser paints them)
  useLayoutEffect(() => {
    if (!job) {
      if (st.jobId) {
        st.jobId = null; st.seen = new Set(); st.queue = [];
        setHidden(new Set());
      }
      return;
    }
    const all = [...job.categories, ...job.special].flatMap((c) => c.recent.map((f) => [f.id, c.key]));
    const isNew = job.id !== st.jobId;
    if (isNew) {                           // new sort, or the page was refreshed mid-sort: no replay
      st.jobId = job.id;
      st.paths = null;
      st.seen = new Set(all.map(([id]) => id));
      st.queue = [];
      setHidden(new Set());
    }
    // once the sort has listed its files, learn their paths (to reuse the pages already on the globe)
    if (job.total && !st.paths && st.loadingPaths !== job.id) {
      const id = job.id;
      st.loadingPaths = id;
      fetch(`/api/jobs/${id}/files`).then((r) => r.json()).then((rows) => {
        if (st.jobId === id) st.paths = new Map(rows);
      }).catch(() => { st.loadingPaths = null; });
    }
    if (isNew) return;
    const fresh = all.filter(([id]) => !st.seen.has(id));
    if (!fresh.length) return;
    for (const [id, key] of fresh) { st.seen.add(id); st.queue.push({ id, key }); }
    setHidden((h) => { const s = new Set(h); fresh.forEach(([id]) => s.add(id)); return s; });
  }, [job, setHidden, st]);

  // ---- the frame loop ----
  useEffect(() => {
    let raf, last = performance.now(), rot = 0;

    // urls: one preview per tile; files: the file id each tile stands for (during a sort)
    const build = (urls, files = []) => {
      sphereRef.current.replaceChildren();
      st.tiles = [];
      st.byFile = new Map();
      const T = urls.length, golden = Math.PI * (3 - Math.sqrt(5));
      for (let i = 0; i < T; i++) {
        const y = 1 - (i / Math.max(1, T - 1)) * 2, r = Math.sqrt(1 - y * y), th = golden * i;
        const el = makeTile(i, urls[i]);
        sphereRef.current.append(el);
        const t = { el, x: Math.cos(th) * r, y, z: Math.sin(th) * r, sx: 0, sy: 0, s: 1, depth: 0, alive: true };
        st.tiles.push(t);
        if (files[i]) st.byFile.set(files[i], t);
      }
      st.built = T;
    };

    // which pages to show: a sample of the folder before sorting, a sample of the job's files during it
    const plan = (c) => {
      const { job, previews } = props.current;
      if (!job) {
        const urls = previews.slice(0, Math.min(c.total, MAX_TILES)).map(pathThumb);
        while (urls.length < Math.min(c.total, MAX_TILES)) urls.push(null);
        return { key: `idle:${c.total}:${previews.length}:${previews[0] ?? ""}`, urls };
      }
      // reuse the pages already on the globe (same files, same spots, already loaded), then fill up at random
      const T = Math.min(c.total, MAX_TILES), byPath = new Map([...st.paths].map(([id, p]) => [p, id]));
      const files = previews.map((p) => byPath.get(p)).filter(Boolean).slice(0, T);
      const taken = new Set(files);
      const rest = [...st.paths.keys()].filter((id) => !taken.has(id));
      while (files.length < T && rest.length) files.push(rest.splice(Math.floor(Math.random() * rest.length), 1)[0]);
      return { key: `job:${job.id}:${c.total}`, urls: files.map((f) => pathThumb(st.paths.get(f))), files };
    };
    const planKey = (c) => {
      const { job, previews } = props.current;
      return job ? `job:${job.id}:${c.total}` : `idle:${c.total}:${previews.length}:${previews[0] ?? ""}`;
    };

    const alive = () => st.tiles.filter((t) => t.alive);
    const hide = (t) => { t.alive = false; t.el.style.opacity = "0"; };
    const frontTile = () => {
      const front = alive().filter((t) => t.depth > 0.55);
      const pool = front.length ? front : alive();
      return pool.length ? pool[Math.floor(Math.random() * pool.length)] : null;
    };

    // how many files the globe stands for, and how many of them are still waiting
    const counts = () => {
      const { job, idleCount } = props.current;
      if (!job) return { total: idleCount, remaining: idleCount };
      if (!job.total || !st.paths) return null;   // still listing files: keep whatever is shown
      return { total: job.total, remaining: Math.max(job.total - job.processed + st.queue.length, 0) };
    };
    const target = (c) => (!c.total || c.remaining <= 0 ? 0
      : Math.max(1, Math.round(st.built * (c.remaining / c.total))));

    const land = (item, card) => {
      st.landed.push(item.id);
      card?.animate(
        [{ boxShadow: "0 0 0 2px rgba(113,113,122,.55)" }, { boxShadow: "0 0 0 0 rgba(113,113,122,0)" }],
        { duration: 450, easing: "ease-out" },
      );
    };

    const release = (item) => {
      const c = counts();
      const card = document.querySelector(`[data-folder="${CSS.escape(item.key)}"]`);
      const slot = document.querySelector(`[data-tile="${CSS.escape(item.id)}"]`)
        || card?.querySelector("[data-slots]");
      // the file's own page leaves the globe if it is on it; otherwise one from the front
      let from = st.byFile.get(item.id);
      if (from?.alive) hide(from);
      else {
        from = frontTile();
        if (from && c && alive().length > target(c)) hide(from);
      }
      if (!slot || reducedMotion()) { land(item, card); return; }

      const stage = stageRef.current.getBoundingClientRect();
      const x0 = from ? stage.left + from.sx : stage.left + stage.width / 2;
      const y0 = from ? stage.top + from.sy : stage.top + stage.height * 0.45;
      const s0 = from ? from.s : 1;
      const to = slot.getBoundingClientRect();
      const x1 = to.left + to.width / 2, y1 = to.top + to.height / 2;
      const mx = (x0 + x1) / 2 + (Math.random() - 0.5) * 120;
      const my = Math.min(y0, y1) - 40 - Math.random() * 80;
      const at = (x, y) => `translate3d(${x - TILE_W / 2}px,${y - TILE_H / 2}px,0)`;

      const path = st.paths?.get(item.id);
      const el = makeTile(Math.floor(Math.random() * 3), path ? pathThumb(path) : `/api/jobs/${st.jobId}/thumb/${item.id}`);
      flyRef.current.append(el);
      const a = el.animate([
        { transform: `${at(x0, y0)} scale(${s0})` },
        { transform: `${at(mx, my)} scale(1.3) rotate(${(Math.random() - 0.5) * 50}deg)`, offset: 0.45 },
        { transform: `${at(x1, y1)} scale(${28 / TILE_W})` },
      ], { duration: 650 + Math.random() * 400, easing: "cubic-bezier(.55,0,.25,1)" });
      a.onfinish = a.oncancel = () => { el.remove(); land(item, card); };
    };

    const frame = (now) => {
      const dt = Math.min(now - last, 64); last = now;
      const stage = stageRef.current;
      const c = counts();

      // (re)build the globe for a new set of files
      if (c && planKey(c) !== st.key) {
        const p = plan(c);
        st.key = p.key;
        build(p.urls, p.files);
      }

      // labels arrive in batches: spread them out so the flow looks steady
      if (st.queue.length) {
        const k = Math.max(1, Math.ceil(st.queue.length / 45));
        for (let i = 0; i < k && st.queue.length; i++) release(st.queue.shift());
      }
      // keep the globe in step with what is left (e.g. after a page refresh)
      if (c) {
        const want = target(c);
        let live = alive();
        while (live.length > want) { hide(live[Math.floor(Math.random() * live.length)]); live = alive(); }
      }
      if (st.landed.length) {
        const done = st.landed; st.landed = [];
        props.current.setHidden((h) => { const s = new Set(h); done.forEach((id) => s.delete(id)); return s; });
      }

      // turn and draw
      if (!reducedMotion()) rot += dt * 0.00035;
      const tilt = Math.sin(now / 4000) * 0.35;
      const cx = stage.clientWidth / 2, cy = stage.clientHeight * 0.45;
      const R = Math.min(stage.clientWidth, stage.clientHeight) * 0.43;
      const ca = Math.cos(rot), sa = Math.sin(rot), cb = Math.cos(tilt), sb = Math.sin(tilt);
      for (const t of st.tiles) {
        if (!t.alive) continue;
        const x = t.x * ca + t.z * sa; let z = -t.x * sa + t.z * ca;
        const y = t.y * cb - z * sb; z = t.y * sb + z * cb;
        t.depth = (z + 1) / 2;
        t.s = 0.45 + t.depth * 0.75; t.sx = cx + x * R; t.sy = cy + y * R;
        t.el.style.transform = `translate3d(${(t.sx - TILE_W / 2).toFixed(1)}px,${(t.sy - TILE_H / 2).toFixed(1)}px,0) scale(${t.s.toFixed(3)})`;
        t.el.style.opacity = (0.3 + t.depth * 0.7).toFixed(2);
        t.el.style.zIndex = Math.round(t.depth * 100);
      }
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, [st]);

  const running = job && !TERMINAL.includes(job.status);
  const waiting = job ? Math.max(job.total - job.processed - (job.in_flight_count ?? 0), 0) : idleCount;
  const reading = job?.in_flight ?? [];
  const finished = job?.status === "done" && pending === 0;  // the globe is empty: take less room
  let caption;
  if (!job) caption = idleCount ? `${n(idleCount)} files ready to sort` : "Choose a folder to begin";
  else if (running && !job.total) caption = "Finding files…";
  else if (running && job.prepared < job.total) caption = `Reading files ${n(job.prepared)} / ${n(job.total)}`;
  else if (running) caption = `${n(job.in_flight_count ?? reading.length)} being read · ${n(waiting)} waiting`;
  else if (job.status === "done") caption = pending ? "Filing the last pages…" : "";
  else caption = job.status === "cancelled" ? "Stopped" : "Stopped with an error";

  return (
    <div className="mx-auto flex w-full max-w-[560px] flex-col">
      <div className="flex items-center justify-center gap-3 pb-1">
        <span className="label">{running ? "Sorting now" : "Your files"}</span>
        <span className="label num rounded-full border border-zinc-200 px-2 py-0.5 dark:border-zinc-800">{n(job ? waiting : idleCount)}</span>
      </div>
      <div ref={stageRef}
        className={`relative overflow-clip transition-[height] duration-500 ${finished ? "h-[150px]" : "h-[320px]"}`}>
        {/* soft disc behind the globe, so it reads as a sphere on a white page too */}
        <div aria-hidden className="pointer-events-none absolute left-1/2 top-[45%] aspect-square h-[92%] -translate-x-1/2 -translate-y-1/2 rounded-full bg-[radial-gradient(circle,rgba(24,24,27,0.07)_0%,rgba(24,24,27,0.03)_55%,transparent_72%)] dark:bg-[radial-gradient(circle,rgba(255,255,255,0.05)_0%,rgba(255,255,255,0.02)_55%,transparent_72%)]" />
        <div ref={sphereRef}
          className={`absolute inset-0 transition-opacity duration-500 ${job ? "opacity-100" : "opacity-80 dark:opacity-50"}`} />
        {finished && (
          <div className="absolute inset-0 grid place-items-center text-center">
            <div>
              <CheckCircle2 size={34} strokeWidth={1.6} className="mx-auto text-zinc-950 dark:text-white" />
              <div className="mt-2 text-[15px] font-semibold">All sorted</div>
              <div className="num text-[12px] text-zinc-500">
                {n(job.sorted)} in folders · {n(job.duplicates)} duplicates · {n(job.review)} to review
              </div>
            </div>
          </div>
        )}
      </div>
      <div className="px-1 pt-2 text-center">
        <div className="num text-[11.5px] text-zinc-500">{caption}</div>
        {running && reading.slice(0, 2).map((f) => (
          <div key={f.id} className="mx-auto max-w-[260px] truncate font-mono text-[10px] text-zinc-400">{f.name}</div>
        ))}
      </div>
      {/* flights cross the whole page, so they live in a fixed layer */}
      <div ref={flyRef} className="pointer-events-none fixed inset-0 z-40" />
    </div>
  );
}
