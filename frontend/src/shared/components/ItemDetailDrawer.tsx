import { useEffect } from "react";
import { AnimatePresence, m } from "motion/react";
import { X, MapPin, Clock, Tag, ArrowRight, ShieldCheck, Languages } from "lucide-react";
import { Link } from "react-router-dom";
import type { PublicItem } from "@/shared/api/types";
import { CategoryPlaceholder } from "@/shared/components/CategoryPlaceholder";
import { EASE_OUT_EXPO } from "@/shared/components/MotionPrimitives";
import { useI18n } from "@/shared/i18n";
import { useItemTranslation } from "@/shared/i18n/useItemTranslation";
import { formatEventTime } from "@/shared/lib/format";

interface ItemDetailDrawerProps {
  item: PublicItem | null;
  onClose: () => void;
}

export function ItemDetailDrawer({ item, onClose }: ItemDetailDrawerProps) {
  const { t, categoryLabel, subcategoryLabel, statusLabel, itemTitle, itemLocation } = useI18n();
  const {
    canTranslate,
    isPending,
    showTranslated,
    translatedDescription,
    errorMsg,
    toggleTranslate,
  } = useItemTranslation(item);

  useEffect(() => {
    if (!item) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [item, onClose]);

  const title = item ? itemTitle(item) : "";
  const placeText = itemLocation(item?.location);
  const typeLabel =
    item?.type === "lost" ? t("失物登记", "LOST REPORT") : t("拾物招领", "FOUND ITEM");
  const timeLabel = item?.type === "lost" ? t("丢失时间", "Time Lost") : t("拾到时间", "Time Found");
  const displayDesc = showTranslated ? translatedDescription : item?.description || "";

  return (
    <AnimatePresence>
      {item && (
        <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true">
          <m.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            onClick={onClose}
            className="fixed inset-0 bg-[#18181B]/35"
          />

          <m.aside
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ duration: 0.26, ease: EASE_OUT_EXPO }}
            className="relative z-10 flex h-full w-full max-w-[460px] flex-col border-l border-[#E6E6E4] bg-white shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[#E6E6E4] px-6 py-4">
              <div className="flex items-center gap-2.5">
                <span className="text-[11px] font-semibold uppercase tracking-[0.1em] text-[#7A1B33]">
                  {typeLabel}
                </span>
                <span className="text-[#E6E6E4]">/</span>
                <span className="font-mono text-xs font-medium text-[#52525B] tabular-nums">
                  {item.id}
                </span>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label={t("关闭详情", "Close details")}
                className="flex h-8 w-8 items-center justify-center rounded-md text-[#71717A] transition-colors hover:bg-[#F4F4F5] hover:text-[#18181B]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex-1 space-y-6 overflow-y-auto px-6 py-6">
              <div className="h-52 overflow-hidden rounded-lg border border-[#E6E6E4] bg-[#F4F4F5]">
                {item.image_url || item.thumb_url ? (
                  <img
                    src={item.image_url || item.thumb_url}
                    alt={title}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <CategoryPlaceholder
                    category={item.category}
                    subcategory={item.subcategory}
                    size="lg"
                  />
                )}
              </div>

              <div>
                <div className="flex items-center justify-between gap-3">
                  <h2 className="text-xl font-semibold tracking-[-0.02em] text-[#18181B]">
                    {title}
                  </h2>
                  <span
                    className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                      item.status === "returned"
                        ? "border-[#CBE4D6] bg-[#EDF5F0] text-[#266A4A]"
                        : "border-[#E6C7CF] bg-[#F9F0F2] text-[#7A1B33]"
                    }`}
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        item.status === "returned" ? "bg-[#266A4A]" : "bg-[#7A1B33]"
                      }`}
                    />
                    {statusLabel(item.status)}
                  </span>
                </div>

                {displayDesc && (
                  <div className="mt-3 space-y-2">
                    <p className="text-sm leading-6 text-[#52525B]">{displayDesc}</p>
                    {canTranslate && (
                      <div className="flex items-center gap-3">
                        <button
                          type="button"
                          disabled={isPending}
                          onClick={toggleTranslate}
                          className="inline-flex items-center gap-1.5 rounded-md border border-[#E6E6E4] bg-[#F9F9F8] px-2.5 py-1 text-xs font-medium text-[#7A1B33] transition-colors hover:border-[#E6C6CF] hover:bg-[#FBF4F6] disabled:opacity-50"
                        >
                          <Languages className="h-3.5 w-3.5" />
                          {isPending
                            ? "Translating..."
                            : showTranslated
                              ? "Show original Chinese"
                              : "Translate description"}
                        </button>
                        {showTranslated && (
                          <span className="text-[11px] text-[#71717A]">AI translated</span>
                        )}
                      </div>
                    )}
                    {errorMsg && <p className="text-xs text-[#B83B3E]">{errorMsg}</p>}
                  </div>
                )}
              </div>

              <dl className="divide-y divide-[#EFEFEF] rounded-lg border border-[#E6E6E4] bg-[#FAFAFA] text-sm">
                <div className="flex items-center justify-between gap-4 px-4 py-3">
                  <dt className="flex items-center gap-2 text-xs text-[#71717A]">
                    <MapPin className="h-3.5 w-3.5" />
                    {t("位置信息", "Location")}
                  </dt>
                  <dd className="text-right text-xs font-medium text-[#18181B]">{placeText}</dd>
                </div>
                <div className="flex items-center justify-between gap-4 px-4 py-3">
                  <dt className="flex items-center gap-2 text-xs text-[#71717A]">
                    <Clock className="h-3.5 w-3.5" />
                    {timeLabel}
                  </dt>
                  <dd className="font-mono text-xs font-medium text-[#18181B] tabular-nums">
                    {formatEventTime(item.event_time)}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4 px-4 py-3">
                  <dt className="flex items-center gap-2 text-xs text-[#71717A]">
                    <Tag className="h-3.5 w-3.5" />
                    {t("类目 / 品牌", "Category / Brand")}
                  </dt>
                  <dd className="text-right text-xs font-medium text-[#18181B]">
                    {[categoryLabel(item.category), subcategoryLabel(item.subcategory), item.brand]
                      .filter(Boolean)
                      .join(" · ") || "—"}
                  </dd>
                </div>
              </dl>

              <div className="flex items-start gap-2.5 rounded-md border border-[#E6E6E4] bg-[#F9F9F8] px-3.5 py-3 text-xs leading-5 text-[#52525B]">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[#7A1B33]" />
                <span>
                  {t(
                    "联系方式与隐藏验证答案不对外展示。提交认领后需由校园工作人员线下核验归属并完成交接。",
                    "Contact details and verification answers are kept private. Ownership is confirmed in person by campus staff.",
                  )}
                </span>
              </div>
            </div>

            <div className="flex items-center gap-2.5 border-t border-[#E6E6E4] bg-[#FAFAFA] px-6 py-4">
              <Link
                to={`/matching?type=${item.type}&itemId=${encodeURIComponent(item.id)}`}
                onClick={onClose}
                className="btn-secondary flex h-10 flex-1 items-center justify-center rounded-md text-xs font-medium"
              >
                {t("查找相似匹配", "Find Matches")}
              </Link>
              {item.type === "found" && item.status === "open" ? (
                <Link
                  to={`/claim?itemId=${encodeURIComponent(item.id)}`}
                  onClick={onClose}
                  className="btn-primary flex h-10 flex-[1.3] items-center justify-center gap-1.5 rounded-md text-xs font-medium"
                >
                  {t("申请认领此物品", "Claim This Item")}
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              ) : (
                <Link
                  to="/items"
                  onClick={onClose}
                  className="btn-obsidian flex h-10 flex-[1.3] items-center justify-center gap-1.5 rounded-md text-xs font-medium"
                >
                  {t("在物品大厅查看", "View in Hall")}
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              )}
            </div>
          </m.aside>
        </div>
      )}
    </AnimatePresence>
  );
}
