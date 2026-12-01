import { AlarmClock, Ban, BellRing, MailCheck, ShieldCheck, ShieldQuestion, Unlock } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api";
import type { Complaint } from "../types";
import { ErrorBox, Spinner } from "../components/Badges";
import RejectBox from "../components/RejectBox";
import { formatIST } from "../lib/time";

interface Overdue extends Complaint { days_waiting: number; limit_days: number; escalated_at?: string | null }
interface Flagged { id: number; name: string; email: string; phone: string | null; strikes: number; status: "active" | "verification" | "blocked"; reason: string | null }
interface Sent { id: number; channel: string; to: string | null; subject: string; status: string; error: string | null; created_at: string }

const STATE_CLS: Record<string, string> = {
  active: "bg-emerald-100 text-emerald-900", verification: "bg-amber-100 text-amber-900", blocked: "bg-rose-100 text-rose-900",
};

export default function AdminWatch() {
  const { t } = useTranslation();
  const [overdue, setOverdue] = useState<Overdue[] | null>(null);
  const [suspect, setSuspect] = useState<(Complaint & { fake_suspected?: string })[]>([]);
  const [users, setUsers] = useState<Flagged[]>([]);
  const [outbox, setOutbox] = useState<Sent[]>([]);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");

  const load = useCallback(async () => {
    try {
      const [o, s, u, b] = await Promise.all([
        api<Overdue[]>("/admin/overdue"), api<(Complaint & { fake_suspected?: string })[]>("/admin/suspected-fake"),
        api<Flagged[]>("/admin/users/flagged"), api<Sent[]>("/admin/outbox")]);
      setOverdue(o); setSuspect(s); setUsers(u); setOutbox(b);
    } catch (e) { setError((e as Error).message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  async function escalate() {
    setError(""); setInfo("");
    try { const r = await api<{ escalated: number }>("/admin/escalate-now", { method: "POST" }); setInfo(r.escalated > 0 ? t("watch.escalated", { n: r.escalated }) : t("watch.escalatedNone")); load(); }
    catch (e) { setError((e as Error).message); }
  }
  async function dismiss(id: number) {
    setError("");
    try { await api(`/admin/complaints/${id}/clear-suspicion`, { json: { note: "" } }); load(); }
    catch (e) { setError((e as Error).message); }
  }
  async function act(id: number, what: "verify" | "block" | "unblock") {
    setError("");
    try { await api(`/admin/users/${id}/${what}`, { json: { note: "" } }); load(); }
    catch (e) { setError((e as Error).message); }
  }

  return (
    <div className="section max-w-5xl space-y-8 py-8 lg:py-10">
      <header><h1 className="text-3xl sm:text-4xl">{t("watch.title")}</h1><p className="mt-2 text-ink-soft">{t("watch.sub")}</p></header>
      <ErrorBox message={error} />
      {info && <p role="status" className="rounded-xl bg-emerald-50 px-3.5 py-2.5 text-sm font-semibold text-emerald-900">{info}</p>}
      {!overdue && !error && <Spinner label={t("common.loading")} />}

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="flex items-center gap-2 text-2xl"><AlarmClock size={22} className="text-amber-700" />{t("watch.overdueTitle")}</h2>
          <button className="btn btn-ghost" onClick={escalate}><BellRing size={16} />{t("watch.escalateNow")}</button>
        </div>
        <p className="text-sm text-ink-soft">{t("watch.overdueSub")}</p>
        {overdue?.length === 0 && <p className="card text-ink-soft">{t("watch.noneOverdue")}</p>}
        {overdue?.map((c) => (
          <div key={c.id} className="card flex flex-wrap items-center gap-x-4 gap-y-1 !py-3">
            <b>#{c.id}</b><span>{t(`cat.${c.category}`, c.category)}</span>
            <span className="chip bg-slate-100 text-ink">{t(`status.${c.status}`, c.status)}</span>
            <span className="text-sm text-ink-soft">{c.assigned_officer ?? t("watch.noOfficer")}</span>
            <span className="ml-auto text-sm font-bold text-amber-800">{t("watch.waiting", { d: c.days_waiting, l: c.limit_days })}</span>
            <span className="w-full text-xs text-ink-soft">{c.escalated_at ? t("watch.alertedAt", { when: formatIST(c.escalated_at) }) : t("watch.notAlerted")}</span>
          </div>
        ))}
      </section>

      <section className="space-y-3">
        <h2 className="flex items-center gap-2 text-2xl"><ShieldQuestion size={22} className="text-violet-700" />{t("watch.suspectTitle")}</h2>
        <p className="text-sm text-ink-soft">{t("watch.suspectSub")}</p>
        {suspect.length === 0 && <p className="card text-ink-soft">{t("watch.none")}</p>}
        {suspect.map((c) => (
          <div key={c.id} className="card space-y-3 !py-4">
            <p><b>#{c.id}</b> {c.text.slice(0, 200)}</p>
            <p className="rounded-lg bg-violet-50 px-3 py-2 text-sm text-violet-900"><b>{t("watch.officerSays")}:</b> {c.fake_suspected}</p>
            <div className="flex flex-wrap items-start gap-3">
              <RejectBox c={c} onDone={load} defaultFake />
              <button className="btn btn-ghost" onClick={() => dismiss(c.id)}><ShieldCheck size={16} />{t("watch.dismiss")}</button>
            </div>
          </div>
        ))}
      </section>

      <section className="space-y-3">
        <h2 className="flex items-center gap-2 text-2xl"><ShieldCheck size={22} className="text-brand-700" />{t("watch.accountsTitle")}</h2>
        <p className="text-sm text-ink-soft">{t("watch.accountsSub")}</p>
        {users.length === 0 && <p className="card text-ink-soft">{t("watch.none")}</p>}
        {users.map((u) => (
          <div key={u.id} className="card flex flex-wrap items-center gap-x-4 gap-y-2 !py-3">
            <div><b>{u.name}</b><p className="text-sm text-ink-soft">{u.email}{u.phone ? ` · ${u.phone}` : ""}</p></div>
            <span className={`chip ${STATE_CLS[u.status]}`}>{t(`watch.state.${u.status}`)}</span>
            <span className="text-sm font-semibold">{t("watch.strikes", { n: u.strikes })}</span>
            <div className="ml-auto flex gap-2">
              {u.status === "verification" && <button className="btn btn-ghost" onClick={() => act(u.id, "verify")}><ShieldCheck size={16} />{t("watch.verify")}</button>}
              {u.status !== "blocked" && <button className="btn btn-ghost !text-rose-800" onClick={() => act(u.id, "block")}><Ban size={16} />{t("watch.block")}</button>}
              {u.status === "blocked" && <button className="btn btn-ghost" onClick={() => act(u.id, "unblock")}><Unlock size={16} />{t("watch.unblock")}</button>}
            </div>
          </div>
        ))}
      </section>

      <section className="space-y-3">
        <h2 className="flex items-center gap-2 text-2xl"><MailCheck size={22} className="text-brand-700" />{t("watch.outboxTitle")}</h2>
        <p className="text-sm text-ink-soft">{t("watch.outboxSub")}</p>
        {outbox.length === 0 && <p className="card text-ink-soft">{t("watch.none")}</p>}
        <div className="space-y-1.5">
          {outbox.slice(0, 30).map((m) => (
            <div key={m.id} className="flex flex-wrap items-center gap-x-3 rounded-xl border border-line bg-white px-3.5 py-2 text-sm">
              <span className="chip bg-slate-100 text-ink">{m.channel}</span><span className="font-semibold">{m.subject}</span>
              <span className="text-ink-soft">{m.to}</span>
              <span className={`ml-auto font-bold ${m.status === "failed" ? "text-rose-800" : m.status === "sent" ? "text-emerald-800" : "text-ink-soft"}`}>{m.status}</span>
              <span className="text-xs text-ink-soft">{formatIST(m.created_at)}</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
