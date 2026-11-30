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
} from "lucide-react";
import { m } from "motion/react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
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

  const primaryNav = [
    { to: "/", label: t("首页", "Home"), end: true },
    { to: "/items", label: t("物品大厅", "Items") },
    { to: "/register/lost", label: t("失物登记", "Lost") },
    { to: "/register/found", label: t("拾物登记", "Found") },
    { to: "/matching", label: t("智能匹配", "Match") },
    { to: "/claim", label: t("认领中心", "Claim") },
    { to: "/agent", label: t("智能助手", "Assistant") },
  ];

  const secondaryNav = [
    { to: "/analytics", label: t("统计", "Stats") },
    { to: "/experiments", label: t("实验", "Eval") },
  ];

  const footerLinks = [
    { to: "/items", label: t("物品大厅", "Items") },
    { to: "/register/lost", label: t("失物登记", "Report Lost") },
    { to: "/claim", label: t("认领中心", "Claim") },
    { to: "/agent", label: t("智能助手", "Assistant") },
  ];

  return (
    <div className="flex min-h-screen flex-col bg-[#F9F9F8] pb-16 md:pb-0">
      {/* 顶栏：2px 酒红建筑眉线 + 纯白导航 + 语言切换 */}
      <header className="sticky top-0 z-30 border-t-2 border-b border-t-[#7A1B33] border-b-[#E6E6E4] bg-white">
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

            <nav className="hidden h-14 items-center gap-0.5 md:flex">
              {primaryNav.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    cn(
                      "relative flex h-14 items-center whitespace-nowrap px-2 text-[13px] transition-colors lg:px-2.5 lg:text-[13.5px]",
                      isActive
                        ? "font-semibold text-[#7A1B33]"
                        : "text-[#52525B] hover:text-[#18181B]",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      <span>{item.label}</span>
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
              ))}
            </nav>
          </div>

          <div className="flex shrink-0 items-center gap-2.5">
            <div className="hidden items-center gap-3 lg:flex">
              {secondaryNav.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) =>
                    cn(
                      "relative whitespace-nowrap py-1 text-xs transition-colors",
                      isActive
                        ? "font-semibold text-[#7A1B33]"
                        : "text-[#71717A] hover:text-[#18181B]",
                    )
                  }
                >
                  {item.label}
                </NavLink>
              ))}
            </div>

            <button
              type="button"
              onClick={toggleLocale}
              title={t("Switch to English", "切换为中文")}
              className="btn-secondary flex h-7 items-center gap-1 rounded-md px-2 text-xs font-medium"
            >
              <Globe className="h-3.5 w-3.5 text-[#7A1B33]" />
              <span>{locale === "zh" ? "EN" : "中文"}</span>
            </button>

            {accessRequired && (
              <button
                type="button"
                onClick={onLogout}
                className="btn-secondary flex h-7 items-center gap-1 rounded-md px-2 text-xs font-medium"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">{t("退出", "Sign out")}</span>
              </button>
            )}
          </div>
        </div>
      </header>

      {/* 主体：首页全宽色带交替，内页标准 1180px 留白版心 */}
      <main
        className={
          isFullBleed
            ? "flex-1"
            : "mx-auto w-full max-w-[1180px] flex-1 px-4 py-7 md:px-6 md:py-9"
        }
      >
        <PageTransition routeKey={location.pathname}>
          <Outlet />
        </PageTransition>
      </main>

      {/* 精简紧凑的深炭黑页脚：仅保留 4 个直白入口 + GitHub + 联系邮箱 */}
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
                href="mailto:hi.coopertian@gamil.com"
                className="inline-flex items-center gap-1.5 transition-colors hover:text-white"
              >
                <Mail className="h-3.5 w-3.5" />
                <span>hi.coopertian@gamil.com</span>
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

      {/* 移动端底部导航 */}
      <nav className="fixed bottom-0 left-0 right-0 z-30 grid grid-cols-5 border-t border-[#E6E6E4] bg-white md:hidden">
        {[
          { to: "/", label: t("首页", "Home"), icon: Home, end: true },
          { to: "/items", label: t("大厅", "Items"), icon: Search },
          { to: "/register/lost", label: t("登记", "Report"), icon: PlusCircle },
          { to: "/matching", label: t("匹配", "Match"), icon: GitCompareArrows },
          { to: "/agent", label: t("助手", "AI"), icon: Bot },
        ].map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              cn(
                "flex flex-col items-center justify-center gap-0.5 py-2 text-[11px] transition-colors",
                isActive ? "font-semibold text-[#7A1B33]" : "text-[#71717A]",
              )
            }
          >
            <item.icon className="h-4 w-4" />
            {item.label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
