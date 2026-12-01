import { Bell, CheckCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api";
import { ErrorBox, Spinner } from "../components/Badges";
import { formatIST } from "../lib/time";

interface Item { id: number; complaint_id: number | null; subject: string; body: string; read: boolean; created_at: string }

export default function Messages() {
  const { t } = useTranslation();
  const [items, setItems] = useState<Item[] | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    try { setItems((await api<{ items: Item[] }>("/notifications")).items); } catch (e) { setError((e as Error).message); }
  }, []);
  useEffect(() => { load(); }, [load]);
  async function readAll() {
    try { await api("/notifications/read-all", { method: "POST" }); await load(); window.dispatchEvent(new Event("notifications-changed")); }
    catch (e) { setError((e as Error).message); }
  }
  return (
    <div className="section max-w-3xl space-y-4 py-8 lg:py-10">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2 text-3xl"><Bell size={26} />{t("messages.title")}</h1>
        <button className="btn btn-ghost" onClick={readAll}><CheckCheck size={16} />{t("messages.markAll")}</button>
      </header>
      <ErrorBox message={error} />
      {!items && !error && <Spinner label={t("common.loading")} />}
      {items?.length === 0 && <p className="card text-ink-soft">{t("messages.empty")}</p>}
      {items?.map((m) => (
        <article key={m.id} className={`card !py-3 ${m.read ? "" : "border-brand-300 bg-brand-50/50"}`}>
          <h2 className="text-base font-bold">{m.subject}</h2>
          <p className="mt-1 text-sm">{m.body}</p>
          <p className="mt-1 text-xs text-ink-soft">{formatIST(m.created_at)}</p>
        </article>
      ))}
    </div>
  );
}
