import { setRequestLocale } from "next-intl/server";
import { SolutionsScreen } from "@/features/solutions/solutions-screen";

export default async function SolutionsPage({ params }: PageProps<"/[locale]/solutions">) {
  const { locale } = await params;
  setRequestLocale(locale);
  return <SolutionsScreen />;
}
