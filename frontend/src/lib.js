import {
  Award, Briefcase, Calculator, ChartColumn, CircleHelp, Copy, Folder, HeartPulse,
  IdCard, Landmark, Megaphone, NotebookPen, Palette, Plane, Receipt, ReceiptText,
  Scale, ShieldCheck, UserRound, Zap, Building2, FileCode2, GraduationCap, Home,
  AudioLines, Camera, Image, Mic, Monitor, Music, PawPrint, Phone, Podcast, Smartphone, Users, Utensils, Video,
} from "lucide-react";

export const api = async (path, opts = {}) => {
  const res = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
};

const nf = new Intl.NumberFormat("en-US");
export const n = (v) => nf.format(v ?? 0);

export const compact = (v) =>
  new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(v ?? 0);

export const bytes = (b) => {
  if (!b) return "0 B";
  const u = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.min(Math.floor(Math.log(b) / Math.log(1024)), u.length - 1);
  return `${(b / 1024 ** i).toFixed(i < 2 ? 0 : 1)} ${u[i]}`;
};

export const duration = (s) => {
  if (s == null || !isFinite(s)) return "–";
  s = Math.round(s);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
};

export const prettyName = (name) => name.replace(/^_+/, "").replace(/_/g, " ");

const ICONS = [
  [/duplicate/i, Copy],
  [/review/i, CircleHelp],
  [/invoice|bill_to|purchase/i, Receipt],
  [/receipt|payment/i, ReceiptText],
  [/bank|statement|finance|account/i, Landmark],
  [/resume|cv|candidate|profile/i, UserRound],
  [/certific|award|diploma/i, Award],
  [/utility|electric|bill/i, Zap],
  [/insur|policy/i, ShieldCheck],
  [/travel|trip|itinerar|ticket|flight/i, Plane],
  [/meeting|notes|minutes/i, NotebookPen],
  [/offer|employ|letter|hr|job/i, Briefcase],
  [/contract|legal|agreement|law/i, Scale],
  [/design|brand|color|colour|ui|ux/i, Palette],
  [/brochure|marketing|sales|pitch/i, Megaphone],
  [/tax|gst|itr/i, Calculator],
  [/medical|health|hospital|lab/i, HeartPulse],
  [/\bid\b|passport|aadhaar|pan|licen/i, IdCard],
  [/report|analytic|data/i, ChartColumn],
  [/real_estate|property|building|estate/i, Building2],
  [/spec|brief|tech|code|api/i, FileCode2],
  [/school|course|study|education/i, GraduationCap],
  [/home|rent|lease/i, Home],
];

// what a folder or file holds; documents have no label on the dashboard, as before
export const KINDS = [["document", "Documents"], ["photo", "Photos"], ["video", "Videos"], ["audio", "Audio"]];
export const kindLabel = (kind) => (kind && kind !== "document" ? KINDS.find(([k]) => k === kind)?.[1] : null);

const MEDIA_ICONS = [
  [/duplicate/i, Copy],
  [/review/i, CircleHelp],
  [/selfie|talking/i, Camera],
  [/people|family|event/i, Users],
  [/pet|animal/i, PawPrint],
  [/food|drink/i, Utensils],
  [/travel|nature|trip/i, Plane],
  [/screen ?record/i, Monitor],
  [/screenshot/i, Smartphone],
  [/receipt|document/i, ReceiptText],
  [/home/i, Home],
  [/song|music/i, Music],
  [/call/i, Phone],
  [/voice/i, Mic],
  [/lecture|talk|class/i, GraduationCap],
  [/podcast|audiobook/i, Podcast],
];
const KIND_ICONS = { photo: Image, video: Video, audio: AudioLines };

export const iconFor = (name, kind) => {
  const media = KIND_ICONS[kind];
  const list = media ? MEDIA_ICONS : ICONS;
  return list.find(([re]) => re.test(name))?.[1] ?? media ?? Folder;
};
