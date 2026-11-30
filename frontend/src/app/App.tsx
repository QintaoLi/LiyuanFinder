import { lazy, Suspense } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes, Navigate } from "react-router-dom";
import { domMax, LazyMotion, MotionConfig } from "motion/react";
import { apiRequest } from "@/shared/api/client";
import type { AuthStatusResponse, BootstrapResponse } from "@/shared/api/types";
import { AccessGate } from "@/features/auth/AccessGate";
import { Layout } from "@/app/Layout";
import { HomePage } from "@/features/home/HomePage";
import { ItemsHallPage } from "@/features/items/ItemsHallPage";
import { RegisterPage } from "@/features/register/RegisterPage";
import { ClaimCenterPage } from "@/features/claim/ClaimCenterPage";
import { AgentPage } from "@/features/agent/AgentPage";
import { MatchingPage } from "@/features/matching/MatchingPage";
import { useI18n } from "@/shared/i18n";

// 路由级懒加载：ECharts 仅在进入数据分析或算法实验页时按需加载，保持首屏极速
const AnalyticsPage = lazy(() => import("@/features/analytics/AnalyticsPage"));
const ExperimentsPage = lazy(() => import("@/features/analytics/ExperimentsPage"));

function PageFallback() {
  const { t } = useI18n();
  return (
    <div className="py-16 text-center text-sm text-[#71717A]">
      {t("正在加载页面组件...", "Loading page...")}
    </div>
  );
}

export function App() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const { data: auth, isLoading } = useQuery({
    queryKey: ["auth-status"],
    queryFn: () => apiRequest<AuthStatusResponse>("/api/auth/status"),
    retry: false,
  });

  useQuery({
    queryKey: ["bootstrap"],
    queryFn: () => apiRequest<BootstrapResponse>("/api/meta/bootstrap"),
    enabled: Boolean(auth?.authenticated),
  });

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F9F9F8] text-sm text-[#71717A]">
        {t("正在连接荔园寻物通...", "Connecting to LiyuanFinder...")}
      </div>
    );
  }

  if (auth && !auth.authenticated) {
    return (
      <LazyMotion features={domMax}>
        <MotionConfig reducedMotion="user">
          <AccessGate
            onSuccess={() => {
              queryClient.invalidateQueries({ queryKey: ["auth-status"] });
            }}
          />
        </MotionConfig>
      </LazyMotion>
    );
  }

  async function handleLogout() {
    await apiRequest("/api/auth/logout", { method: "POST" });
    queryClient.clear();
    queryClient.invalidateQueries({ queryKey: ["auth-status"] });
  }

  return (
    <LazyMotion features={domMax}>
      <MotionConfig reducedMotion="user">
        <BrowserRouter>
          <Routes>
            <Route
              element={
                <Layout
                  dataMode={auth?.data_mode ?? "formal"}
                  accessRequired={Boolean(auth?.access_required)}
                  onLogout={handleLogout}
                />
              }
            >
              <Route index element={<HomePage />} />
              <Route path="/agent" element={<AgentPage />} />
              <Route path="/items" element={<ItemsHallPage />} />
              <Route path="/register/lost" element={<RegisterPage kind="lost" />} />
              <Route path="/register/found" element={<RegisterPage kind="found" />} />
              <Route path="/matching" element={<MatchingPage />} />
              <Route path="/claim" element={<ClaimCenterPage />} />
              <Route
                path="/analytics"
                element={
                  <Suspense fallback={<PageFallback />}>
                    <AnalyticsPage />
                  </Suspense>
                }
              />
              <Route
                path="/experiments"
                element={
                  <Suspense fallback={<PageFallback />}>
                    <ExperimentsPage />
                  </Suspense>
                }
              />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </MotionConfig>
    </LazyMotion>
  );
}
