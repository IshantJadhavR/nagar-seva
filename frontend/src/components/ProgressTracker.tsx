import { Check, XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { Complaint } from "../types";
import { formatIST } from "../lib/time";

/** Citizen view: five steps from "sent" to "confirmed". Done steps are filled, the next one pulses. */
const STEPS = ["submitted", "assigned", "in_progress", "resolved", "closed"] as const;
const REACHED: Record<string, number> = { in_review: 0, assigned: 1, in_progress: 2, resolved: 3, closed: 4, reopened: 1 };

export default function ProgressTracker({ c }: { c: Complaint }) {
  const { t } = useTranslation();
  if (c.status === "rejected") {
    const why = [...(c.history ?? [])].reverse().find((h) => h.new_status === "rejected")?.note;
    return (
      <div role="status" className="mb-4 flex items-start gap-2 rounded-xl bg-zinc-100 p-4 text-sm text-zinc-800">
        <XCircle size={18} className="mt-0.5 shrink-0" />
        <span><b>{t("track.now.rejected")}</b>{why ? <><br />{why}</> : null}</span>
      </div>
    );
  }
  const reached = REACHED[c.status] ?? 0;
  const when = (step: string): string | undefined =>
    step === "submitted" ? c.created_at : c.history?.find((h) => h.new_status === step)?.created_at;
  const label = (step: string) =>
    step === "assigned" && c.status === "in_review" ? t("track.review")
    : step === "in_progress" && c.status === "reopened" ? t("track.reopened")
    : t(`track.${step}`);
  return (
    <div className="mb-4 rounded-xl bg-brand-50/60 p-4" aria-label={t("track.title")}>
      <ol className="grid grid-cols-5 text-center">
        {STEPS.map((s, i) => {
          const done = i <= reached;
          const active = i === reached + 1;
          const time = done ? when(s) : undefined;
          return (
            <li key={s} className="relative">
              {i > 0 && <span aria-hidden className={`absolute left-[-50%] top-[14px] h-1 w-full ${i <= reached ? "bg-brand-600" : "bg-slate-200"}`} />}
              <span className={`relative z-10 mx-auto grid h-8 w-8 place-items-center rounded-full text-sm font-bold ${done ? "bg-brand-700 text-white" : active ? "animate-pulse bg-white text-brand-700 ring-2 ring-brand-600" : "bg-slate-200 text-slate-500"}`}>
                {done ? <Check size={16} /> : i + 1}
              </span>
              <p className={`mt-1.5 text-xs font-semibold leading-tight ${done || active ? "text-ink" : "text-ink-soft"}`}>{label(s)}</p>
              {time && <p className="text-[11px] leading-tight text-ink-soft">{formatIST(time, false)}</p>}
            </li>
          );
        })}
      </ol>
      <p className="mt-3 text-center text-sm font-medium text-ink">{t(`track.now.${c.status}`)}</p>
    </div>
  );
}
