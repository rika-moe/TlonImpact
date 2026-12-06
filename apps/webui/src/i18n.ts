import i18next from "i18next";
import { initReactI18next } from "react-i18next";
import en from "./locales/en.json";
import zh from "./locales/zh.json";

export type Language = "en" | "zh-CN";
export type MessageKey = keyof typeof en;
const preferenceKey = "tlon.webui.language";

export function resolveLanguage(saved: string | null, preferred: readonly string[]): Language {
  if (saved === "en" || saved === "zh-CN") return saved;
  for (const language of preferred) {
    const base = language.toLowerCase().split("-")[0];
    if (base === "zh") return "zh-CN";
    if (base === "en") return "en";
  }
  return "en";
}

function initialLanguage(): Language {
  let saved: string | null = null;
  try {
    saved = window.localStorage.getItem(preferenceKey);
  } catch {
    // Storage may be disabled or unavailable outside the browser.
  }
  return resolveLanguage(saved, typeof navigator === "undefined" ? [] : navigator.languages);
}

export const i18n = i18next.createInstance();
i18n.on("languageChanged", (language: string) => {
  if (typeof document !== "undefined") document.documentElement.lang = language;
});
void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, "zh-CN": { translation: zh satisfies Record<MessageKey, string> } },
  lng: initialLanguage(),
  fallbackLng: "en",
  initAsync: false,
  interpolation: { escapeValue: false },
});

export function t(key: MessageKey, values: Record<string, unknown> = {}): string {
  return i18n.t(key, values);
}

export function selectLanguage(language: Language): void {
  void i18n.changeLanguage(language);
  try {
    window.localStorage.setItem(preferenceKey, language);
  } catch {
    // The selection still applies for this visit.
  }
}

// Keep UI-generated feedback translatable while it is displayed. Raw server
// diagnostics stay strings and are never interpreted as translation keys.
export interface Message {
  key: MessageKey;
  values?: Record<string, number | Feedback>;
}
export type Feedback = string | Message | Array<string | Message>;

export function message(key: MessageKey, values?: Message["values"]): Message {
  return { key, values };
}

export function formatMessage(feedback: Feedback): string {
  if (Array.isArray(feedback)) return feedback.map(formatMessage).join(" ");
  if (typeof feedback === "string") return feedback;
  const values = Object.fromEntries(Object.entries(feedback.values ?? {}).map(([key, value]) =>
    [key, typeof value === "object" ? formatMessage(value) : value]));
  return t(feedback.key, values);
}

export class InterfaceError extends Error {
  constructor(readonly feedback: Feedback) {
    super(formatMessage(feedback));
  }
}

export function errorFeedback(error: unknown): Feedback {
  if (error instanceof InterfaceError) return error.feedback;
  return error instanceof Error ? error.message : String(error);
}

/** Display a known protocol enum in the selected language. */
export function valueLabel(value: string): string {
  const key = `value_${value}`;
  return Object.hasOwn(en, key) ? t(key as MessageKey) : value;
}
