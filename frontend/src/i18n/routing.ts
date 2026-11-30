import { defineRouting } from "next-intl/routing";

/** English is the primary global technology UI; Russian procurement remains available. */
export const routing = defineRouting({
  locales: ["en", "ru"],
  defaultLocale: "en",
});

export type Locale = (typeof routing.locales)[number];

/** Direction per locale. Components read direction from here — never compare against a locale string. */
export const localeDirection: Record<Locale, "rtl" | "ltr"> = {
  ru: "ltr",
  en: "ltr",
};

export const isRtl = (locale: string) => localeDirection[locale as Locale] === "rtl";
