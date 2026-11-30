import { redirect } from "@/i18n/navigation";

/** Solutions is the default entry; procurement stays at /search and the lot demo at /analysis. */
export default async function LocaleIndex({ params }: PageProps<"/[locale]">) {
  const { locale } = await params;
  redirect({ href: "/solutions", locale });
}
