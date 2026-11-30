import { useEffect, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { MapPin, Clock, Info } from "lucide-react";
import { ClipboardText } from "@phosphor-icons/react";
import { apiRequest, ApiError } from "@/shared/api/client";
import type { ItemsListResponse, PublicItem } from "@/shared/api/types";
import { CategoryPlaceholder } from "@/shared/components/CategoryPlaceholder";
import { useI18n } from "@/shared/i18n";
import { formatEventTime } from "@/shared/lib/format";

interface ClaimQuestionsResponse {
  found_item_id: string;
  status: string;
  questions: string[];
  attempts_used: number;
  attempt_limit: number;
  manual_review_only: boolean;
  handover_location: string;
}

interface ClaimRecord {
  id: string;
  found_item_id: string;
  lost_item_id?: string;
  status: string;
  review_required?: boolean;
  created_at?: string;
}

interface SubmitClaimResponse {
  status: string;
  claim: ClaimRecord;
  handover_location?: string;
  message?: string;
}

export function ClaimCenterPage() {
  const queryClient = useQueryClient();
  const { t, statusLabel, itemTitle, itemLocation } = useI18n();
  const [searchParams, setSearchParams] = useSearchParams();

  const { data: openFoundData, isLoading: loadingItems } = useQuery({
    queryKey: ["claim-open-found"],
    queryFn: () =>
      apiRequest<ItemsListResponse>("/api/items?item_type=found&status=open&page=1&page_size=50"),
  });

  const openFoundItems = (openFoundData?.results ?? []).map((e) => e.item);
  const urlItemId = searchParams.get("itemId") || "";
  const [selectedId, setSelectedId] = useState(urlItemId);

  useEffect(() => {
    if (urlItemId && openFoundItems.some((i) => i.id === urlItemId)) {
      setSelectedId(urlItemId);
    } else if (!selectedId && openFoundItems.length > 0) {
      setSelectedId(openFoundItems[0].id);
    }
  }, [urlItemId, openFoundItems, selectedId]);

  const selectedItem = openFoundItems.find((i) => i.id === selectedId) || null;

  const {
    data: qData,
    isLoading: loadingQuestions,
    isError: qIsError,
    error: qError,
  } = useQuery({
    queryKey: ["claim-questions", selectedId],
    queryFn: () =>
      apiRequest<ClaimQuestionsResponse>(`/api/claims/questions/${encodeURIComponent(selectedId)}`),
    enabled: Boolean(selectedId),
    retry: false,
  });

  const { data: myClaimsData } = useQuery({
    queryKey: ["my-claims"],
    queryFn: () => apiRequest<{ claims: ClaimRecord[] }>("/api/claims/mine"),
  });

  const [answers, setAnswers] = useState<string[]>([]);
  const [claimantAlias, setClaimantAlias] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [successInfo, setSuccessInfo] = useState("");

  useEffect(() => {
    setAnswers((qData?.questions ?? []).map(() => ""));
    setSubmitError("");
  }, [selectedId, qData?.questions?.length]);

  function handleSelectChange(nextId: string) {
    setSelectedId(nextId);
    setSuccessInfo("");
    setSubmitError("");
    setSearchParams({ itemId: nextId }, { replace: true });
  }

  function itemOptionLabel(item: PublicItem): string {
    return [item.id, itemTitle(item), itemLocation(item.location)].filter(Boolean).join(" · ");
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!selectedId || !qData) return;
    setSubmitError("");
    setSuccessInfo("");

    if (!qData.manual_review_only && answers.some((a) => !a.trim())) {
      setSubmitError(t("请完整回答全部验证问题。", "Please answer all verification questions."));
      return;
    }

    setSubmitting(true);
    try {
      const res = await apiRequest<SubmitClaimResponse>("/api/claims", {
        method: "POST",
        body: JSON.stringify({
          found_item_id: selectedId,
          claimant_alias: claimantAlias.trim() || "线下认领人",
          manual_review_requested: qData.manual_review_only,
          answers: qData.manual_review_only ? [] : answers,
        }),
      });
      setSuccessInfo(
        t(
          `申请已提交（编号 ${res.claim?.id || "—"}），状态为待人工审核。${
            res.handover_location ? `线下核验地点：${res.handover_location}` : ""
          }`,
          `Claim submitted (ID: ${res.claim?.id || "—"}), pending staff review.${
            res.handover_location ? ` Handover desk: ${res.handover_location}` : ""
          }`,
        ),
      );
      setAnswers((qData.questions ?? []).map(() => ""));
      queryClient.invalidateQueries({ queryKey: ["my-claims"] });
      queryClient.invalidateQueries({ queryKey: ["claim-questions", selectedId] });
    } catch (err) {
      setSubmitError(
        err instanceof ApiError ? err.message : t("提交认领申请失败，请稍后重试。", "Failed to submit claim."),
      );
    } finally {
      setSubmitting(false);
    }
  }

  const remainingAttempts = qData ? Math.max(0, qData.attempt_limit - qData.attempts_used) : 5;

  return (
    <div className="mx-auto max-w-4xl space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-[-0.02em] text-[#18181B]">
          {t("认领中心", "Claim Center")}
        </h1>
        <p className="mt-0.5 text-xs text-[#71717A]">
          {t(
            "核对拾物信息并提交认领验证；无论匹配结果如何，最终归属均由工作人员线下核验。",
            "Verify item details and submit a claim. Final ownership is always confirmed in person by staff.",
          )}
        </p>
      </div>

      <div className="flex items-center gap-2 rounded-md border border-[#E6E6E4] bg-white px-3.5 py-2.5 text-xs text-[#52525B]">
        <Info className="h-3.5 w-3.5 shrink-0 text-[#71717A]" />
        <span>
          {t(
            "验证答案仅在服务端受限库比对，不回显、不写入公开记录，也不经过大模型。",
            "Answers are checked strictly server-side, never displayed publicly or sent to LLMs.",
          )}
        </span>
      </div>

      {loadingItems ? (
        <div className="skeleton-shimmer h-40 rounded-lg border border-[#E6E6E4]" />
      ) : openFoundItems.length === 0 ? (
        <div className="rounded-lg border border-[#E6E6E4] bg-white p-10 text-center text-sm text-[#71717A]">
          {t("当前没有可认领的开放拾物记录。", "No open found items available to claim.")}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-5">
          <div className="rounded-lg border border-[#E6E6E4] bg-white p-4 lg:col-span-2">
            <label className="block text-xs font-medium text-[#52525B]">
              {t("选择拾物", "Select Found Item")}
            </label>
            <select
              value={selectedId}
              onChange={(e) => handleSelectChange(e.target.value)}
              className="mt-1.5 h-9 w-full truncate rounded-md border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
            >
              {openFoundItems.map((item) => (
                <option key={item.id} value={item.id}>
                  {itemOptionLabel(item)}
                </option>
              ))}
            </select>

            {selectedItem && (
              <div className="mt-4 overflow-hidden rounded-md border border-[#E6E6E4]">
                <div className="h-36 bg-[#F4F4F5]">
                  {selectedItem.thumb_url ? (
                    <img
                      src={selectedItem.thumb_url}
                      alt={selectedItem.id}
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <CategoryPlaceholder
                      category={selectedItem.category}
                      subcategory={selectedItem.subcategory}
                      size="lg"
                    />
                  )}
                </div>
                <div className="space-y-1.5 bg-[#FAFAFA] p-3.5 text-xs text-[#52525B]">
                  <div className="text-sm font-semibold text-[#18181B]">
                    {itemTitle(selectedItem)}
                  </div>
                  {selectedItem.description && (
                    <p className="leading-5 text-[#52525B]">{selectedItem.description}</p>
                  )}
                  <div className="flex items-center gap-1.5 pt-1 text-[#71717A]">
                    <MapPin className="h-3.5 w-3.5" />
                    <span>{itemLocation(selectedItem.location)}</span>
                  </div>
                  <div className="flex items-center gap-1.5 text-[#71717A] tabular-nums">
                    <Clock className="h-3.5 w-3.5" />
                    <span>
                      {t("拾到", "Found")} {formatEventTime(selectedItem.event_time)}
                    </span>
                  </div>
                </div>
              </div>
            )}
          </div>

          <div className="rounded-lg border border-[#E6E6E4] bg-white p-5 lg:col-span-3">
            <div className="flex items-center justify-between border-b border-[#E6E6E4] pb-3">
              <h2 className="text-sm font-semibold text-[#18181B]">
                {t("认领验证", "Verification")}
              </h2>
              {qData && (
                <span className="text-xs text-[#71717A] tabular-nums">
                  {t(`24 小时内剩余次数：${remainingAttempts}`, `Attempts left (24h): ${remainingAttempts}`)}
                </span>
              )}
            </div>

            {loadingQuestions ? (
              <div className="mt-5 text-sm text-[#71717A]">
                {t("正在加载验证信息...", "Loading verification details...")}
              </div>
            ) : qIsError ? (
              <div className="mt-4 rounded-md border border-[#F2C6C2] bg-[#FEF3F2] p-3.5 text-xs text-[#B42318]">
                {(qError as Error)?.message || t("无法获取验证信息。", "Unable to load questions.")}
              </div>
            ) : qData ? (
              <form onSubmit={handleSubmit} className="mt-4 space-y-4">
                {qData.manual_review_only ? (
                  <div className="rounded-md border border-[#E6E6E4] bg-[#FAFAFA] p-3.5 text-xs leading-5 text-[#52525B]">
                    {t(
                      "该拾物未设置线上验证问题，可直接提交人工核验申请。",
                      "No online verification question is set for this item. Submit a request for in-person staff verification.",
                    )}
                    <div className="mt-1 font-medium text-[#18181B]">
                      {t("线下核验地点：", "Handover Desk: ")}
                      {qData.handover_location || t("由工作人员确认", "Confirmed by staff")}
                    </div>
                  </div>
                ) : (
                  qData.questions.map((question, idx) => (
                    <div key={idx} className="space-y-1.5">
                      <label className="block text-sm font-medium text-[#18181B]">
                        {t(`问题 ${idx + 1}：`, `Question ${idx + 1}: `)}
                        {question}
                      </label>
                      <input
                        type="text"
                        value={answers[idx] || ""}
                        onChange={(e) => {
                          const next = [...answers];
                          next[idx] = e.target.value;
                          setAnswers(next);
                        }}
                        placeholder={t("请输入对应特征答案", "Enter your answer")}
                        className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-3 text-sm outline-none focus:border-[#7A1B33]"
                      />
                    </div>
                  ))
                )}

                <div className="space-y-1.5">
                  <label className="block text-sm font-medium text-[#18181B]">
                    {t("认领人称呼", "Your Name / Alias")}
                  </label>
                  <input
                    type="text"
                    value={claimantAlias}
                    onChange={(e) => setClaimantAlias(e.target.value)}
                    placeholder={t("如：赵同学", "e.g. Alex")}
                    className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-3 text-sm outline-none focus:border-[#7A1B33]"
                  />
                </div>

                {submitError && (
                  <div className="rounded-md border border-[#F2C6C2] bg-[#FEF3F2] px-3.5 py-2.5 text-xs text-[#B42318]">
                    {submitError}
                  </div>
                )}

                {successInfo && (
                  <div className="rounded-md border border-[#CBE4D6] bg-[#EDF5F0] px-3.5 py-2.5 text-xs text-[#266A4A]">
                    {successInfo}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={submitting || remainingAttempts <= 0}
                  className="btn-primary h-9 w-full rounded-md text-sm font-medium disabled:opacity-50"
                >
                  {submitting
                    ? t("提交中...", "Submitting...")
                    : qData.manual_review_only
                      ? t("提交人工核验申请", "Request Staff Verification")
                      : t("提交认领申请", "Submit Claim")}
                </button>
              </form>
            ) : null}
          </div>
        </div>
      )}

      <section className="rounded-lg border border-[#E6E6E4] bg-white p-5">
        <h2 className="text-sm font-semibold text-[#18181B]">
          {t("我的认领申请（当前会话）", "My Claims (Current Session)")}
        </h2>
        {myClaimsData?.claims.length ? (
          <div className="mt-3 divide-y divide-[#E6E6E4]">
            {myClaimsData.claims.map((claim) => (
              <div
                key={claim.id}
                className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm tabular-nums"
              >
                <div className="text-[#18181B]">
                  <span className="font-mono font-medium">{claim.id}</span>
                  <span className="mx-2 text-[#E6E6E4]">|</span>
                  <span className="text-[#52525B]">
                    {t("拾物", "Item")} {claim.found_item_id}
                  </span>
                </div>
                <div className="flex items-center gap-3 text-xs">
                  <span className="rounded border border-[#E6E6E4] bg-[#FAFAFA] px-2 py-0.5 text-[#52525B]">
                    {statusLabel(claim.status)}
                  </span>
                  <span className="text-[#71717A]">{formatEventTime(claim.created_at)}</span>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="mt-3 flex flex-col items-center py-5 text-center">
            <div className="mb-2.5 flex h-11 w-11 items-center justify-center rounded-lg bg-[#F4F4F5]">
              <ClipboardText size={24} weight="duotone" className="text-[#7A1B33]/80" />
            </div>
            <p className="text-xs text-[#71717A]">
              {t(
                "当前浏览器会话尚未提交认领申请。出于隐私保护，仅展示本会话内提交的记录。",
                "No claims submitted in this browser session yet. Only your own session claims are visible.",
              )}
            </p>
          </div>
        )}
      </section>
    </div>
  );
}
