import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "./locales/en.json";
import hi from "./locales/hi.json";
import mr from "./locales/mr.json";

let lng = "en";
try { lng = localStorage.getItem("ct_lang") ?? "en"; } catch { /* ignore */ }

i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, hi: { translation: hi }, mr: { translation: mr } },
  lng,
  fallbackLng: "en",
  interpolation: { escapeValue: false },
});

export type Lang = "en" | "hi" | "mr";
export const LANGS: { code: Lang; label: string }[] = [{ code: "en", label: "EN" }, { code: "hi", label: "हिन्दी" }, { code: "mr", label: "मराठी" }];
document.documentElement.lang = lng;

export function setLanguage(l: Lang) {
  i18n.changeLanguage(l);
  try { localStorage.setItem("ct_lang", l); } catch { /* ignore */ }
  document.documentElement.lang = l;
}
export default i18n;
