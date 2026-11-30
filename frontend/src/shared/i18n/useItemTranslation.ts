import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, ApiError } from "@/shared/api/client";
import type { BootstrapResponse, PublicItem } from "@/shared/api/types";
import { hasCJK, useI18n } from "@/shared/i18n";

export interface ItemTranslationData {
  item_id: string;
  target_lang: "en" | "zh";
  description: string;
  handover_location: string;
  cached: boolean;
}

export function useItemTranslation(item: PublicItem | null | undefined) {
  const { locale } = useI18n();
  const queryClient = useQueryClient();
  const [showTranslated, setShowTranslated] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const { data: bootstrap } = useQuery({
    queryKey: ["bootstrap"],
    queryFn: () => apiRequest<BootstrapResponse>("/api/meta/bootstrap"),
    staleTime: 60_000,
  });

  const llmConfigured = Boolean(bootstrap?.capabilities?.llm?.configured);
  const cacheKey = ["item-translation", item?.type ?? "", item?.id ?? "", "en"];
  const cached = queryClient.getQueryData<ItemTranslationData>(cacheKey);

  const mutation = useMutation({
    mutationFn: async () => {
      if (!item) throw new Error("Missing item");
      return apiRequest<ItemTranslationData>(
        `/api/items/${encodeURIComponent(item.type)}/${encodeURIComponent(item.id)}/translate?target_lang=en`,
        { method: "POST" },
      );
    },
    onSuccess: (data) => {
      queryClient.setQueryData(cacheKey, data);
      setShowTranslated(true);
      setErrorMsg("");
    },
    onError: (err) => {
      setErrorMsg(
        err instanceof ApiError ? err.message : "Translation unavailable right now.",
      );
    },
  });

  const canTranslate =
    locale === "en" &&
    Boolean(item?.id) &&
    hasCJK(item?.description) &&
    (llmConfigured || Boolean(cached));

  const translated = mutation.data ?? cached ?? null;
  const activeTranslated = locale === "en" && showTranslated && Boolean(translated?.description);

  function toggleTranslate() {
    if (!canTranslate || mutation.isPending) return;
    if (translated?.description) {
      setShowTranslated((prev) => !prev);
      setErrorMsg("");
      return;
    }
    mutation.mutate();
  }

  return {
    canTranslate,
    isPending: mutation.isPending,
    showTranslated: activeTranslated,
    translatedDescription: activeTranslated ? translated?.description || "" : "",
    errorMsg,
    toggleTranslate,
  };
}
