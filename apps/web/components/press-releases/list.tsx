import { useId } from "react";
import { ArrowUpRightIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";

export type FixedCategoryLabel = {
  slug: string;
  name: string;
};

export type ReleaseSummary = {
  id: string;
  title: string;
  publishedOn: string;
  detailUrl: string;
  destination?: string;
  categories: readonly FixedCategoryLabel[];
};

export function PressReleaseList({ releases }: { releases: readonly ReleaseSummary[] }) {
  const descriptionId = useId();
  return (
    <>
      <span id={descriptionId} hidden>
        別の画面で開く
      </span>
      <ul className="release-list" aria-label="報道発表一覧">
        {releases.map((release, index) => {
          const destinationId = `${descriptionId}-destination-${index}`;
          return (
            <li className="release-row" key={release.id}>
              <div className="release-date">
                <time dateTime={release.publishedOn}>
                  {release.publishedOn.replaceAll("-", ".")}
                </time>
                {release.destination && (
                  <span id={destinationId}>リンク先：{release.destination}</span>
                )}
              </div>
              <a
                className="release-title"
                href={release.detailUrl}
                target="_blank"
                rel="noopener noreferrer"
                aria-describedby={
                  release.destination ? `${destinationId} ${descriptionId}` : descriptionId
                }
              >
                <span>{release.title}</span>
                <ArrowUpRightIcon className="release-link-icon" aria-hidden="true" />
              </a>
              <div className="release-categories" aria-label="固定カテゴリ">
                {release.categories.length > 0 ? (
                  release.categories.map((category) => (
                    <Badge variant="outline" className="release-category" key={category.slug}>
                      {category.name}
                    </Badge>
                  ))
                ) : (
                  <span className="release-uncategorized">カテゴリなし</span>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </>
  );
}
