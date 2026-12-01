export type Role = "citizen" | "officer" | "admin";

export interface HelpRequest {
  status: "open" | "answered"; reason: string; by: string; at: string; reply: string; phone_shared: boolean;
}

export interface HistoryItem {
  old_status: string | null;
  new_status: string;
  note: string;
  created_at: string;
}

export interface Complaint {
  id: number;
  text: string;
  language: string;
  category_pred?: string;                 // staff only
  confidence?: number;                    // staff only
  category: string;
  secondary_category: string | null;
  department: string | null;
  // staff only: the server leaves these out for citizens
  priority_level?: "normal" | "high" | "low" | "medium" | "critical";
  priority_score?: number;
  priority_breakdown?: Record<string, unknown>;
  urgent?: boolean;
  status: string;
  route_mode: string;
  route_reason?: string;                  // staff only
  assigned_officer: string | null;
  lat: number | null;
  lng: number | null;
  address: string | null;
  ward: string | null;
  image_path: string | null;
  geo_address: string | null;
  geo_check?: GeoCheckSaved | null;       // staff only
  location_flag: "wrong" | "check_address" | "photo_far" | "help" | null;
  help_request?: HelpRequest | null;      // staff only
  citizen_phone?: string | null;          // admin always, officer only when the admin shared it
  rating: number | null;
  feedback: string | null;
  created_at: string;
  updated_at: string;
  history?: HistoryItem[];
  escalated_at?: string | null;           // staff only
  marked_fake?: boolean;                  // staff only
  fake_suspected?: string | null;         // admin only
}

export interface NearPlace { name: string | null; distance_m: number }
export interface Nearby {
  school: NearPlace | null; hospital: NearPlace | null; main_road: NearPlace | null;
  bus_station?: NearPlace | null; railway_station?: NearPlace | null; marketplace?: NearPlace | null;
}
export interface ImageAi {
  status: "agrees" | "disagrees" | "hint" | "no_signal" | "not_checked";
  text_category: string; photo_category: string | null; photo_confidence: number | null; note: string;
}
export interface GeoCheckSaved {
  nearby?: Nearby | null; address_distance_m?: number | null; address_mismatch?: boolean;
  photo_gps?: { lat: number; lng: number }; photo_distance_m?: number;
  image_ai?: ImageAi;                       // what the photo model said (staff only)
}
export interface GeoResult {
  inside_area: boolean | null; geo_address: string | null; nearby: Nearby | null; nearby_checked: boolean;
  address_distance_m: number | null; address_mismatch: boolean; points_from_map: number; evidence: string[];
}
export interface PhotoGps { has_gps: boolean; lat?: number; lng?: number; inside_area?: boolean; address?: string | null }

export interface Prediction {
  language: string;
  category: string;
  confidence: number;
  top3: [string, number][];
  department: string | null;
  would_auto_route: boolean;
  review_reasons: string[];
  secondary_category: string | null;
  model?: string;
}

export interface Analytics {
  open: number;
  resolved_total: number;
  resolution_rate: number;
  avg_resolution_hours: number | null;
  avg_rating: number | null;
  per_day: { date: string; count: number }[];
  total: number;
  by_status: Record<string, number>;
  by_category: Record<string, number>;
  by_priority: Record<string, number>;
  by_department: Record<string, number>;
  auto_routed: number;
  sent_to_review: number;
  auto_route_rate: number;
  avg_confidence: number;
  urgent_open: number;
  admin_decisions: number;
  admin_changed_prediction: number;
  hotspots: { lat: number; lng: number; count: number }[];
}
