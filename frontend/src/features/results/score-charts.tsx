"use client";

import { useTranslations } from "next-intl";
import { BarChart } from "@/components/ui/bar-chart";
import { Card, CardBody } from "@/components/ui/card";
import { scoreBuckets, topScoredSuppliers } from "./chart-data";

type RankedScore = { supplier_id: string; name: string; score: number };

/** Charts reflect only the supplier cards currently returned by the search. */
export function ScoreCharts({ scores, ranked }: { scores: (number | null)[]; ranked?: RankedScore[] }) {
  const t = useTranslations("results.charts");
  const counts = scoreBuckets(scores);
  const total = counts.reduce((sum, count) => sum + count, 0);
  if (!total) return null;
  const ranges = ["0–24%", "25–49%", "50–74%", "75–100%"];
  const peak = counts.indexOf(Math.max(...counts));
  const leaders = ranked ? topScoredSuppliers(ranked) : [];

  return (
    <section aria-label={t("title")} className={`grid gap-4 ${leaders.length ? "lg:grid-cols-2" : ""}`}>
      <Card><CardBody className="flex flex-col gap-3">
        <div>
          <h2 className="text-base font-semibold text-heading">{t("title")}</h2>
          <p className="mt-1 text-xs text-muted">{t("description", { count: total })}</p>
        </div>
        <BarChart data={counts.map((value, index) => ({ key: String(index), label: ranges[index], value }))} highlight={String(peak)} height={190} format={(value) => String(value)} />
      </CardBody></Card>
      {leaders.length ? (
        <Card><CardBody className="flex flex-col gap-3">
          <div>
            <h2 className="text-base font-semibold text-heading">{t("leadersTitle")}</h2>
            <p className="mt-1 text-xs text-muted">{t("leadersDescription", { count: leaders.length })}</p>
          </div>
          <ol className="flex flex-col gap-3">
            {leaders.map((supplier) => {
              const percent = Math.round(Math.min(1, Math.max(0, supplier.score)) * 100);
              return (
                <li key={supplier.supplier_id} className="grid grid-cols-[minmax(0,1fr)_3rem] items-center gap-x-3 gap-y-1 text-xs">
                  <span className="truncate text-body" title={supplier.name}>{supplier.name}</span>
                  <span dir="ltr" className="text-end font-semibold text-heading">{percent}%</span>
                  <span className="col-span-2 h-2 overflow-hidden rounded-pill bg-gray-100" role="img" aria-label={`${supplier.name}: ${percent}%`}>
                    <span className="block h-full rounded-pill bg-primary-600" style={{ width: `${percent}%` }} />
                  </span>
                </li>
              );
            })}
          </ol>
        </CardBody></Card>
      ) : null}
    </section>
  );
}
