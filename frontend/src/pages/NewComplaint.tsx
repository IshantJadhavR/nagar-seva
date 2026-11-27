import { Camera, CheckCircle2, ImagePlus, LocateFixed, MapPin, Send, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { Complaint, GeoResult, PhotoGps } from "../types";
import { ErrorBox } from "../components/Badges";
import MapView from "../components/MapView";

const MAX_MB = 10;
const MIN_TEXT = 10;

const Step = ({ n, title, hint, children }: { n: number; title: string; hint?: string; children: React.ReactNode }) => (
  <section className="card">
    <h2 className="flex items-center gap-3 text-xl"><span className="grid h-8 w-8 place-items-center rounded-full bg-brand-700 text-sm font-extrabold text-white">{n}</span>{title}</h2>
    {hint && <p className="mb-3 mt-1 text-sm text-ink-soft">{hint}</p>}
    <div className={hint ? "" : "mt-4"}>{children}</div>
  </section>
);

/** One short page: photo, place, optional words. Everything else (category, department, officer, priority) happens on the server. */
export default function NewComplaint() {
  const { t } = useTranslation();
  const fileRef = useRef<HTMLInputElement>(null);
  const [photo, setPhoto] = useState<File | null>(null);
  const [pin, setPin] = useState<{ lat: number; lng: number } | null>(null);
  const [pinNote, setPinNote] = useState("");
  const [geo, setGeo] = useState<GeoResult | null>(null);
  const [text, setText] = useState("");
  const [done, setDone] = useState<Complaint | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const preview = useMemo(() => (photo ? URL.createObjectURL(photo) : null), [photo]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);

  // ask the server what is at the pin (address + inside the service area); debounced for the free map services
  useEffect(() => {
    if (!pin) { setGeo(null); return; }
    let cancelled = false;
    const id = setTimeout(async () => {
      try {
        const r = await api<GeoResult>("/geo/check", { json: { lat: pin.lat, lng: pin.lng } });
        if (!cancelled) setGeo(r);
      } catch { if (!cancelled) setGeo(null); }
    }, 700);
    return () => { cancelled = true; clearTimeout(id); };
  }, [pin]);

  async function onPhoto(f: File | null) {
    setError("");
    if (f && f.size > MAX_MB * 1024 * 1024) { setError(t("form.photoBig", { mb: MAX_MB })); return; }
    setPhoto(f);
    if (!f) return;
    if (!pin) {                                    // many phone photos carry their GPS: use it, so the citizen taps nothing
      const form = new FormData();
      form.append("file", f);
      try {
        const g = await api<PhotoGps>("/geo/photo-gps", { form });
        if (g.has_gps && g.inside_area && g.lat !== undefined && g.lng !== undefined) {
          setPin({ lat: g.lat, lng: g.lng }); setPinNote(t("form.pinFromPhoto"));
        }
      } catch { /* optional */ }
    }
  }

  function myLocation() {
    setError("");
    if (!navigator.geolocation) return setError(t("form.locationFail"));
    navigator.geolocation.getCurrentPosition(
      (p) => { setPin({ lat: p.coords.latitude, lng: p.coords.longitude }); setPinNote(""); },
      () => setError(t("form.locationFail")),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  }

  const textOk = text.trim().length >= MIN_TEXT;
  const canSend = (!!photo || textOk) && geo?.inside_area !== false && !busy;

  async function submit() {
    setError("");
    if (!photo && !textOk) return setError(t("form.needOne", { n: MIN_TEXT }));
    setBusy(true);
    try {
      const form = new FormData();
      if (photo) form.append("file", photo);
      if (text.trim()) form.append("text", text.trim());
      if (pin) { form.append("lat", String(pin.lat)); form.append("lng", String(pin.lng)); }
      setDone(await api<Complaint>("/complaints/submit", { form }));
      setPhoto(null); setPin(null); setPinNote(""); setGeo(null); setText("");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  if (done) {
    const sent = done.status === "assigned" && done.department;
    return (
      <div className="section max-w-2xl space-y-5 py-10">
        <section className="card text-center" role="status">
          <CheckCircle2 size={48} className="mx-auto text-emerald-600" />
          <h1 className="mt-3 text-2xl">{t("form.doneTitle")}</h1>
          <p className="mt-2 text-ink-soft">{sent ? t("form.doneSent", { dept: done.department }) : t("form.doneReview")}</p>
          <p className="mt-1 text-sm text-ink-soft">#{done.id}</p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Link to="/mine" className="btn btn-primary">{t("form.viewMine")}</Link>
            <button className="btn btn-ghost" onClick={() => setDone(null)}>{t("form.another")}</button>
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="section max-w-3xl space-y-5 py-8 lg:py-10">
      <header>
        <h1 className="text-3xl sm:text-4xl">{t("form.title")}</h1>
        <p className="mt-2 text-ink-soft">{t("form.sub")}</p>
      </header>

      <Step n={1} title={t("form.step1")}>
        <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" capture="environment" className="sr-only" id="photo"
          onChange={(e) => { onPhoto(e.target.files?.[0] ?? null); e.target.value = ""; }} />
        {!photo ? (
          <label htmlFor="photo" className="flex cursor-pointer flex-col items-center gap-2 rounded-2xl border-2 border-dashed border-brand-300 bg-brand-50/60 px-4 py-9 text-center transition hover:bg-brand-50">
            <span className="grid h-14 w-14 place-items-center rounded-full bg-brand-700 text-white"><Camera size={26} /></span>
            <span className="text-lg font-bold text-brand-900">{t("form.photoBtn")}</span>
            <span className="text-sm text-ink-soft">{t("form.photoHint", { mb: MAX_MB })}</span>
          </label>
        ) : (
          <div className="flex items-center gap-4">
            {preview && <img src={preview} alt="" className="h-28 w-28 rounded-xl border border-line object-cover" />}
            <div className="space-y-2">
              <p className="inline-flex items-center gap-1.5 font-semibold text-emerald-800"><ImagePlus size={16} />{t("form.photoAdded")}</p>
              <div><button type="button" className="btn btn-ghost" onClick={() => setPhoto(null)}><X size={16} />{t("form.photoRemove")}</button></div>
            </div>
          </div>
        )}
      </Step>

      <Step n={2} title={t("form.step2")}>
        <button type="button" className="btn btn-primary mb-3 w-full sm:w-auto" onClick={myLocation}><LocateFixed size={18} />{t("form.myLocation")}</button>
        <MapView height={260} onPick={(lat, lng) => { setPin({ lat, lng }); setPinNote(""); }} picked={pin} />
        <div className="mt-3 text-sm" aria-live="polite">
          {geo?.inside_area === false ? (
            <p role="alert" className="font-semibold text-rose-800">{t("geo.outside")}</p>
          ) : pin ? (
            <p className="flex items-start gap-1.5 text-ink"><MapPin size={16} className="mt-0.5 shrink-0 text-brand-700" />
              <span>{geo?.geo_address ?? t("geo.checking")}{pinNote && <span className="ml-1 text-ink-soft">· {pinNote}</span>}</span></p>
          ) : (
            <p className="text-ink-soft">{t("form.tapMap")}</p>
          )}
        </div>
      </Step>

      <Step n={3} title={t("form.step3")} hint={photo ? t("form.textOptional") : t("form.textNeeded", { n: MIN_TEXT })}>
        <textarea id="text" rows={3} maxLength={2000} className="input" placeholder={t("form.placeholder")}
          value={text} onChange={(e) => setText(e.target.value)} aria-label={t("form.step3")} />
      </Step>

      <ErrorBox message={error} />
      <button className="btn btn-primary btn-lg w-full sm:w-auto" onClick={submit} disabled={!canSend}>
        <Send size={18} />{busy ? t("form.submitting") : t("form.submit")}
      </button>
      {!photo && !textOk && <p className="hint">{t("form.needOne", { n: MIN_TEXT })}</p>}
    </div>
  );
}
