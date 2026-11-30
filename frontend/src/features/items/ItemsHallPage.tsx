import { useEffect, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Search, ChevronLeft, ChevronRight } from "lucide-react";
import { MagnifyingGlass } from "@phosphor-icons/react";
import { apiRequest } from "@/shared/api/client";
import type { BootstrapResponse, ItemsListResponse, PublicItem } from "@/shared/api/types";
import { ItemCard } from "@/shared/components/ItemCard";
import { ItemDetailDrawer } from "@/shared/components/ItemDetailDrawer";
import { StaggerCard } from "@/shared/components/MotionPrimitives";
import { useI18n } from "@/shared/i18n";

const PAGE_SIZE = 12;

export function ItemsHallPage() {
  const { t, campusLabel, categoryLabel } = useI18n();
  const [searchParams, setSearchParams] = useSearchParams();

  const [itemType, setItemType] = useState<"all" | "lost" | "found">(
    (searchParams.get("type") as "all" | "lost" | "found") || "all",
  );
  const [category, setCategory] = useState(searchParams.get("category") || "全部");
  const [campus, setCampus] = useState(searchParams.get("campus") || "全部");
  const [status, setStatus] = useState<"open" | "all" | "returned" | "revoked">(
    (searchParams.get("status") as "open" | "all" | "returned" | "revoked") || "open",
  );
  const [sortBy, setSortBy] = useState<"created_at" | "event_time" | "relevance">("created_at");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [keywordInput, setKeywordInput] = useState(searchParams.get("query") || "");
  const [appliedKeyword, setAppliedKeyword] = useState(searchParams.get("query") || "");
  const [page, setPage] = useState(1);
  const [drawerItem, setDrawerItem] = useState<PublicItem | null>(null);

  useEffect(() => {
    const q = searchParams.get("query") || "";
    if (q !== appliedKeyword) {
      setKeywordInput(q);
      setAppliedKeyword(q);
      setPage(1);
    }
  }, [searchParams, appliedKeyword]);

  const { data: bootstrap } = useQuery({
    queryKey: ["bootstrap"],
    queryFn: () => apiRequest<BootstrapResponse>("/api/meta/bootstrap"),
  });

  const { data, isLoading, isError, error } = useQuery({
    queryKey: [
      "items-hall",
      itemType,
      category,
      campus,
      status,
      sortBy,
      dateFrom,
      dateTo,
      appliedKeyword,
      page,
    ],
    queryFn: () => {
      const params = new URLSearchParams({
        item_type: itemType,
        status,
        sort_by: sortBy,
        page: String(page),
        page_size: String(PAGE_SIZE),
      });
      if (category !== "全部") params.set("category", category);
      if (campus !== "全部") params.set("campus", campus);
      if (dateFrom) params.set("date_from", `${dateFrom}T00:00:00+08:00`);
      if (dateTo) params.set("date_to", `${dateTo}T23:59:59+08:00`);
      if (appliedKeyword.trim()) params.set("query", appliedKeyword.trim());
      return apiRequest<ItemsListResponse>(`/api/items?${params.toString()}`);
    },
  });

  function handleSearch(e: FormEvent) {
    e.preventDefault();
    const trimmed = keywordInput.trim();
    setAppliedKeyword(trimmed);
    setPage(1);
    const next = new URLSearchParams(searchParams);
    if (trimmed) next.set("query", trimmed);
    else next.delete("query");
    setSearchParams(next, { replace: true });
  }

  function handleReset() {
    setItemType("all");
    setCategory("全部");
    setCampus("全部");
    setStatus("open");
    setSortBy("created_at");
    setDateFrom("");
    setDateTo("");
    setKeywordInput("");
    setAppliedKeyword("");
    setPage(1);
    setSearchParams({}, { replace: true });
  }

  const total = data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-[-0.02em] text-[#18181B]">
          {t("物品大厅", "Items Directory")}
        </h1>
        <p className="mt-0.5 text-xs text-[#71717A]">
          {t(
            "按校区、类别、日期与关键词检索公开失物和拾物记录",
            "Browse and filter public lost and found reports across both campuses",
          )}
        </p>
      </div>

      <form
        onSubmit={handleSearch}
        className="space-y-3 rounded-lg border border-[#E6E6E4] bg-white p-4"
      >
        <div className="flex flex-col gap-2 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#A1A1AA]" />
            <input
              type="text"
              value={keywordInput}
              onChange={(e) => setKeywordInput(e.target.value)}
              placeholder={t(
                "搜索物品特征、地点或编号（如：白色耳机 / 图书馆 / F001）",
                "Search item features, building, or ID (e.g. earphones / F001)",
              )}
              className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white pl-9 pr-3 text-sm text-[#18181B] outline-none transition-colors focus:border-[#7A1B33]"
            />
          </div>
          <div className="flex gap-2">
            <button type="submit" className="btn-obsidian h-9 rounded-md px-4 text-sm font-medium">
              {t("查询", "Search")}
            </button>
            <button
              type="button"
              onClick={handleReset}
              className="btn-secondary h-9 rounded-md px-3.5 text-sm"
            >
              {t("重置", "Reset")}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2.5 md:grid-cols-3 lg:grid-cols-6">
          <label className="space-y-1 text-xs text-[#71717A]">
            <span>{t("类型", "Type")}</span>
            <select
              value={itemType}
              onChange={(e) => {
                setItemType(e.target.value as "all" | "lost" | "found");
                setPage(1);
              }}
              className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
            >
              <option value="all">{t("全部类型", "All Types")}</option>
              <option value="found">{t("拾物", "Found")}</option>
              <option value="lost">{t("失物", "Lost")}</option>
            </select>
          </label>

          <label className="space-y-1 text-xs text-[#71717A]">
            <span>{t("类别", "Category")}</span>
            <select
              value={category}
              onChange={(e) => {
                setCategory(e.target.value);
                setPage(1);
              }}
              className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
            >
              <option value="全部">{t("全部类别", "All Categories")}</option>
              {(bootstrap?.categories ?? []).map((c) => (
                <option key={c} value={c}>
                  {categoryLabel(c)}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1 text-xs text-[#71717A]">
            <span>{t("校区", "Campus")}</span>
            <select
              value={campus}
              onChange={(e) => {
                setCampus(e.target.value);
                setPage(1);
              }}
              className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
            >
              <option value="全部">{t("全部校区", "All Campuses")}</option>
              {(bootstrap?.campuses ?? []).map((c) => (
                <option key={c} value={c}>
                  {campusLabel(c)}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1 text-xs text-[#71717A]">
            <span>{t("状态", "Status")}</span>
            <select
              value={status}
              onChange={(e) => {
                setStatus(e.target.value as "open" | "all" | "returned" | "revoked");
                setPage(1);
              }}
              className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
            >
              <option value="open">{t("开放中", "Open")}</option>
              <option value="all">{t("全部状态", "All Statuses")}</option>
              <option value="returned">{t("已归还", "Returned")}</option>
              <option value="revoked">{t("已撤销", "Revoked")}</option>
            </select>
          </label>

          <label className="space-y-1 text-xs text-[#71717A]">
            <span>{t("起始日期", "From")}</span>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => {
                setDateFrom(e.target.value);
                setPage(1);
              }}
              className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
            />
          </label>

          <label className="space-y-1 text-xs text-[#71717A]">
            <span>{t("结束日期", "To")}</span>
            <input
              type="date"
              value={dateTo}
              onChange={(e) => {
                setDateTo(e.target.value);
                setPage(1);
              }}
              className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
            />
          </label>
        </div>
      </form>

      <div className="flex items-center justify-between gap-3">
        <span className="text-sm font-medium text-[#18181B] tabular-nums">
          {t(`共 ${total} 条记录`, `${total} items`)}
        </span>
        <div className="flex items-center gap-2 text-xs text-[#71717A]">
          <span>{t("排序", "Sort")}</span>
          <select
            value={sortBy}
            onChange={(e) => {
              setSortBy(e.target.value as "created_at" | "event_time" | "relevance");
              setPage(1);
            }}
            className="h-8 rounded-md border border-[#E6E6E4] bg-white px-2.5 text-xs text-[#18181B]"
          >
            <option value="created_at">{t("最新发布", "Newest")}</option>
            <option value="event_time">{t("发生时间", "Event Time")}</option>
            <option value="relevance">{t("相关度", "Relevance")}</option>
          </select>
        </div>
      </div>

      {isError ? (
        <div className="rounded-lg border border-[#F2C6C2] bg-[#FEF3F2] px-4 py-3 text-sm text-[#B42318]">
          {t("查询失败：", "Query failed: ")}
          {(error as Error)?.message || t("请检查筛选条件", "Please check filters")}
        </div>
      ) : isLoading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="skeleton-shimmer h-[194px] rounded-lg border border-[#E6E6E4]" />
          ))}
        </div>
      ) : data?.results.length ? (
        <>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {data.results.map((entry, idx) => (
              <StaggerCard key={entry.item.id} index={idx}>
                <ItemCard
                  item={entry.item}
                  relevance={entry.relevance}
                  onSelect={setDrawerItem}
                />
              </StaggerCard>
            ))}
          </div>

          {totalPages > 1 && (
            <div className="flex items-center justify-center gap-3 pt-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="btn-secondary flex h-8 items-center gap-1 rounded-md px-3 text-xs disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                {t("上一页", "Prev")}
              </button>
              <span className="text-xs text-[#71717A] tabular-nums">
                {page} / {totalPages}
              </span>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="btn-secondary flex h-8 items-center gap-1 rounded-md px-3 text-xs disabled:opacity-40"
              >
                {t("下一页", "Next")}
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          )}
        </>
      ) : (
        <div className="rounded-lg border border-[#E6E6E4] bg-white p-10 text-center text-sm text-[#71717A]">
          <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-lg bg-[#F9F0F2]">
            <MagnifyingGlass size={24} weight="duotone" className="text-[#7A1B33]" />
          </div>
          {t("没有符合条件的记录，可放宽筛选条件后重试。", "No matching items found.")}
        </div>
      )}

      <ItemDetailDrawer item={drawerItem} onClose={() => setDrawerItem(null)} />
    </div>
  );
}
