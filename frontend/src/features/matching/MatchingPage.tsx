import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams, Link } from "react-router-dom";
import { ChevronDown, ChevronUp } from "lucide-react";
import { m } from "motion/react";
import { apiRequest, ApiError } from "@/shared/api/client";
import type { BootstrapResponse, ItemsListResponse, PublicItem } from "@/shared/api/types";
import { CategoryPlaceholder } from "@/shared/components/CategoryPlaceholder";
import { SmoothCollapse, SPRING_INDICATOR } from "@/shared/components/MotionPrimitives";
import { useI18n } from "@/shared/i18n";
import { formatEventTime } from "@/shared/lib/format";

interface BreakdownDim {
  similarity: number | null;
  original_weight?: number;
  weighted_contribution?: number;
  reason?: string;
  spatial_distance_m?: number | null;
  spatial_status?: string;
}

interface MatchCandidate {
  item: PublicItem;
  score: number;
  match_level_label?: string;
  effective_weight_percent?: number;
  information_sufficient?: boolean;
  excluded?: boolean;
  exclusion_reason?: string;
  breakdown?: Record<string, BreakdownDim>;
}

interface MatchRunResponse {
  source_item?: PublicItem;
  candidates: MatchCandidate[];
  excluded_count?: number;
  semantic_embedding?: { method?: string };
}

interface SmartQuestioningResponse {
  status: string;
  session_id?: string;
  question?: { text?: string; options?: string[]; dimension?: string };
  next_question?: { text?: string; options?: string[]; dimension?: string } | null;
  rounds_used?: number;
  max_rounds?: number;
  pending_supplements?: Array<{ field: string; value: string }>;
  message?: string;
}

const DIM_LABELS_ZH: Record<string, string> = {
  category: "类别",
  color: "颜色",
  location: "地点空间",
  time: "时间",
  brand: "品牌",
  description: "描述语义",
  image: "图片相似度",
};

const DIM_LABELS_EN: Record<string, string> = {
  category: "Category",
  color: "Color",
  location: "Location & Distance",
  time: "Time",
  brand: "Brand",
  description: "Description Semantics",
  image: "Image Similarity",
};

export function MatchingPage() {
  const { locale, t, itemTitle, itemLocation } = useI18n();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const initialType = searchParams.get("type") === "found" ? "found" : "lost";
  const urlItemId = searchParams.get("itemId") || "";

  const [itemType, setItemType] = useState<"lost" | "found">(initialType);
  const [selectedId, setSelectedId] = useState(urlItemId);
  const [minScore, setMinScore] = useState(45);
  const [topN, setTopN] = useState(5);
  const [weightMode, setWeightMode] = useState<"adaptive" | "fixed">("adaptive");

  const [matchResult, setMatchResult] = useState<MatchRunResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState("");
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const [qState, setQState] = useState<SmartQuestioningResponse | null>(null);
  const [qAnswer, setQAnswer] = useState("");
  const [qBusy, setQBusy] = useState(false);
  const [qNotice, setQNotice] = useState("");

  const { data: bootstrap } = useQuery({
    queryKey: ["bootstrap"],
    queryFn: () => apiRequest<BootstrapResponse>("/api/meta/bootstrap"),
  });

  const { data: openItemsData, isLoading: loadingOptions } = useQuery({
    queryKey: ["match-open-items", itemType],
    queryFn: () =>
      apiRequest<ItemsListResponse>(
        `/api/items?item_type=${itemType}&status=open&page=1&page_size=50`,
      ),
  });

  const openItems = (openItemsData?.results ?? []).map((e) => e.item);
  const dimLabels = locale === "en" ? DIM_LABELS_EN : DIM_LABELS_ZH;

  function itemOptionLabel(item: PublicItem): string {
    return [item.id, itemTitle(item), itemLocation(item.location)].filter(Boolean).join(" · ");
  }

  useEffect(() => {
    if (urlItemId && openItems.some((i) => i.id === urlItemId)) {
      setSelectedId(urlItemId);
    } else if (openItems.length > 0 && !openItems.some((i) => i.id === selectedId)) {
      setSelectedId(openItems[0].id);
    }
  }, [urlItemId, openItems, selectedId]);

  async function executeMatch(targetId = selectedId, targetType = itemType) {
    if (!targetId) return;
    setRunError("");
    setQState(null);
    setQNotice("");
    setRunning(true);
    try {
      const res = await apiRequest<MatchRunResponse>("/api/matching/run", {
        method: "POST",
        body: JSON.stringify({
          item_type: targetType,
          item_id: targetId,
          min_score: minScore,
          top_n: topN,
          weight_mode: weightMode,
        }),
      });
      setMatchResult(res);
      setSearchParams({ type: targetType, itemId: targetId }, { replace: true });
    } catch (err) {
      setRunError(
        err instanceof ApiError
          ? err.message
          : t("匹配失败，请重试。", "Matching failed. Please try again."),
      );
    } finally {
      setRunning(false);
    }
  }

  useEffect(() => {
    if (urlItemId && openItems.some((i) => i.id === urlItemId) && !matchResult && !running) {
      void executeMatch(urlItemId, initialType);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlItemId, openItems.length]);

  async function handleStartQuestioning() {
    if (!selectedId) return;
    setQBusy(true);
    setQNotice("");
    try {
      const res = await apiRequest<SmartQuestioningResponse>("/api/matching/questioning/start", {
        method: "POST",
        body: JSON.stringify({
          item_type: itemType,
          item_id: selectedId,
          min_score: minScore,
          top_n: Math.max(2, topN),
          weight_mode: weightMode,
        }),
      });
      setQState(res);
      if (res.status !== "question_ready") {
        setQNotice(
          res.message ||
            t(
              "当前候选已可区分，无需追问。",
              "Candidates are already distinct; no follow-up questions needed.",
            ),
        );
      }
    } catch (err) {
      setQNotice(
        err instanceof ApiError
          ? err.message
          : t("启动追问失败。", "Failed to start follow-up questioning."),
      );
    } finally {
      setQBusy(false);
    }
  }

  async function handleAnswerQuestioning(answerText: string) {
    if (!qState?.session_id || !answerText.trim()) return;
    setQBusy(true);
    setQNotice("");
    try {
      const res = await apiRequest<SmartQuestioningResponse>("/api/matching/questioning/answer", {
        method: "POST",
        body: JSON.stringify({
          session_id: qState.session_id,
          answer: answerText.trim(),
        }),
      });
      setQState(res);
      setQAnswer("");
      if (res.message) setQNotice(res.message);
    } catch (err) {
      setQNotice(
        err instanceof ApiError
          ? err.message
          : t("提交追问回答失败。", "Failed to submit answer."),
      );
    } finally {
      setQBusy(false);
    }
  }

  async function handleApplySupplements() {
    if (!qState?.session_id) return;
    setQBusy(true);
    try {
      const res = await apiRequest<SmartQuestioningResponse>("/api/matching/questioning/apply", {
        method: "POST",
        body: JSON.stringify({ session_id: qState.session_id }),
      });
      setQNotice(res.message || t("补充信息已写回记录。", "Supplements saved to the record."));
      setQState(null);
      queryClient.invalidateQueries({ queryKey: ["items-hall"] });
      void executeMatch(selectedId, itemType);
    } catch (err) {
      setQNotice(
        err instanceof ApiError
          ? err.message
          : t("写回补充信息失败。", "Failed to save supplements."),
      );
    } finally {
      setQBusy(false);
    }
  }

  const currentQuestion = qState?.question || qState?.next_question || null;
  const embAvailable = bootstrap?.capabilities.embedding.embedding_available;
  const llmReady = bootstrap?.capabilities.llm.configured;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold text-[#18181B]">
            {t("智能匹配", "Smart Matching")}
          </h1>
          <p className="mt-0.5 text-xs text-[#71717A]">
            {t(
              "按物品属性、发生时间与校区位置筛选相似记录，结果仅供人工核对。",
              "Rank candidate matches by item attributes, time, and campus proximity. Results are for manual verification only.",
            )}
          </p>
        </div>

        {/* 克制的单行运行状态指示 */}
        <div className="flex flex-wrap items-center gap-4 text-xs text-[#52525B]">
          <span className="flex items-center gap-1.5">
            <span
              className={`h-2 w-2 rounded-full ${llmReady ? "bg-[#1F6B48]" : "bg-amber-500"}`}
            />
            {llmReady
              ? t(
                  `大模型可用（${bootstrap?.capabilities.llm.model || "DeepSeek"}）`,
                  `LLM Ready (${bootstrap?.capabilities.llm.model || "DeepSeek"})`,
                )
              : t("大模型未配置（确定性规则）", "LLM Unconfigured (Deterministic Rules)")}
          </span>
          <span className="flex items-center gap-1.5">
            <span
              className={`h-2 w-2 rounded-full ${embAvailable ? "bg-[#1F6B48]" : "bg-amber-500"}`}
            />
            {embAvailable
              ? t("本地语义模型可用", "Local Semantic Model Ready")
              : t("描述维度使用字符相似度", "Character-Level Text Similarity")}
          </span>
        </div>
      </div>

      {/* 参数控制台 */}
      <div className="space-y-4 rounded-xl border border-[#E6E6E4] bg-white p-4">
        <div className="inline-flex rounded-lg border border-[#E6E6E4] bg-[#F4F4F5] p-0.5">
          {(
            [
              { key: "lost", label: t("失物找拾物", "Lost → Found") },
              { key: "found", label: t("拾物找失物", "Found → Lost") },
            ] as const
          ).map((tab) => {
            const active = itemType === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => {
                  setItemType(tab.key);
                  setMatchResult(null);
                  setQState(null);
                }}
                className={`relative rounded-md px-3.5 py-1 text-xs transition-colors ${
                  active ? "font-semibold text-[#18181B]" : "text-[#52525B] hover:text-[#18181B]"
                }`}
              >
                {active && (
                  <m.span
                    layoutId="match-dir-pill"
                    transition={SPRING_INDICATOR}
                    className="surface-elevated absolute inset-0 rounded-md bg-white"
                  />
                )}
                <span className="relative z-10">{tab.label}</span>
              </button>
            );
          })}
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
          <label className="space-y-1 text-xs text-[#71717A] md:col-span-5">
            <span>{t("目标物品", "Target Item")}</span>
            <select
              value={selectedId}
              disabled={loadingOptions || openItems.length === 0}
              onChange={(e) => setSelectedId(e.target.value)}
              className="h-9 w-full truncate rounded-lg border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
            >
              {openItems.length === 0 ? (
                <option value="">{t("暂无开放记录", "No open records")}</option>
              ) : (
                openItems.map((item) => (
                  <option key={item.id} value={item.id}>
                    {itemOptionLabel(item)}
                  </option>
                ))
              )}
            </select>
          </label>

          <label className="space-y-1 text-xs text-[#71717A] md:col-span-2">
            <span className="tabular-nums">
              {t(`最低分：${minScore}`, `Min Score: ${minScore}`)}
            </span>
            <input
              type="range"
              min={0}
              max={100}
              step={5}
              value={minScore}
              onChange={(e) => setMinScore(Number(e.target.value))}
              className="mt-2.5 w-full accent-[#7A1B33]"
            />
          </label>

          <label className="space-y-1 text-xs text-[#71717A] md:col-span-2">
            <span className="tabular-nums">{t(`候选数：${topN}`, `Top N: ${topN}`)}</span>
            <input
              type="range"
              min={1}
              max={20}
              value={topN}
              onChange={(e) => setTopN(Number(e.target.value))}
              className="mt-2.5 w-full accent-[#7A1B33]"
            />
          </label>

          <label className="space-y-1 text-xs text-[#71717A] md:col-span-3">
            <span>{t("权重方案", "Weighting")}</span>
            <select
              value={weightMode}
              onChange={(e) => setWeightMode(e.target.value as "adaptive" | "fixed")}
              className="h-9 w-full rounded-lg border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
            >
              <option value="adaptive">
                {t("按类别自适应权重", "Category-Adaptive Weights")}
              </option>
              <option value="fixed">{t("固定基准权重", "Fixed Baseline Weights")}</option>
            </select>
          </label>
        </div>

        <div className="flex flex-wrap gap-2.5">
          <button
            type="button"
            disabled={running || !selectedId}
            onClick={() => void executeMatch()}
            className="btn-primary h-9 rounded-lg px-5 text-sm font-medium disabled:opacity-50"
          >
            {running ? t("计算中...", "Matching...") : t("开始匹配", "Run Match")}
          </button>

          {matchResult && matchResult.candidates.length >= 2 && (
            <button
              type="button"
              disabled={qBusy}
              onClick={handleStartQuestioning}
              className="btn-secondary h-9 rounded-lg px-4 text-sm font-medium text-[#18181B] disabled:opacity-50"
            >
              {t("候选接近，启动补充追问", "Close Candidates · Ask Follow-up")}
            </button>
          )}
        </div>
      </div>

      {runError && (
        <div className="rounded-lg border border-[#E7C2C3] bg-[#FDF2F2] px-4 py-3 text-sm text-[#B83B3E]">
          {runError}
        </div>
      )}

      {/* 补充追问面板 */}
      {(qState || qNotice) && (
        <div className="space-y-3 rounded-xl border border-[#E6C6CF] bg-white p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E6E6E4] pb-2.5">
            <span className="text-sm font-semibold text-[#18181B] tabular-nums">
              {t(
                `补充追问（第 ${qState?.rounds_used ?? 0} / ${qState?.max_rounds ?? 3} 轮）`,
                `Follow-up Questions (Round ${qState?.rounds_used ?? 0} / ${qState?.max_rounds ?? 3})`,
              )}
            </span>
            {qState?.pending_supplements && qState.pending_supplements.length > 0 && (
              <button
                type="button"
                disabled={qBusy}
                onClick={handleApplySupplements}
                className="btn-primary h-8 rounded-lg px-3 text-xs font-medium"
              >
                {t(
                  `确认写回 ${qState.pending_supplements.length} 项补充信息`,
                  `Save ${qState.pending_supplements.length} Supplement(s)`,
                )}
              </button>
            )}
          </div>

          {qNotice && <p className="text-xs text-[#52525B]">{qNotice}</p>}

          {currentQuestion && qState?.status === "question_ready" && (
            <div className="space-y-2.5">
              <p className="text-sm font-medium text-[#18181B]">{currentQuestion.text}</p>
              {currentQuestion.options && currentQuestion.options.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {currentQuestion.options.map((opt) => (
                    <button
                      key={opt}
                      type="button"
                      disabled={qBusy}
                      onClick={() => void handleAnswerQuestioning(opt)}
                      className="rounded-md border border-[#E6E6E4] bg-[#F9F9F8] px-3 py-1 text-xs text-[#18181B] hover:border-[#7A1B33]"
                    >
                      {opt}
                    </button>
                  ))}
                </div>
              )}
              <div className="flex gap-2">
                <input
                  type="text"
                  value={qAnswer}
                  onChange={(e) => setQAnswer(e.target.value)}
                  placeholder={t("输入回答", "Type your answer")}
                  className="h-9 flex-1 rounded-lg border border-[#E6E6E4] bg-white px-3 text-xs outline-none focus:border-[#7A1B33]"
                />
                <button
                  type="button"
                  disabled={qBusy || !qAnswer.trim()}
                  onClick={() => void handleAnswerQuestioning(qAnswer)}
                  className="btn-primary h-9 rounded-lg px-4 text-xs font-medium disabled:opacity-50"
                >
                  {t("提交", "Submit")}
                </button>
                <button
                  type="button"
                  disabled={qBusy}
                  onClick={() => void handleAnswerQuestioning("不确定")}
                  className="h-9 rounded-lg border border-[#E6E6E4] bg-white px-3 text-xs text-[#52525B] hover:border-[#D4D4D8]"
                >
                  {t("不确定", "Not sure")}
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* 匹配结果 */}
      {matchResult && (
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#71717A] tabular-nums">
            <div>
              {t("源记录：", "Source: ")}
              <span className="font-medium text-[#18181B]">
                {matchResult.source_item?.id} · {itemTitle(matchResult.source_item)}
              </span>
            </div>
            <div>
              {t(
                `语义方式：${matchResult.semantic_embedding?.method || "—"} · 排除 ${matchResult.excluded_count ?? 0} 条`,
                `Semantics: ${matchResult.semantic_embedding?.method || "—"} · ${matchResult.excluded_count ?? 0} excluded`,
              )}
            </div>
          </div>

          {matchResult.candidates.length === 0 ? (
            <div className="rounded-xl border border-[#E6E6E4] bg-white p-8 text-center text-sm text-[#71717A]">
              {t(
                `没有达到 ${minScore} 分的候选记录，可适当调低最低分阈值。`,
                `No candidates reached ${minScore} points. Try lowering the minimum score.`,
              )}
            </div>
          ) : (
            <div className="space-y-3">
              {matchResult.candidates.map((cand) => {
                const item = cand.item;
                const loc = item.location || {};
                const expanded = Boolean(expandedIds[item.id]);
                const dist = cand.breakdown?.location?.spatial_distance_m;

                return (
                  <div
                    key={item.id}
                    className="overflow-hidden rounded-xl border border-[#E6E6E4] bg-white"
                  >
                    <div className="flex flex-col gap-4 p-4 sm:flex-row sm:items-center">
                      <div className="h-20 w-24 shrink-0 overflow-hidden rounded-lg bg-[#F4F4F5]">
                        {item.thumb_url ? (
                          <img
                            src={item.thumb_url}
                            alt={item.id}
                            className="h-full w-full object-cover"
                          />
                        ) : (
                          <CategoryPlaceholder
                            category={item.category}
                            subcategory={item.subcategory}
                            size="sm"
                          />
                        )}
                      </div>

                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-semibold text-[#18181B]">
                            {item.id} · {itemTitle(item)}
                          </span>
                          {item.brand && (
                            <span className="rounded border border-[#E6E6E4] bg-[#F9F9F8] px-1.5 py-0.5 text-[11px] text-[#52525B]">
                              {item.brand}
                            </span>
                          )}
                          {typeof dist === "number" && (
                            <span className="rounded border border-[#E6C6CF] bg-[#FBF4F6] px-1.5 py-0.5 text-[11px] text-[#7A1B33] tabular-nums">
                              {t(`估算距离 ${Math.round(dist)}m`, `~${Math.round(dist)}m apart`)}
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-[#52525B]">
                          {item.description || t("无补充描述", "No additional notes")}
                        </p>
                        <div className="text-xs text-[#71717A] tabular-nums">
                          {itemLocation(loc)} · {formatEventTime(item.event_time)}
                        </div>
                      </div>

                      <div className="flex shrink-0 items-center justify-between gap-4 sm:flex-col sm:items-end sm:gap-2">
                        <div className="text-right tabular-nums">
                          <span className="text-xl font-semibold text-[#18181B]">
                            {cand.score.toFixed(1)}
                          </span>
                          <span className="ml-1 text-xs text-[#71717A]">
                            {t(
                              `分 · ${cand.match_level_label || "候选"}`,
                              `pts · ${cand.match_level_label || "Candidate"}`,
                            )}
                          </span>
                        </div>

                        <div className="flex items-center gap-2">
                          {item.type === "found" && item.status === "open" && (
                            <Link
                              to={`/claim?itemId=${encodeURIComponent(item.id)}`}
                              className="btn-primary rounded-lg px-3 py-1.5 text-xs font-medium"
                            >
                              {t("申请认领", "Claim")}
                            </Link>
                          )}
                          <button
                            type="button"
                            aria-expanded={expanded}
                            onClick={() =>
                              setExpandedIds((prev) => ({ ...prev, [item.id]: !prev[item.id] }))
                            }
                            className="btn-secondary flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs"
                          >
                            {t("评分拆解", "Breakdown")}
                            {expanded ? (
                              <ChevronUp className="h-3.5 w-3.5" />
                            ) : (
                              <ChevronDown className="h-3.5 w-3.5" />
                            )}
                          </button>
                        </div>
                      </div>
                    </div>

                    <SmoothCollapse open={expanded && Boolean(cand.breakdown)}>
                      {cand.breakdown && (
                        <div className="border-t border-[#E6E6E4] bg-[#F9F9F8] px-4 py-3.5">
                          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                            {Object.entries(cand.breakdown).map(([dim, info]) => {
                              const pct =
                                typeof info.similarity === "number"
                                  ? Math.round(info.similarity * 100)
                                  : null;
                              return (
                                <div key={dim} className="space-y-1 text-xs tabular-nums">
                                  <div className="flex items-center justify-between">
                                    <span className="font-medium text-[#18181B]">
                                      {dimLabels[dim] || dim}
                                      <span className="ml-1.5 font-normal text-[#71717A]">
                                        {t(
                                          `权重 ${Math.round((info.original_weight || 0) * 100)}%`,
                                          `Weight ${Math.round((info.original_weight || 0) * 100)}%`,
                                        )}
                                      </span>
                                    </span>
                                    <span className="font-medium text-[#7A1B33]">
                                      {pct === null ? t("未参与", "N/A") : `${pct}%`}
                                    </span>
                                  </div>
                                  <div className="h-1.5 w-full overflow-hidden rounded-sm bg-[#E6E6E4]">
                                    <div
                                      className="h-full bg-[#7A1B33] transition-[width] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)]"
                                      style={{ width: expanded ? `${pct ?? 0}%` : "0%" }}
                                    />
                                  </div>
                                  {info.reason && (
                                    <p className="text-[11px] text-[#71717A]">{info.reason}</p>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                          <div className="mt-3 flex flex-wrap gap-4 border-t border-[#E6E6E4] pt-2 text-[11px] text-[#71717A] tabular-nums">
                            <span>
                              {t(
                                `有效权重：${Math.round(cand.effective_weight_percent ?? 0)}%`,
                                `Effective Weight: ${Math.round(cand.effective_weight_percent ?? 0)}%`,
                              )}
                            </span>
                            <span>
                              {t("信息充分度：", "Info Sufficiency: ")}
                              {cand.information_sufficient
                                ? t("充足", "Sufficient")
                                : t("偏低", "Low")}
                            </span>
                          </div>
                        </div>
                      )}
                    </SmoothCollapse>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
