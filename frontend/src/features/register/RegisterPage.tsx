import { useState, type ChangeEvent, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload, X, ChevronDown, ChevronUp } from "lucide-react";
import { CheckCircle } from "@phosphor-icons/react";
import { Link } from "react-router-dom";
import { apiRequest, ApiError } from "@/shared/api/client";
import type { BootstrapResponse, PublicItem } from "@/shared/api/types";
import { useI18n } from "@/shared/i18n";
import { formatEventTime } from "@/shared/lib/format";

interface RegisterResponse {
  status: "registered" | "needs_more_info" | "duplicate_suspected";
  item?: PublicItem;
  questions?: string[];
  message?: string;
  duplicate_check?: {
    level?: string;
    top_score?: number;
    candidate_ids?: string[];
    candidates?: Array<{ item_id: string; score: number }>;
  };
}

interface UploadResponse {
  image_path: string;
  url: string;
  thumb_url: string;
}

function validateVerificationPair(
  question: string,
  answer: string,
  publicText: string,
  isEn: boolean,
): string[] {
  const q = question.trim();
  const a = answer.trim();
  const problems: string[] = [];
  if (!q && !a) return problems;
  if (!q || !a) {
    problems.push(
      isEn
        ? "Please fill in both question and answer, or leave both blank."
        : "验证问题与答案需同时填写，或同时留空。",
    );
    return problems;
  }
  const qNorm = q.toLowerCase();
  const aNorm = a.toLowerCase();
  if (
    ["是不是", "是否", "有没有", "有无"].some((m) => qNorm.includes(m)) ||
    q.replace(/[？?]+$/, "").endsWith("吗")
  ) {
    problems.push(
      isEn
        ? "Avoid yes/no questions; ask for a specific private detail."
        : "问题不能是“是/否”类问法，请询问具体且未公开的细节。",
    );
  }
  if (["是", "否", "有", "没有", "无", "对", "错", "yes", "no"].includes(aNorm)) {
    problems.push(
      isEn ? "Answer cannot be simply Yes/No." : "答案不能仅为“是/否/有/没有”。",
    );
  }
  if (aNorm.length >= 2 && publicText.toLowerCase().includes(aNorm)) {
    problems.push(
      isEn
        ? "The answer already appears in the public description."
        : "答案已出现在上方公开描述中，请更换未公开特征。",
    );
  }
  return problems;
}

export function RegisterPage({ kind }: { kind: "lost" | "found" }) {
  const queryClient = useQueryClient();
  const { locale, t, campusLabel, categoryLabel } = useI18n();
  const isEn = locale === "en";
  const isLost = kind === "lost";
  const label = isLost ? t("失物", "Lost Item") : t("拾物", "Found Item");

  const { data: bootstrap } = useQuery({
    queryKey: ["bootstrap"],
    queryFn: () => apiRequest<BootstrapResponse>("/api/meta/bootstrap"),
  });

  const [text, setText] = useState("");
  const [contactAlias, setContactAlias] = useState("");
  const [showStructured, setShowStructured] = useState(false);
  const [campus, setCampus] = useState("");
  const [category, setCategory] = useState("");
  const [place, setPlace] = useState("");
  const [eventTime, setEventTime] = useState("");

  const [verifyQuestion, setVerifyQuestion] = useState("");
  const [verifyAnswer, setVerifyAnswer] = useState("");

  const [uploadedImage, setUploadedImage] = useState<UploadResponse | null>(null);
  const [uploading, setUploading] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [errorMsg, setErrorMsg] = useState("");
  const [followUpQuestions, setFollowUpQuestions] = useState<string[]>([]);
  const [duplicateState, setDuplicateState] = useState<RegisterResponse["duplicate_check"] | null>(
    null,
  );
  const [registeredItem, setRegisteredItem] = useState<PublicItem | null>(null);

  const verifyProblems = !isLost
    ? validateVerificationPair(verifyQuestion, verifyAnswer, text, isEn)
    : [];

  async function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setErrorMsg("");
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await apiRequest<UploadResponse>("/api/media/upload", {
        method: "POST",
        body: form,
      });
      setUploadedImage(res);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : t("图片上传失败，请重试。", "Image upload failed."),
      );
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  }

  async function submitRegistration(duplicateAcknowledged = false) {
    setErrorMsg("");
    setFollowUpQuestions([]);
    if (!text.trim()) {
      setErrorMsg(
        t(
          "请填写物品文字描述（包含物品类型、颜色、地点与时间）。",
          "Please describe the item, including type, color, location, and time.",
        ),
      );
      return;
    }
    if (!isLost && verifyProblems.length > 0) {
      setErrorMsg(verifyProblems.join(" "));
      return;
    }

    setSubmitting(true);
    try {
      const body: Record<string, unknown> = {
        text: text.trim(),
        contact_alias: contactAlias.trim(),
        image_path: uploadedImage?.image_path || "",
        duplicate_acknowledged: duplicateAcknowledged,
      };
      if (campus) body.campus = campus;
      if (category) body.category = category;
      if (place.trim()) body.place = place.trim();
      if (eventTime) body.event_time = `${eventTime}:00+08:00`;
      if (!isLost && verifyQuestion.trim() && verifyAnswer.trim()) {
        body.verification_features = [
          { question: verifyQuestion.trim(), answer: verifyAnswer.trim() },
        ];
      }

      const res = await apiRequest<RegisterResponse>(`/api/items/${kind}`, {
        method: "POST",
        body: JSON.stringify(body),
      });

      if (res.status === "needs_more_info") {
        setFollowUpQuestions(
          res.questions || [
            t("请补充更完整的物品类别、地点与时间信息。", "Please add category, location, and time."),
          ],
        );
        setDuplicateState(null);
      } else if (res.status === "duplicate_suspected") {
        setDuplicateState(res.duplicate_check || {});
      } else if (res.status === "registered" && res.item) {
        setRegisteredItem(res.item);
        setDuplicateState(null);
        setFollowUpQuestions([]);
        queryClient.invalidateQueries({ queryKey: ["items-summary"] });
        queryClient.invalidateQueries({ queryKey: ["home-feed"] });
        queryClient.invalidateQueries({ queryKey: ["items-hall"] });
      }
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : t("提交失败，请稍后重试。", "Submission failed."),
      );
    } finally {
      setSubmitting(false);
    }
  }

  function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    void submitRegistration(false);
  }

  function resetForm() {
    setText("");
    setContactAlias("");
    setCampus("");
    setCategory("");
    setPlace("");
    setEventTime("");
    setVerifyQuestion("");
    setVerifyAnswer("");
    setUploadedImage(null);
    setRegisteredItem(null);
    setDuplicateState(null);
    setFollowUpQuestions([]);
    setErrorMsg("");
  }

  if (registeredItem) {
    const loc = registeredItem.location || {};
    return (
      <div className="mx-auto max-w-2xl">
        <div className="rounded-lg border border-[#E6E6E4] bg-white p-6">
          <div className="flex items-center justify-between border-b border-[#E6E6E4] pb-4">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#EDF5F0]">
                <CheckCircle size={24} weight="duotone" className="text-[#266A4A]" />
              </div>
              <div>
                <h1 className="text-base font-semibold text-[#18181B]">
                  {t(`${label}登记回执`, `${label} Receipt`)}
                </h1>
                <p className="mt-0.5 text-xs text-[#71717A]">
                  {t("记录已写入数据库", "Record saved successfully")}
                </p>
              </div>
            </div>
            <span className="rounded border border-[#E6C7CF] bg-[#F9F0F2] px-2.5 py-1 font-mono text-xs font-semibold text-[#7A1B33] tabular-nums">
              {registeredItem.id}
            </span>
          </div>

          <dl className="mt-4 grid grid-cols-1 gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-xs text-[#71717A]">{t("物品分类", "Category")}</dt>
              <dd className="mt-0.5 font-medium text-[#18181B]">
                {categoryLabel(registeredItem.category) || "—"} / {registeredItem.subcategory || "—"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-[#71717A]">{t("颜色与品牌", "Color & Brand")}</dt>
              <dd className="mt-0.5 font-medium text-[#18181B]">
                {[registeredItem.color, registeredItem.brand].filter(Boolean).join(" · ") || "—"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-[#71717A]">{t("校区与地点", "Location")}</dt>
              <dd className="mt-0.5 font-medium text-[#18181B]">
                {[campusLabel(loc.campus), loc.place, loc.floor].filter(Boolean).join(" ") || "—"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-[#71717A]">{t("发生时间", "Event Time")}</dt>
              <dd className="mt-0.5 font-mono font-medium text-[#18181B] tabular-nums">
                {formatEventTime(registeredItem.event_time)}
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-xs text-[#71717A]">{t("公开描述", "Description")}</dt>
              <dd className="mt-0.5 text-[#18181B]">{registeredItem.description || "—"}</dd>
            </div>
          </dl>

          <div className="mt-6 flex flex-wrap gap-2.5 border-t border-[#E6E6E4] pt-4">
            <Link
              to={`/matching?type=${kind}&itemId=${encodeURIComponent(registeredItem.id)}`}
              className="btn-primary rounded-md px-4 py-2 text-xs font-medium"
            >
              {t("立即查找匹配", "Find Matches Now")}
            </Link>
            <Link
              to="/items"
              className="btn-secondary rounded-md px-4 py-2 text-xs font-medium"
            >
              {t("返回物品大厅", "Back to Items")}
            </Link>
            <button
              type="button"
              onClick={resetForm}
              className="rounded-md px-3 py-2 text-xs text-[#71717A] hover:text-[#18181B]"
            >
              {t("继续登记", "Register Another")}
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-[-0.02em] text-[#18181B]">
          {isLost ? t("失物登记", "Report Lost Item") : t("拾物登记", "Report Found Item")}
        </h1>
        <p className="mt-0.5 text-xs text-[#71717A]">
          {isLost
            ? t(
                "填写遗失物品的公开特征，提交后可直接检索相似拾物。",
                "Describe the lost item to register it and immediately search for matching found reports.",
              )
            : t(
                "填写拾取物品的公开特征与保管位置；可设置不公开的认领验证问题。",
                "Log the found item and handover location; optionally add a private verification question.",
              )}
        </p>
      </div>

      <form
        onSubmit={handleFormSubmit}
        className="divide-y divide-[#E6E6E4] rounded-lg border border-[#E6E6E4] bg-white"
      >
        <div className="space-y-3 p-5">
          <label className="block text-sm font-medium text-[#18181B]">
            {t("物品描述", "Item Description")} <span className="text-[#B42318]">*</span>
          </label>
          <textarea
            rows={4}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={
              isLost
                ? t(
                    "例：2026年11月26日14:30在粤海校区图书馆丢失一部黑色iPhone手机，带透明保护壳。",
                    "e.g. Lost a black iPhone with clear case at Yuehai Library around 14:30 on Nov 26.",
                  )
                : t(
                    "例：2026年11月27日15:10在粤海校区图书馆拾到一副白色无线耳机，含充电盒，当前存放在图书馆服务台。",
                    "e.g. Found white wireless earphones at Yuehai Library at 15:10; handed to the library desk.",
                  )
            }
            className="w-full rounded-md border border-[#E6E6E4] bg-white p-3 text-sm text-[#18181B] outline-none transition-colors focus:border-[#7A1B33]"
          />
          <p className="text-xs text-[#71717A]">
            {t(
              "建议包含物品类别、颜色、品牌、具体地点与时间；隐藏核验细节请勿写入公开描述。",
              "Include category, color, brand, location, and time. Keep private verification details out of public text.",
            )}
          </p>

          <div>
            <button
              type="button"
              onClick={() => setShowStructured((v) => !v)}
              className="inline-flex items-center gap-1 text-xs font-medium text-[#7A1B33] hover:underline"
            >
              <span>{t("补充结构化字段（可选）", "Structured fields (optional)")}</span>
              {showStructured ? (
                <ChevronUp className="h-3.5 w-3.5" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" />
              )}
            </button>

            {showStructured && (
              <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="space-y-1 text-xs text-[#71717A]">
                  <span>{t("校区", "Campus")}</span>
                  <select
                    value={campus}
                    onChange={(e) => setCampus(e.target.value)}
                    className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
                  >
                    <option value="">{t("自动识别", "Auto-detect")}</option>
                    {(bootstrap?.campuses ?? []).map((c) => (
                      <option key={c} value={c}>
                        {campusLabel(c)}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="space-y-1 text-xs text-[#71717A]">
                  <span>{t("类别", "Category")}</span>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
                  >
                    <option value="">{t("自动识别", "Auto-detect")}</option>
                    {(bootstrap?.categories ?? []).map((c) => (
                      <option key={c} value={c}>
                        {categoryLabel(c)}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="space-y-1 text-xs text-[#71717A]">
                  <span>{t("建筑 / 地点", "Building / Spot")}</span>
                  <input
                    type="text"
                    value={place}
                    onChange={(e) => setPlace(e.target.value)}
                    placeholder={t("如：汇典楼 / 图书馆 / 致知楼", "e.g. Huidian Bldg / Library")}
                    className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
                  />
                </label>

                <label className="space-y-1 text-xs text-[#71717A]">
                  <span>{t("发生时间", "Time")}</span>
                  <input
                    type="datetime-local"
                    value={eventTime}
                    onChange={(e) => setEventTime(e.target.value)}
                    className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-2.5 text-sm text-[#18181B]"
                  />
                </label>
              </div>
            )}
          </div>
        </div>

        <div className="space-y-4 p-5">
          <div className="space-y-1.5">
            <label className="block text-sm font-medium text-[#18181B]">
              {t(
                "实物照片（可选，JPG / PNG / WebP，10MB 以内）",
                "Item Photo (Optional, JPG/PNG/WebP ≤ 10MB)",
              )}
            </label>
            {uploadedImage ? (
              <div className="flex items-center gap-3 rounded-md border border-[#E6E6E4] bg-[#FAFAFA] p-2.5">
                <img
                  src={uploadedImage.thumb_url}
                  alt={t("上传预览", "Upload preview")}
                  className="h-14 w-16 rounded object-cover"
                />
                <div className="min-w-0 flex-1 text-xs">
                  <div className="font-medium text-[#18181B]">{t("已上传", "Uploaded")}</div>
                  <div className="truncate text-[#71717A]">{uploadedImage.image_path}</div>
                </div>
                <button
                  type="button"
                  onClick={() => setUploadedImage(null)}
                  className="p-1 text-[#71717A] hover:text-[#18181B]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            ) : (
              <label className="flex cursor-pointer items-center justify-between rounded-md border border-dashed border-[#D1D1CE] bg-[#FAFAFA] px-3.5 py-2.5 text-xs text-[#52525B] transition-colors hover:border-[#7A1B33]">
                <span>
                  {uploading
                    ? t("上传中...", "Uploading...")
                    : t(
                        "选择实物照片（请勿上传证件号等敏感图片）",
                        "Choose a photo (avoid sensitive ID numbers)",
                      )}
                </span>
                <Upload className="h-4 w-4 text-[#71717A]" />
                <input
                  type="file"
                  accept=".jpg,.jpeg,.png,.webp"
                  onChange={handleFileChange}
                  disabled={uploading}
                  className="hidden"
                />
              </label>
            )}
          </div>

          <div className="space-y-1.5">
            <label className="block text-sm font-medium text-[#18181B]">
              {t("联系人称呼（可选，仅内部可见）", "Contact Name (Optional, staff only)")}
            </label>
            <input
              type="text"
              value={contactAlias}
              onChange={(e) => setContactAlias(e.target.value)}
              placeholder={isLost ? t("如：王同学", "e.g. Alex") : t("如：李同学", "e.g. Sam")}
              className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-3 text-sm text-[#18181B] outline-none focus:border-[#7A1B33]"
            />
          </div>
        </div>

        {!isLost && (
          <div className="space-y-3 p-5">
            <div>
              <div className="text-sm font-medium text-[#18181B]">
                {t("认领验证问题（可选）", "Private Verification Question (Optional)")}
              </div>
              <p className="mt-0.5 text-xs text-[#71717A]">
                {t(
                  "问题仅在认领时展示，答案存放于受限验证库不对外公开；留空则走线下人工核验。",
                  "Shown only during claim verification; answers stay private on the server.",
                )}
              </p>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <input
                type="text"
                value={verifyQuestion}
                onChange={(e) => setVerifyQuestion(e.target.value)}
                placeholder={t("问题，如：杯底刻着什么字？", "Question, e.g. Sticker on the back?")}
                className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-3 text-sm outline-none focus:border-[#7A1B33]"
              />
              <input
                type="text"
                value={verifyAnswer}
                onChange={(e) => setVerifyAnswer(e.target.value)}
                placeholder={t("对应答案（不公开）", "Expected answer (private)")}
                className="h-9 w-full rounded-md border border-[#E6E6E4] bg-white px-3 text-sm outline-none focus:border-[#7A1B33]"
              />
            </div>
            {verifyProblems.length > 0 && (
              <ul className="list-disc space-y-1 pl-5 text-xs text-[#B42318]">
                {verifyProblems.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div className="space-y-3 p-5">
          {followUpQuestions.length > 0 && (
            <div className="rounded-md border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-900">
              <div className="font-semibold">
                {t("信息尚不完整，请补充后重新提交：", "Please add missing details:")}
              </div>
              <ul className="mt-1.5 list-disc space-y-1 pl-5">
                {followUpQuestions.map((q) => (
                  <li key={q}>{q}</li>
                ))}
              </ul>
            </div>
          )}

          {duplicateState && (
            <div className="space-y-2.5 rounded-md border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950">
              <div className="font-semibold">
                {t(`检测到高度相似的已有${label}记录，尚未写入`, "Possible duplicate detected")}
              </div>
              <p>
                {t("相似编号：", "Similar IDs: ")}
                {(duplicateState.candidate_ids || []).join("、") || "—"}
              </p>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => void submitRegistration(true)}
                  className="btn-primary rounded-md px-3.5 py-1.5 text-xs font-medium"
                >
                  {t("确认为另一件，继续登记", "Confirm Distinct Item & Submit")}
                </button>
                <Link
                  to="/items"
                  className="btn-secondary rounded-md px-3.5 py-1.5 text-xs font-medium"
                >
                  {t("前往大厅核对", "Check Directory")}
                </Link>
              </div>
            </div>
          )}

          {errorMsg && (
            <div className="rounded-md border border-[#F2C6C2] bg-[#FEF3F2] px-3.5 py-2.5 text-xs text-[#B42318]">
              {errorMsg}
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={submitting || uploading || verifyProblems.length > 0}
              className="btn-primary h-9 rounded-md px-6 text-sm font-medium disabled:opacity-50"
            >
              {submitting
                ? t("提交中...", "Submitting...")
                : isLost
                  ? t("提交失物登记", "Submit Lost Report")
                  : t("提交拾物登记", "Submit Found Report")}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
