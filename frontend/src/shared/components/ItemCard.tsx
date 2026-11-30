import { MapPin, Clock, ArrowRight, Languages } from "lucide-react";
import { Link } from "react-router-dom";
import type { PublicItem } from "@/shared/api/types";
import { CategoryPlaceholder } from "@/shared/components/CategoryPlaceholder";
import { useI18n } from "@/shared/i18n";
import { useItemTranslation } from "@/shared/i18n/useItemTranslation";
import { formatEventTime } from "@/shared/lib/format";

interface ItemCardProps {
  item: PublicItem;
  relevance?: number | null;
  onSelect?: (item: PublicItem) => void;
}

function statusDotClass(status?: string): { dotClass: string; textClass: string } {
  switch (status) {
    case "returned":
      return { dotClass: "bg-[#266A4A]", textClass: "text-[#266A4A]" };
    case "revoked":
    case "merged":
      return { dotClass: "bg-[#A1A1AA]", textClass: "text-[#71717A]" };
    default:
      return { dotClass: "bg-[#7A1B33]", textClass: "text-[#52525B]" };
  }
}

function cleanSummary(raw?: string): string {
  if (!raw) return "";
  const stripped = raw
    .replace(/^\d{4}年\d{1,2}月\d{1,2}日\s*\d{1,2}:\d{2}\s*在?/, "")
    .replace(/^(粤海校区|丽湖校区)[^\s，。]{0,12}(丢失|拾到|捡到)一?[副部把个张只条块]?/, "")
    .trim();
  return stripped.length >= 6 ? stripped : raw;
}

export function ItemCard({ item, relevance, onSelect }: ItemCardProps) {
  const { t, statusLabel, itemTitle, itemLocation } = useI18n();
  const {
    canTranslate,
    isPending,
    showTranslated,
    translatedDescription,
    toggleTranslate,
  } = useItemTranslation(item);

  const title = itemTitle(item);
  const statusStyle = statusDotClass(item.status);
  const placeText = itemLocation(item.location);
  const typeLabel = item.type === "lost" ? t("失物", "Lost") : t("拾物", "Found");
  const timeLabel = item.type === "lost" ? t("丢失", "Lost") : t("拾到", "Found");
  const summary = showTranslated ? translatedDescription : cleanSummary(item.description);

  return (
    <article className="surface-card-hover flex flex-col overflow-hidden rounded-lg border border-[#E6E6E4] bg-white">
      <div
        role={onSelect ? "button" : undefined}
        tabIndex={onSelect ? 0 : undefined}
        onClick={() => onSelect?.(item)}
        onKeyDown={(e) => {
          if (onSelect && (e.key === "Enter" || e.key === " ")) {
            e.preventDefault();
            onSelect(item);
          }
        }}
        className={`grid flex-1 grid-cols-[120px_1fr] ${onSelect ? "cursor-pointer" : ""}`}
      >
        <div className="h-[158px] border-r border-[#EFEFEF] bg-[#F4F4F5]">
          {item.thumb_url ? (
            <img
              src={item.thumb_url}
              alt={title}
              loading="lazy"
              className="h-full w-full object-cover"
            />
          ) : (
            <CategoryPlaceholder
              category={item.category}
              subcategory={item.subcategory}
              size="md"
            />
          )}
        </div>

        <div className="flex min-w-0 flex-col justify-between p-4">
          <div>
            <div className="flex items-center justify-between gap-2">
              <h3 className="truncate text-[14.5px] font-semibold tracking-[-0.01em] text-[#18181B]">
                {title}
              </h3>
              <span
                className={`inline-flex shrink-0 items-center gap-1.5 text-[11px] font-medium ${statusStyle.textClass}`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${statusStyle.dotClass}`} />
                {statusLabel(item.status)}
              </span>
            </div>
            {summary && (
              <p className="mt-1.5 line-clamp-2 text-xs leading-5 text-[#52525B]">{summary}</p>
            )}
            {canTranslate && (
              <button
                type="button"
                disabled={isPending}
                onClick={(e) => {
                  e.stopPropagation();
                  toggleTranslate();
                }}
                className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-[#7A1B33] transition-colors hover:text-[#611428] disabled:opacity-50"
              >
                <Languages className="h-3 w-3" />
                {isPending
                  ? "Translating..."
                  : showTranslated
                    ? "Show original"
                    : "Translate"}
              </button>
            )}
          </div>

          <div className="mt-2 space-y-1 text-xs text-[#71717A]">
            <div className="flex items-center gap-1.5 truncate">
              <MapPin className="h-3.5 w-3.5 shrink-0 text-[#A1A1AA]" />
              <span className="truncate">{placeText}</span>
            </div>
            <div className="flex items-center gap-1.5 truncate tabular-nums">
              <Clock className="h-3.5 w-3.5 shrink-0 text-[#A1A1AA]" />
              <span className="truncate">
                {timeLabel} {formatEventTime(item.event_time)}
              </span>
            </div>
          </div>
        </div>
      </div>

      <div className="flex items-center justify-between border-t border-[#F0F0EE] bg-[#FAFAFA] px-4 py-2.5 text-xs">
        <span className="font-mono text-[11px] text-[#71717A] tabular-nums">
          <span
            className={
              item.type === "lost"
                ? "font-sans font-medium text-[#7A1B33]"
                : "font-sans font-medium text-[#52525B]"
            }
          >
            {typeLabel}
          </span>
          {" · "}
          {item.id}
          {typeof relevance === "number" && (
            <span className="ml-1.5 text-[#52525B]">
              · {t(`相关度 ${relevance}`, `Rel ${relevance}`)}
            </span>
          )}
        </span>

        <div className="flex items-center gap-3.5">
          <Link
            to={`/matching?type=${item.type}&itemId=${encodeURIComponent(item.id)}`}
            className="text-xs text-[#52525B] transition-colors hover:text-[#18181B]"
          >
            {t("匹配", "Match")}
          </Link>
          {item.type === "found" && item.status === "open" && (
            <Link
              to={`/claim?itemId=${encodeURIComponent(item.id)}`}
              className="group/link inline-flex items-center gap-1 font-medium text-[#7A1B33] transition-colors hover:text-[#611428]"
            >
              {t("申请认领", "Claim")}
              <ArrowRight className="h-3 w-3 transition-transform duration-150 group-hover/link:translate-x-0.5" />
            </Link>
          )}
        </div>
      </div>
    </article>
  );
}
