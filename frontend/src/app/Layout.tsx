import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Bot,
  Home,
  Search,
  PlusCircle,
  GitCompareArrows,
  LogOut,
  Globe,
  Github,
  Mail,
  ChevronDown,
  ShieldCheck,
  BarChart3,
  FlaskConical,
  Menu,
  X,
} from "lucide-react";
import { HandHeart, Package } from "@phosphor-icons/react";
import { AnimatePresence, m } from "motion/react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { fetchBootstrap } from "@/shared/api/queries";
import { PageTransition, SPRING_INDICATOR } from "@/shared/components/MotionPrimitives";
import { useI18n } from "@/shared/i18n";
import { cn } from "@/shared/lib/format";

interface LayoutProps {
  dataMode: "formal" | "test";
  accessRequired: boolean;
  onLogout: () => void;
}

export function Layout({ dataMode, accessRequired, onLogout }: LayoutProps) {
  const location = useLocation();
  const { locale, toggleLocale, t } = useI18n();
  const isFullBleed = location.pathname === "/";

  const { data: bootstrap } = useQuery({
    queryKey: ["bootstrap"],
    queryFn: ({ signal }) => fetchBootstrap(signal),
    staleTime: 60_000,
  });

  const llmConfigured = Boolean(bootstrap?.capabilities?.llm?.configured);

  const [openMenu, setOpenMenu] = useState<"register" | "course" | "mobileMore" | null>(null);
  const [mobileRegisterSheet, setMobileRegisterSheet] = useState(false);
  const headerRef = useRef<HTMLElement>(null);

  // 路由切换时收起下拉与弹层
  useEffect(() => {
    setOpenMenu(null);
    setMobileRegisterSheet(false);
  }, [location.pathname, location.search]);

  // 点击外部或 Esc 收起下拉
  useEffect(() => {
    if (!openMenu && !mobileRegisterSheet) return;
    function onPointerDown(e: MouseEvent) {
      if (openMenu && headerRef.current && !headerRef.current.contains(e.target as Node)) {
        setOpenMenu(null);
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpenMenu(null);
        setMobileRegisterSheet(false);
      }
    }
    document.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [openMenu, mobileRegisterSheet]);

  const isRegisterActive = location.pathname.startsWith("/register");
  const isCourseActive =
    location.pathname === "/analytics" || location.pathname === "/experiments";

  const footerLinks = [
    { to: "/items", label: t("物品大厅", "Items") },
    { to: "/register/lost", label: t("失物登记", "Report Lost") },
    { to: "/register/found", label: t("拾物登记", "Report Found") },
    { to: "/claim", label: t("认领中心", "Claim") },
  ];

  return (
    <div className="flex min-h-screen flex-col bg-[#F9F9F8] pb-20 md:pb-0">
      {/* 顶栏：2px 酒红建筑眉线 + 纯白导航 + 课程展示折叠 + 语言切换 */}
      <header
        ref={headerRef}
        className="sticky top-0 z-30 border-t-2 border-b border-t-[#7A1B33] border-b-[#E6E6E4] bg-white"
      >
        <div className="mx-auto flex h-14 max-w-[1180px] items-center justify-between gap-3 px-4 md:px-6">
          <div className="flex min-w-0 items-center gap-4 lg:gap-6">
            <NavLink to="/" className="flex shrink-0 items-center gap-2">
              <img
                src="/assets/logo-mark.webp"
                alt={t("荔园寻物通", "LiyuanFinder")}
                className="h-7 w-7 rounded object-contain"
              />
              <span className="whitespace-nowrap text-[15px] font-semibold tracking-[-0.02em] text-[#18181B]">
                {t("荔园寻物通", "LiyuanFinder")}
              </span>
              {dataMode === "test" && (
                <span className="whitespace-nowrap rounded border border-[#E6C7CF] bg-[#F9F0F2] px-1.5 py-0.5 text-[10px] font-medium text-[#7A1B33]">
                  {t("测试", "TEST")}
                </span>
              )}
            </NavLink>

            {/* 桌面主导航：物品大厅 / 登记物品(双入口) / 智能匹配 / 认领中心 / [助手按能力开放] */}
            <nav className="hidden h-14 items-center gap-1 md:flex" aria-label={t("主导航", "Main navigation")}>
              <NavLink
                to="/items"
                className={({ isActive }) =>
                  cn(
                    "relative flex h-14 items-center whitespace-nowrap px-2.5 text-[13.5px] transition-colors",
                    isActive
                      ? "font-semibold text-[#7A1B33]"
                      : "text-[#52525B] hover:text-[#18181B]",
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <span>{t("物品大厅", "Items")}</span>
                    {isActive && (
                      <m.span
                        layoutId="top-nav-indicator"
                        transition={SPRING_INDICATOR}
                        className="absolute bottom-0 left-2 right-2 h-[2px] rounded-full bg-[#7A1B33]"
                      />
                    )}
                  </>
                )}
              </NavLink>

              {/* 登记物品双入口下拉 */}
              <div className="relative flex h-14 items-center">
                <button
                  type="button"
                  aria-expanded={openMenu === "register"}
                  aria-haspopup="menu"
                  onClick={() => setOpenMenu((m) => (m === "register" ? null : "register"))}
                  className={cn(
                    "relative flex h-14 items-center gap-1 whitespace-nowrap px-2.5 text-[13.5px] transition-colors",
                    isRegisterActive
                      ? "font-semibold text-[#7A1B33]"
                      : "text-[#52525B] hover:text-[#18181B]",
                  )}
                >
                  <span>{t("登记物品", "Report")}</span>
                  <ChevronDown
                    className={cn(
                      "h-3.5 w-3.5 transition-transform",
                      openMenu === "register" && "rotate-180",
                    )}
                  />
                  {isRegisterActive && (
                    <m.span
                      layoutId="top-nav-indicator"
                      transition={SPRING_INDICATOR}
                      className="absolute bottom-0 left-2 right-2 h-[2px] rounded-full bg-[#7A1B33]"
                    />
                  )}
                </button>

                {openMenu === "register" && (
                  <div
                    role="menu"
                    className="surface-elevated absolute left-0 top-[52px] z-40 w-56 rounded-lg border border-[#E6E6E4] bg-white p-1.5"
                  >
                    <Link
                      role="menuitem"
                      to="/register/lost"
                      className="flex items-start gap-2.5 rounded-md px-3 py-2.5 transition-colors hover:bg-[#F9F9F8]"
                    >
                      <Package size={18} weight="duotone" className="mt-0.5 shrink-0 text-[#7A1B33]" />
                      <div>
                        <div className="text-[13px] font-medium text-[#18181B]">
                          {t("失物登记", "Report Lost Item")}
                        </div>
                        <div className="text-[11px] text-[#71717A]">
                          {t("我丢了东西，发布线索排查", "Post lost clues to match")}
                        </div>
                      </div>
                    </Link>
                    <Link
                      role="menuitem"
                      to="/register/found"
                      className="flex items-start gap-2.5 rounded-md px-3 py-2.5 transition-colors hover:bg-[#F9F9F8]"
                    >
                      <HandHeart size={18} weight="duotone" className="mt-0.5 shrink-0 text-[#7A1B33]" />
                      <div>
                        <div className="text-[13px] font-medium text-[#18181B]">
                          {t("拾物登记", "Report Found Item")}
                        </div>
                        <div className="text-[11px] text-[#71717A]">
                          {t("我捡到东西，留保管线索", "Log found item & desk info")}
                        </div>
                      </div>
                    </Link>
                  </div>
                )}
              </div>

              <NavLink
                to="/matching"
                className={({ isActive }) =>
                  cn(
                    "relative flex h-14 items-center whitespace-nowrap px-2.5 text-[13.5px] transition-colors",
                    isActive
                      ? "font-semibold text-[#7A1B33]"
                      : "text-[#52525B] hover:text-[#18181B]",
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <span>{t("智能匹配", "Match")}</span>
                    {isActive && (
                      <m.span
                        layoutId="top-nav-indicator"
                        transition={SPRING_INDICATOR}
                        className="absolute bottom-0 left-2 right-2 h-[2px] rounded-full bg-[#7A1B33]"
                      />
                    )}
                  </>
                )}
              </NavLink>

              <NavLink
                to="/claim"
                className={({ isActive }) =>
                  cn(
                    "relative flex h-14 items-center whitespace-nowrap px-2.5 text-[13.5px] transition-colors",
                    isActive
                      ? "font-semibold text-[#7A1B33]"
                      : "text-[#52525B] hover:text-[#18181B]",
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <span>{t("认领中心", "Claim")}</span>
                    {isActive && (
                      <m.span
                        layoutId="top-nav-indicator"
                        transition={SPRING_INDICATOR}
                        className="absolute bottom-0 left-2 right-2 h-[2px] rounded-full bg-[#7A1B33]"
                      />
                    )}
                  </>
                )}
              </NavLink>

              {/* 智能助手按服务端能力动态开放到主栏 */}
              {llmConfigured && (
                <NavLink
                  to="/agent"
                  className={({ isActive }) =>
                    cn(
                      "relative flex h-14 items-center whitespace-nowrap px-2.5 text-[13.5px] transition-colors",
                      isActive
                        ? "font-semibold text-[#7A1B33]"
                        : "text-[#52525B] hover:text-[#18181B]",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      <span>{t("智能助手", "Assistant")}</span>
                      {isActive && (
                        <m.span
                          layoutId="top-nav-indicator"
                          transition={SPRING_INDICATOR}
                          className="absolute bottom-0 left-2 right-2 h-[2px] rounded-full bg-[#7A1B33]"
                        />
                      )}
                    </>
                  )}
                </NavLink>
              )}
            </nav>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {/* 桌面右侧：课程展示（收拢统计快照与算法实验） */}
            <div className="relative hidden md:block">
              <button
                type="button"
                aria-expanded={openMenu === "course"}
                aria-haspopup="menu"
                onClick={() => setOpenMenu((m) => (m === "course" ? null : "course"))}
                className={cn(
                  "flex h-8 items-center gap-1 whitespace-nowrap rounded-md px-2.5 text-xs transition-colors",
                  isCourseActive
                    ? "bg-[#F9F0F2] font-semibold text-[#7A1B33]"
                    : "text-[#52525B] hover:bg-[#F4F4F5] hover:text-[#18181B]",
                )}
              >
                <span>{t("课程展示", "Showcase")}</span>
                <ChevronDown
                  className={cn(
                    "h-3.5 w-3.5 transition-transform",
                    openMenu === "course" && "rotate-180",
                  )}
                />
              </button>

              {openMenu === "course" && (
                <div
                  role="menu"
                  className="surface-elevated absolute right-0 top-10 z-40 w-52 rounded-lg border border-[#E6E6E4] bg-white p-1.5"
                >
                  <Link
                    role="menuitem"
                    to="/analytics"
                    className="flex items-center gap-2.5 rounded-md px-3 py-2 text-xs text-[#18181B] transition-colors hover:bg-[#F9F9F8]"
                  >
                    <BarChart3 className="h-3.5 w-3.5 text-[#7A1B33]" />
                    <span>{t("登记统计快照", "Analytics Snapshot")}</span>
                  </Link>
                  <Link
                    role="menuitem"
                    to="/experiments"
                    className="flex items-center gap-2.5 rounded-md px-3 py-2 text-xs text-[#18181B] transition-colors hover:bg-[#F9F9F8]"
                  >
                    <FlaskConical className="h-3.5 w-3.5 text-[#7A1B33]" />
                    <span>{t("算法实验对比", "Algorithm Benchmarks")}</span>
                  </Link>
                  {!llmConfigured && (
                    <Link
                      role="menuitem"
                      to="/agent"
                      className="mt-1 flex items-center gap-2.5 border-t border-[#EFEFEF] px-3 pb-1.5 pt-2.5 text-xs text-[#71717A] transition-colors hover:text-[#18181B]"
                    >
                      <Bot className="h-3.5 w-3.5" />
                      <span>{t("智能助手（当前未启用）", "Assistant (Offline)")}</span>
                    </Link>
                  )}
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={toggleLocale}
              title={t("Switch to English", "切换为中文")}
              className="btn-secondary flex h-8 items-center gap-1 rounded-md px-2.5 text-xs font-medium"
            >
              <Globe className="h-3.5 w-3.5 text-[#7A1B33]" />
              <span>{locale === "zh" ? "EN" : "中文"}</span>
            </button>

            {accessRequired && (
              <button
                type="button"
                onClick={onLogout}
                className="btn-secondary flex h-8 items-center gap-1 rounded-md px-2.5 text-xs font-medium"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">{t("退出", "Sign out")}</span>
              </button>
            )}

            {/* 移动端紧凑菜单：直达课程展示（统计快照/算法实验）与认领/助手 */}
            <div className="relative md:hidden">
              <button
                type="button"
                aria-label={t("打开更多菜单", "Open menu")}
                aria-expanded={openMenu === "mobileMore"}
                onClick={() => setOpenMenu((m) => (m === "mobileMore" ? null : "mobileMore"))}
                className="btn-secondary flex h-9 w-9 items-center justify-center rounded-md"
              >
                {openMenu === "mobileMore" ? (
                  <X className="h-4 w-4" />
                ) : (
                  <Menu className="h-4 w-4" />
                )}
              </button>

              {openMenu === "mobileMore" && (
                <div
                  role="menu"
                  className="surface-elevated absolute right-0 top-11 z-40 w-52 rounded-lg border border-[#E6E6E4] bg-white p-1.5"
                >
                  <div className="px-3 py-1 text-[11px] font-medium text-[#71717A]">
                    {t("课程展示", "Course Showcase")}
                  </div>
                  <Link
                    role="menuitem"
                    to="/analytics"
                    className="flex min-h-[40px] items-center gap-2.5 rounded-md px-3 text-xs text-[#18181B] hover:bg-[#F9F9F8]"
                  >
                    <BarChart3 className="h-4 w-4 text-[#7A1B33]" />
                    <span>{t("登记统计快照", "Analytics Snapshot")}</span>
                  </Link>
                  <Link
                    role="menuitem"
                    to="/experiments"
                    className="flex min-h-[40px] items-center gap-2.5 rounded-md px-3 text-xs text-[#18181B] hover:bg-[#F9F9F8]"
                  >
                    <FlaskConical className="h-4 w-4 text-[#7A1B33]" />
                    <span>{t("算法实验对比", "Algorithm Benchmarks")}</span>
                  </Link>
                  <div className="my-1 border-t border-[#EFEFEF]" />
                  {llmConfigured ? (
                    <Link
                      role="menuitem"
                      to="/claim"
                      className="flex min-h-[40px] items-center gap-2.5 rounded-md px-3 text-xs text-[#18181B] hover:bg-[#F9F9F8]"
                    >
                      <ShieldCheck className="h-4 w-4 text-[#7A1B33]" />
                      <span>{t("认领中心", "Claim Center")}</span>
                    </Link>
                  ) : (
                    <Link
                      role="menuitem"
                      to="/agent"
                      className="flex min-h-[40px] items-center gap-2.5 rounded-md px-3 text-xs text-[#71717A] hover:bg-[#F9F9F8]"
                    >
                      <Bot className="h-4 w-4" />
                      <span>{t("智能助手（未启用）", "Assistant (Offline)")}</span>
                    </Link>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      </header>

      {/* 主体：首页全宽色带交替，内页标准 1180px 留白版心 */}
      <main
        className={
          isFullBleed
            ? "flex-1"
            : "mx-auto w-full max-w-[1180px] flex-1 px-4 py-6 md:px-6 md:py-9"
        }
      >
        <PageTransition routeKey={location.pathname}>
          <Outlet />
        </PageTransition>
      </main>

      {/* 精简紧凑的深炭黑页脚 */}
      <footer className="border-t border-[#27272A] bg-[#18181B] text-[#D4D4D8]">
        <div className="mx-auto max-w-[1180px] px-4 py-5 md:px-6">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-2.5">
              <img
                src="/assets/favicon.png"
                alt={t("荔园寻物通", "LiyuanFinder")}
                className="h-5 w-5 rounded"
              />
              <span className="text-sm font-semibold text-white">
                {t("荔园寻物通", "LiyuanFinder")}
              </span>
              <span className="text-xs text-[#71717A]">
                · {t("深圳大学失物招领", "SZU Lost & Found")}
              </span>
            </div>

            <nav className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-[#A1A1AA]">
              {footerLinks.map((item) => (
                <Link key={item.to} to={item.to} className="transition-colors hover:text-white">
                  {item.label}
                </Link>
              ))}
            </nav>

            <div className="flex flex-wrap items-center gap-4 text-xs text-[#A1A1AA]">
              <a
                href="https://github.com/QintaoLi/LiyuanFinder"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 transition-colors hover:text-white"
              >
                <Github className="h-3.5 w-3.5" />
                <span>GitHub</span>
              </a>
              <a
                href="mailto:hi.coopertian@gmail.com"
                className="inline-flex items-center gap-1.5 transition-colors hover:text-white"
              >
                <Mail className="h-3.5 w-3.5" />
                <span>hi.coopertian@gmail.com</span>
              </a>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#27272A] pt-3.5 text-[11px] text-[#71717A]">
            <span>
              {t(
                "公开信息不含联系方式与验证答案；归属以线下人工核验为准。",
                "Contact details and verification answers stay private; final handover requires in-person staff review.",
              )}
            </span>
            <span className="font-mono tabular-nums">
              LiyuanFinder · {dataMode === "test" ? "TEST" : "PROD"}
            </span>
          </div>
        </div>
      </footer>

      {/* 移动端登记二选一弹层（让失主与拾取者在 390px 任意页面都能直达） */}
      <AnimatePresence>
        {mobileRegisterSheet && (
          <div className="fixed inset-0 z-50 flex items-end md:hidden" role="dialog" aria-modal="true">
            <m.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setMobileRegisterSheet(false)}
              className="fixed inset-0 bg-[#18181B]/40"
            />
            <m.div
              initial={{ y: "100%" }}
              animate={{ y: 0 }}
              exit={{ y: "100%" }}
              transition={{ duration: 0.22 }}
              className="pb-safe relative z-10 w-full rounded-t-2xl border-t border-[#E6E6E4] bg-white px-4 pt-4 pb-5 shadow-2xl"
            >
              <div className="mb-3 flex items-center justify-between">
                <span className="text-sm font-semibold text-[#18181B]">
                  {t("选择登记类型", "Choose Report Type")}
                </span>
                <button
                  type="button"
                  onClick={() => setMobileRegisterSheet(false)}
                  aria-label={t("关闭", "Close")}
                  className="flex h-9 w-9 items-center justify-center rounded-md text-[#71717A]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="space-y-2.5">
                <Link
                  to="/register/lost"
                  onClick={() => setMobileRegisterSheet(false)}
                  className="flex min-h-[56px] items-center gap-3 rounded-lg bg-[#7A1B33] px-4 py-3 text-white"
                >
                  <Package size={22} weight="duotone" className="shrink-0" />
                  <div>
                    <div className="text-sm font-semibold">{t("我丢了东西（失物登记）", "I Lost Something")}</div>
                    <div className="text-xs text-white/80">
                      {t("发布遗失线索，自动比对相似拾物", "Post lost clues and find matches")}
                    </div>
                  </div>
                </Link>
                <Link
                  to="/register/found"
                  onClick={() => setMobileRegisterSheet(false)}
                  className="flex min-h-[56px] items-center gap-3 rounded-lg border border-[#E6E6E4] bg-white px-4 py-3 text-[#18181B]"
                >
                  <HandHeart size={22} weight="duotone" className="shrink-0 text-[#7A1B33]" />
                  <div>
                    <div className="text-sm font-semibold">{t("我捡到东西（拾物登记）", "I Found Something")}</div>
                    <div className="text-xs text-[#71717A]">
                      {t("录入公开特征、保管位置与验证题", "Log found item, handover desk & quiz")}
                    </div>
                  </div>
                </Link>
              </div>
            </m.div>
          </div>
        )}
      </AnimatePresence>

      {/* 移动端底部导航：带安全区与 >=44px 触区，助手离线时第 5 位给「认领」 */}
      <nav
        aria-label={t("移动底部导航", "Mobile navigation")}
        className="pb-safe fixed bottom-0 left-0 right-0 z-30 grid grid-cols-5 border-t border-[#E6E6E4] bg-white md:hidden"
      >
        <NavLink
          to="/"
          end
          className={({ isActive }) =>
            cn(
              "flex min-h-[52px] flex-col items-center justify-center gap-0.5 text-[11px] transition-colors",
              isActive ? "font-semibold text-[#7A1B33]" : "text-[#71717A]",
            )
          }
        >
          <Home className="h-4 w-4" />
          <span>{t("首页", "Home")}</span>
        </NavLink>

        <NavLink
          to="/items"
          className={({ isActive }) =>
            cn(
              "flex min-h-[52px] flex-col items-center justify-center gap-0.5 text-[11px] transition-colors",
              isActive ? "font-semibold text-[#7A1B33]" : "text-[#71717A]",
            )
          }
        >
          <Search className="h-4 w-4" />
          <span>{t("大厅", "Items")}</span>
        </NavLink>

        <button
          type="button"
          onClick={() => setMobileRegisterSheet(true)}
          aria-expanded={mobileRegisterSheet}
          className={cn(
            "flex min-h-[52px] flex-col items-center justify-center gap-0.5 text-[11px] transition-colors",
            isRegisterActive || mobileRegisterSheet
              ? "font-semibold text-[#7A1B33]"
              : "text-[#71717A]",
          )}
        >
          <PlusCircle className="h-4 w-4" />
          <span>{t("登记", "Report")}</span>
        </button>

        <NavLink
          to="/matching"
          className={({ isActive }) =>
            cn(
              "flex min-h-[52px] flex-col items-center justify-center gap-0.5 text-[11px] transition-colors",
              isActive ? "font-semibold text-[#7A1B33]" : "text-[#71717A]",
            )
          }
        >
          <GitCompareArrows className="h-4 w-4" />
          <span>{t("匹配", "Match")}</span>
        </NavLink>

        {llmConfigured ? (
          <NavLink
            to="/agent"
            className={({ isActive }) =>
              cn(
                "flex min-h-[52px] flex-col items-center justify-center gap-0.5 text-[11px] transition-colors",
                isActive ? "font-semibold text-[#7A1B33]" : "text-[#71717A]",
              )
            }
          >
            <Bot className="h-4 w-4" />
            <span>{t("助手", "AI")}</span>
          </NavLink>
        ) : (
          <NavLink
            to="/claim"
            className={({ isActive }) =>
              cn(
                "flex min-h-[52px] flex-col items-center justify-center gap-0.5 text-[11px] transition-colors",
                isActive ? "font-semibold text-[#7A1B33]" : "text-[#71717A]",
              )
            }
          >
            <ShieldCheck className="h-4 w-4" />
            <span>{t("认领", "Claim")}</span>
          </NavLink>
        )}
      </nav>
    </div>
  );
}
