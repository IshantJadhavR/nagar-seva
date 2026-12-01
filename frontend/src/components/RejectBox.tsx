import { Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api";
import type { Complaint } from "../types";
import { ErrorBox } from "./Badges";

/** "Delete" = reject with a reason. The record is kept for the audit trail and the citizen sees the reason.
 *  The "false complaint" box gives the citizen a strike (warning, then verification, then block). */
export default function RejectBox({ c, onDone, defaultFake = false }: { c: Complaint; onDone: () => void; defaultFake?: boolean }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [fake, setFake] = useState(defaultFake);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function reject() {
    setError(""); setBusy(true);
    try { await api(`/admin/complaints/${c.id}/reject`, { json: { reason: reason.trim(), fake } }); onDone(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  if (!open) return <button type="button" className="btn btn-ghost !text-rose-800" onClick={() => setOpen(true)}><Trash2 size={16} />{t("admin.reject")}</button>;
  return (
    <div className="w-full space-y-2 rounded-xl border border-rose-200 bg-rose-50/60 p-4">
      <p className="text-sm font-semibold text-rose-900">{t("admin.rejectHint")}</p>
      <textarea className="input" rows={2} maxLength={500} placeholder={t("admin.rejectReason")} value={reason} onChange={(e) => setReason(e.target.value)} />
      <label className="flex items-start gap-2 text-sm font-semibold text-rose-900">
        <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[#be123c]" checked={fake} onChange={(e) => setFake(e.target.checked)} />
        <span>{t("admin.fakeLabel")}</span>
      </label>
      <ErrorBox message={error} />
      <div className="flex gap-2">
        <button className="btn btn-primary !bg-rose-700" disabled={busy || reason.trim().length < 5} onClick={reject}><Trash2 size={16} />{t("admin.rejectConfirm")}</button>
        <button className="btn btn-ghost" onClick={() => setOpen(false)}>{t("common.cancel", "Cancel")}</button>
      </div>
    </div>
  );
}
