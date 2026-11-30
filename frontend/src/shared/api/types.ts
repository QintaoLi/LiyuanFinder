export interface ItemLocation {
  campus?: string;
  zone?: string;
  place?: string;
  floor?: string;
}

export interface PublicItem {
  id: string;
  type: "lost" | "found";
  status: "open" | "returned" | "revoked" | "merged" | string;
  category?: string;
  subcategory?: string;
  color?: string;
  brand?: string;
  description?: string;
  event_time?: string;
  created_at?: string;
  location?: ItemLocation;
  image_path?: string;
  thumb_url?: string;
  image_url?: string;
}

export interface ItemSearchEntry {
  item: PublicItem;
  relevance?: number | null;
}

export interface ItemsListResponse {
  total: number;
  page: number;
  page_size: number;
  results: ItemSearchEntry[];
}

export interface ItemsSummaryResponse {
  open_found_count: number;
  returned_count: number;
  lost_count: number;
  found_count: number;
  total_service_records: number;
}

export interface AuthStatusResponse {
  access_required: boolean;
  authenticated: boolean;
  data_mode: "formal" | "test";
}

export interface BootstrapResponse {
  data_mode: "formal" | "test";
  categories: string[];
  campuses: string[];
  capabilities: {
    llm: { configured: boolean; model: string };
    embedding: { embedding_available?: boolean; method?: string; model?: string };
    clip: { available?: boolean; model?: string };
  };
}
