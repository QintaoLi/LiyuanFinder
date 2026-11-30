import { useEffect, useRef, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search, ArrowUpRight } from "lucide-react";
import { m } from "motion/react";
import {
  MagnifyingGlass,
  Package,
  HandHeart,
  ChatCircleText,
} from "@phosphor-icons/react";
import { Link, useNavigate } from "react-router-dom";
import { apiRequest } from "@/shared/api/client";
import type {
  BootstrapResponse,
  ItemsListResponse,
  ItemsSummaryResponse,
  PublicItem,
} from "@/shared/api/types";
import { ItemCard } from "@/shared/components/ItemCard";
import { ItemDetailDrawer } from "@/shared/components/ItemDetailDrawer";
import {
  SpotlightLink,
  SPRING_INDICATOR,
  StaggerCard,
} from "@/shared/components/MotionPrimitives";
import { useI18n } from "@/shared/i18n";
import { cn } from "@/shared/lib/format";

const HOT_CATEGORIES = ["全部", "电子产品", "证件卡类", "箱包钥匙", "生活用品", "学习用品"];

export function HomePage() {
  const navigate = useNavigate();
  const { t, campusLabel, categoryLabel } = useI18n();
  const searchInputRef = useRef<HTMLInputElement>(null);
  const [searchInput, setSearchInput] = useState("");
  const [activeQuery, setActiveQuery] = useState("");
  const [selectedCampus, setSelectedCampus] = useState("全部");
  const [selectedCategory, setSelectedCategory] = useState("全部");
  const [drawerItem, setDrawerItem] = useState<PublicItem | null>(null);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (
        e.key === "/" &&
        document.activeElement?.tagName !== "INPUT" &&
        document.activeElement?.tagName !== "TEXTAREA"
      ) {
        e.preventDefault();
        requestAnimationFrame(() => {
          searchInputRef.current?.focus();
        });
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const { data: bootstrap } = useQuery({
    queryKey: ["bootstrap"],
    queryFn: () => apiRequest<BootstrapResponse>("/api/meta/bootstrap"),
  });

  const { data: summary } = useQuery({
    queryKey: ["items-summary"],
    queryFn: () => apiRequest<ItemsSummaryResponse>("/api/items/summary"),
  });

  const isFiltering = Boolean(activeQuery.trim()) || selectedCategory !== "全部";
  const { data: feed, isLoading, isError, error } = useQuery({
    queryKey: ["home-feed", activeQuery, selectedCampus, selectedCategory],
    queryFn: () => {
      const params = new URLSearchParams({
        item_type: activeQuery.trim() ? "all" : "found",
        status: "open",
        page: "1",
        page_size: isFiltering ? "12" : "6",
        sort_by: activeQuery.trim() ? "relevance" : "created_at",
      });
      if (activeQuery.trim()) params.set("query", activeQuery.trim());
      if (selectedCampus !== "全部") params.set("campus", selectedCampus);
      if (selectedCategory !== "全部") params.set("category", selectedCategory);
      return apiRequest<ItemsListResponse>(`/api/items?${params.toString()}`);
    },
  });

  function handleSearch(e: FormEvent) {
    e.preventDefault();
    setActiveQuery(searchInput.trim());
  }

  function clearSearch() {
    setSearchInput("");
    setActiveQuery("");
    setSelectedCategory("全部");
  }

  const campuses = ["全部", ...(bootstrap?.campuses ?? ["粤海校区", "丽湖校区"])];
  const categoryChips =
    bootstrap?.categories && bootstrap.categories.length > 0
      ? ["全部", ...bootstrap.categories.slice(0, 5)]
      : HOT_CATEGORIES;

  const serviceSteps = [
    {
      num: "01",
      title: t("登记或智能检索", "Report or Search"),
      desc: t(
        "支持自然语言描述一键建档，或按校区、时间、类别与编号快速排查公开招领记录。",
        "Describe an item in plain text or filter public listings by campus, category, date, or ID.",
      ),
    },
    {
      num: "02",
      title: t("隐蔽特征防冒领", "Private Verification"),
      desc: t(
        "拾物可设置不公开的开放式验证问题；答案仅在服务端受限库比对，绝不回显或发给模型。",
        "Finders may set private verification questions checked strictly server-side—never shown publicly.",
      ),
    },
    {
      num: "03",
      title: t("双校区线下核验交接", "In-Person Handover"),
      desc: t(
        "粤海校区（汇典楼 / 各楼宇服务台）与丽湖校区（启明楼 / 物业前台）经工作人员核验后归还。",
        "Staff at Yuehai (Huidian Bldg) and Lihu (Qiming Bldg) desks confirm ownership before handover.",
      ),
    },
  ];

  return (
    <div>
      {/* BAND 1：清透瓷白点阵顶区 · 12 栏非对称编辑式首屏 */}
      <section className="bg-architectural-grid border-b border-[#E6E6E4]">
        <div className="mx-auto max-w-[1180px] px-4 py-10 md:px-6 md:py-13">
          <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-12 lg:gap-10">
            {/* 左侧 7 栏 */}
            <div className="space-y-6 lg:col-span-7">
              <div>
                <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#7A1B33]">
                  <span>SZU CAMPUS SERVICE</span>
                  <span className="h-px w-5 bg-[#D4D4D8]" />
                  <span>{t("粤海 · 丽湖", "Yuehai · Lihu")}</span>
                </div>
                <h1 className="mt-2.5 text-[32px] font-semibold leading-[1.12] tracking-[-0.035em] text-[#18181B] md:text-[40px]">
                  {t("荔园失物招领", "SZU Lost & Found")}
                </h1>
                <p className="mt-2.5 max-w-xl text-sm leading-6 text-[#52525B]">
                  {t(
                    "面向深圳大学两校区师生的公开招领检索、多维特征排查与线下核验服务。",
                    "Campus-wide lost & found registry, smart matching, and staff-verified handover for Shenzhen University.",
                  )}
                </p>
              </div>

              <form
                onSubmit={handleSearch}
                className="surface-elevated search-halo flex h-[54px] items-center gap-2 rounded-lg border border-[#DCDCD9] bg-white px-2"
              >
                <Search className="ml-2.5 h-[18px] w-[18px] shrink-0 text-[#71717A]" />
                <input
                  ref={searchInputRef}
                  type="text"
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder={t(
                    "搜索物品、地点或编号（如：图书馆 耳机 / F001）",
                    "Search item, location, or ID (e.g. Library earphones / F001)",
                  )}
                  className="h-full min-w-0 flex-1 bg-transparent px-1.5 text-[14.5px] text-[#18181B] outline-none placeholder:text-[#A1A1AA]"
                />
                {activeQuery ? (
                  <button
                    type="button"
                    onClick={clearSearch}
                    className="px-2 text-xs text-[#71717A] transition-colors hover:text-[#18181B]"
                  >
                    {t("清除", "Clear")}
                  </button>
                ) : (
                  <kbd className="hidden rounded border border-[#E6E6E4] bg-[#F9F9F8] px-1.5 py-0.5 text-[11px] font-medium text-[#71717A] sm:inline-block">
                    /
                  </kbd>
                )}

                <Link
                  to="/agent"
                  title={t("用自然语言向智能助手提问", "Ask the AI assistant")}
                  className="btn-secondary hidden h-9 shrink-0 items-center gap-1.5 rounded-md px-3 text-xs font-medium sm:inline-flex"
                >
                  <ChatCircleText size={15} weight="duotone" className="text-[#7A1B33]" />
                  <span>{t("问助手", "Ask AI")}</span>
                </Link>

                <button
                  type="submit"
                  className="btn-obsidian h-9 shrink-0 rounded-md px-5 text-sm font-medium"
                >
                  {t("搜索", "Search")}
                </button>
              </form>

              <div className="flex flex-wrap items-center gap-1.5">
                <span className="mr-0.5 text-xs text-[#71717A]">{t("快速筛选：", "Filter:")}</span>
                {categoryChips.map((cat) => {
                  const active = selectedCategory === cat;
                  return (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => setSelectedCategory(cat)}
                      className={cn(
                        "whitespace-nowrap rounded-full border px-2.5 py-1 text-xs transition-colors",
                        active
                          ? "border-[#18181B] bg-[#18181B] font-medium text-white"
                          : "border-[#E4E4E7] bg-white text-[#52525B] hover:border-[#C4C4CC] hover:text-[#18181B]",
                      )}
                    >
                      {categoryLabel(cat)}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* 右侧 5 栏：堆叠双主卡 + 实时台账 */}
            <div className="space-y-3 lg:col-span-5">
              <SpotlightLink
                to="/register/lost"
                className="spotlight-primary group flex items-center justify-between rounded-lg bg-[#7A1B33] px-5 py-4.5 text-white hover:bg-[#611327]"
              >
                <div className="relative z-10 flex items-center gap-3.5">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-white/12 transition-colors group-hover:bg-white/18">
                    <Package size={22} weight="duotone" className="text-white" />
                  </div>
                  <div>
                    <div className="text-[16px] font-semibold tracking-[-0.01em]">
                      {t("我丢了东西", "I Lost Something")}
                    </div>
                    <div className="mt-0.5 text-xs text-white/75">
                      {t("发布失物登记，自动排查相似拾物", "Post a lost item and find matches")}
                    </div>
                  </div>
                </div>
                <span className="relative z-10 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-white/15 transition-colors group-hover:bg-white/25">
                  <ArrowUpRight className="h-4 w-4 text-white transition-transform duration-150 group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />
                </span>
              </SpotlightLink>

              <SpotlightLink
                to="/register/found"
                className="surface-elevated spotlight-light group flex items-center justify-between rounded-lg border border-[#E6E6E4] bg-white px-5 py-4.5 text-[#18181B]"
              >
                <div className="relative z-10 flex items-center gap-3.5">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-[#F9F0F2] transition-colors group-hover:bg-[#F2DFE4]">
                    <HandHeart size={22} weight="duotone" className="text-[#7A1B33]" />
                  </div>
                  <div>
                    <div className="text-[16px] font-semibold tracking-[-0.01em] text-[#18181B]">
                      {t("我捡到东西", "I Found Something")}
                    </div>
                    <div className="mt-0.5 text-xs text-[#71717A]">
                      {t("录入拾物与保管位置，设置防冒领验证", "Log a found item & handover spot")}
                    </div>
                  </div>
                </div>
                <span className="relative z-10 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-[#E6E6E4] bg-[#F9F9F8] text-[#52525B] transition-colors group-hover:border-[#7A1B33] group-hover:text-[#7A1B33]">
                  <ArrowUpRight className="h-4 w-4 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />
                </span>
              </SpotlightLink>

              <div className="grid grid-cols-3 divide-x divide-[#E6E6E4] rounded-lg border border-[#E6E6E4] bg-white py-3 text-center tabular-nums">
                <div>
                  <div className="font-mono text-base font-semibold text-[#18181B]">
                    {summary?.open_found_count ?? "—"}
                  </div>
                  <div className="mt-0.5 text-[11px] text-[#71717A]">
                    {t("在招领物品", "Open Found")}
                  </div>
                </div>
                <div>
                  <div className="font-mono text-base font-semibold text-[#266A4A]">
                    {summary?.returned_count ?? "—"}
                  </div>
                  <div className="mt-0.5 text-[11px] text-[#71717A]">
                    {t("已成功归还", "Returned")}
                  </div>
                </div>
                <div>
                  <div className="font-mono text-base font-semibold text-[#18181B]">
                    {t("78 栋", "78 Bldgs")}
                  </div>
                  <div className="mt-0.5 text-[11px] text-[#71717A]">
                    {t("校园图谱覆盖", "Campus Graph")}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* BAND 2：纯白全宽画廊带 */}
      <section className="border-b border-[#E6E6E4] bg-white">
        <div className="mx-auto max-w-[1180px] space-y-5 px-4 py-10 md:px-6 md:py-11">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#71717A]">
                PUBLIC REGISTRY
              </div>
              <div className="mt-1 flex items-baseline gap-3">
                <h2 className="text-xl font-semibold tracking-[-0.02em] text-[#18181B] tabular-nums">
                  {isFiltering
                    ? `${t("筛选结果", "Results")} · ${feed?.total ?? 0}`
                    : t("最新招领", "Latest Found Items")}
                </h2>
                {isFiltering ? (
                  <button
                    type="button"
                    onClick={() => navigate(`/items?query=${encodeURIComponent(activeQuery)}`)}
                    className="text-xs font-medium text-[#7A1B33] hover:underline"
                  >
                    {t("在物品大厅高级筛选", "Advanced filters")}
                  </button>
                ) : (
                  <Link
                    to="/items"
                    className="text-xs font-medium text-[#71717A] transition-colors hover:text-[#18181B]"
                  >
                    {t("查看全部记录", "View all")}
                  </Link>
                )}
              </div>
            </div>

            <div className="inline-flex rounded-md border border-[#E6E6E4] bg-[#F9F9F8] p-0.5">
              {campuses.map((campus) => {
                const active = selectedCampus === campus;
                return (
                  <button
                    key={campus}
                    type="button"
                    onClick={() => setSelectedCampus(campus)}
                    className={cn(
                      "relative rounded px-3.5 py-1.5 text-xs transition-colors",
                      active ? "font-medium text-white" : "text-[#52525B] hover:text-[#18181B]",
                    )}
                  >
                    {active && (
                      <m.span
                        layoutId="home-campus-pill"
                        transition={SPRING_INDICATOR}
                        className="absolute inset-0 rounded bg-[#7A1B33]"
                      />
                    )}
                    <span className="relative z-10">{campusLabel(campus)}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {isError ? (
            <div className="rounded-lg border border-[#F2C6C2] bg-[#FEF3F2] px-4 py-3 text-sm text-[#B42318]">
              {t("加载失败：", "Failed to load: ")}
              {(error as Error)?.message || t("请稍后重试", "Please retry")}
            </div>
          ) : isLoading ? (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {Array.from({ length: 6 }).map((_, idx) => (
                <div
                  key={idx}
                  className="skeleton-shimmer h-[194px] rounded-lg border border-[#E6E6E4]"
                />
              ))}
            </div>
          ) : feed?.results.length ? (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {feed.results.map((entry, idx) => (
                <StaggerCard key={entry.item.id} index={idx}>
                  <ItemCard
                    item={entry.item}
                    relevance={entry.relevance}
                    onSelect={setDrawerItem}
                  />
                </StaggerCard>
              ))}
            </div>
          ) : (
            <div className="rounded-lg border border-[#E6E6E4] bg-[#FAFAFA] p-10 text-center">
              <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-lg bg-[#F9F0F2]">
                <MagnifyingGlass size={24} weight="duotone" className="text-[#7A1B33]" />
              </div>
              <p className="text-sm text-[#52525B]">
                {t(
                  "当前筛选条件下暂无开放记录。可切换校区或分类，或直接发布失物登记。",
                  "No open items match your current filter. Try another campus or report a lost item.",
                )}
              </p>
              <div className="mt-4 flex justify-center gap-2.5">
                <button
                  type="button"
                  onClick={clearSearch}
                  className="btn-secondary rounded-md px-4 py-1.5 text-xs font-medium"
                >
                  {t("重置筛选", "Reset")}
                </button>
                <Link
                  to="/register/lost"
                  className="btn-primary rounded-md px-4 py-1.5 text-xs font-medium"
                >
                  {t("登记失物", "Report Lost")}
                </Link>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* BAND 3：浅中性灰流程带（清透无黄调） */}
      <section className="bg-[#F2F2F1]">
        <div className="mx-auto max-w-[1180px] px-4 py-9 md:px-6 md:py-10">
          <div className="mb-5 flex flex-wrap items-end justify-between gap-2">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#71717A]">
                HOW IT WORKS
              </div>
              <h2 className="mt-1 text-lg font-semibold tracking-[-0.02em] text-[#18181B]">
                {t("校园寻物与线下交接流程", "How Claiming & Handover Works")}
              </h2>
            </div>
            <Link to="/claim" className="text-xs font-medium text-[#7A1B33] hover:underline">
              {t("前往认领中心", "Go to Claim Center")}
            </Link>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {serviceSteps.map((step) => (
              <div
                key={step.num}
                className="rounded-lg border border-[#E6E6E4] bg-white p-5"
              >
                <div className="font-mono text-xs font-semibold tracking-[0.08em] text-[#7A1B33]">
                  STEP {step.num}
                </div>
                <h3 className="mt-2 text-sm font-semibold text-[#18181B]">{step.title}</h3>
                <p className="mt-1.5 text-xs leading-6 text-[#52525B]">{step.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <ItemDetailDrawer item={drawerItem} onClose={() => setDrawerItem(null)} />
    </div>
  );
}
