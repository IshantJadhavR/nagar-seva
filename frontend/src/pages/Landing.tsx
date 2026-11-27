import { ArrowRight, Camera, Send, Wrench } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import CategoryIcon, { CATEGORIES } from "../components/CategoryIcon";

const HOME: Record<string, string> = { citizen: "/new", officer: "/officer", admin: "/admin/queue" };

/** Simple home page: one message, one button, three steps, the kinds of problems. No photos, no clutter. */
export default function Landing() {
  const { t } = useTranslation();
  const { session } = useAuth();
  const [stats, setStats] = useState<{ total: number; resolved: number; auto_routed: number } | null>(null);
  useEffect(() => { api<{ total: number; resolved: number; auto_routed: number }>("/public/stats").then(setStats).catch(() => setStats(null)); }, []);
  const steps = [[Camera, "s1t", "s1d"], [Send, "s2t", "s2d"], [Wrench, "s3t", "s3d"]] as const;
  return (
    <>
      <section className="bg-gradient-to-b from-brand-50 to-canvas">
        <div className="section max-w-3xl py-16 text-center lg:py-24">
          <h1 className="text-4xl leading-[1.1] sm:text-5xl">{t("landing.h1")}</h1>
          <p className="mx-auto mt-5 max-w-xl text-lg text-ink-soft">{t("landing.sub")}</p>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            {session ? (
              <Link to={HOME[session.role]} className="btn btn-accent btn-lg">{t("landing.ctaGo")}<ArrowRight size={18} /></Link>
            ) : (
              <>
                <Link to="/register" className="btn btn-accent btn-lg">{t("landing.cta")}<ArrowRight size={18} /></Link>
                <Link to="/login?as=citizen" className="btn btn-ghost btn-lg">{t("landing.cta2")}</Link>
              </>
            )}
          </div>
          {!session && (
            <p className="mt-6 text-sm text-ink-soft">{t("auth.staffAsk")} <Link to="/login?as=officer" className="font-semibold text-brand-700 hover:underline">{t("auth.staffLogin")}</Link></p>
          )}
          {stats && (
            <dl className="mx-auto mt-10 grid max-w-md grid-cols-3 gap-4 border-t border-line pt-6">
              {([["statTotal", stats.total], ["statDone", stats.resolved], ["statAuto", stats.auto_routed]] as const).map(([k, v]) => (
                <div key={k}><dt className="text-sm text-ink-soft">{t(`landing.${k}`)}</dt><dd className="font-display text-3xl font-extrabold text-brand-800">{v}</dd></div>
              ))}
            </dl>
          )}
        </div>
      </section>

      <section className="section py-14 lg:py-16">
        <h2 className="mb-8 text-center text-3xl">{t("landing.howTitle")}</h2>
        <ol className="grid gap-6 md:grid-cols-3">
          {steps.map(([Icon, tk, dk], i) => (
            <li key={tk} className="card relative">
              <span className="absolute right-5 top-4 font-display text-5xl font-extrabold text-brand-100">{i + 1}</span>
              <span className="mb-4 grid h-12 w-12 place-items-center rounded-xl bg-brand-700 text-white"><Icon size={24} /></span>
              <h3 className="mb-1.5 text-xl">{t(`landing.${tk}`)}</h3>
              <p className="text-ink-soft">{t(`landing.${dk}`)}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="bg-white">
        <div className="section py-14 lg:py-16">
          <h2 className="mb-8 text-center text-3xl">{t("landing.catTitle")}</h2>
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {CATEGORIES.map((c) => (
              <li key={c} className="flex items-start gap-3 rounded-2xl border border-line bg-canvas p-4">
                <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-saffron-100 text-saffron-700"><CategoryIcon name={c} size={22} /></span>
                <div><p className="font-display font-bold">{t(`cat.${c}`)}</p><p className="text-sm text-ink-soft">{t(`catDesc.${c}`)}</p></div>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </>
  );
}
