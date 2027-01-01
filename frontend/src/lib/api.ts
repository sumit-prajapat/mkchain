import axios from "axios";
import { API_URL } from "./config";
import { supabase } from "./supabase";
import type {
  Analysis,
  AlertItem,
  BtcDeep,
  CompareResult,
  DarkwebEntity,
  DarkwebStats,
  WatchedAddress,
  BillingDashboard,
  InviteDetails,
  TwoFactorSetup,
  TwoFactorStatus,
} from "./types";

const api = axios.create({ baseURL: API_URL, timeout: 180_000 });

/** Authorization and organization headers sent with every API request. */
async function authHeaders(): Promise<Record<string, string>> {
  const headers: Record<string, string> = {};
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (session?.access_token) {
    headers["Authorization"] = `Bearer ${session.access_token}`;
  }
  const currentOrgId = typeof window !== "undefined" ? localStorage.getItem("currentOrgId") : null;
  if (currentOrgId) {
    headers["X-Organization-ID"] = currentOrgId;
  }
  return headers;
}

async function handleUnauthorized() {
  if (typeof window !== "undefined") {
    await supabase.auth.signOut();
    window.location.href = "/login";
  }
}

/** The organization requires 2FA and this user hasn't set it up: every other call is refused until they do. */
export const TWO_FACTOR_SETUP_PATH = "/settings/security";

function sendToTwoFactorSetup() {
  if (typeof window === "undefined" || window.location.pathname.startsWith(TWO_FACTOR_SETUP_PATH)) return;
  window.location.href = `${TWO_FACTOR_SETUP_PATH}?required=1`;
}

api.interceptors.request.use(async (config) => {
  for (const [key, value] of Object.entries(await authHeaders())) {
    config.headers[key] = value;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    if (error?.response?.status === 401) {
      await handleUnauthorized();
    } else if (error?.response?.status === 403 && error.response.data?.error === "2fa_required") {
      sendToTwoFactorSetup();
    }
    return Promise.reject(error);
  },
);

/** Human-readable message for any axios/network failure. */
export function apiErrorMessage(error: unknown, fallback = "Request failed."): string {
  const e = error as {
    code?: string;
    message?: string;
    response?: { status?: number; data?: { detail?: unknown; message?: string } };
  };
  const detail = e?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0] as { msg?: string };
    if (first?.msg) return first.msg;
  }
  if (e?.response?.data?.message) return e.response.data.message;
  const status = e?.response?.status;
  if (status === 429) return "Upstream blockchain API rate limit reached. Wait a moment and retry.";
  if (status === 404) return "Not found — this record may have been deleted.";
  if (status === 422) return "The backend rejected these inputs. Check the address and chain.";
  if (status && status >= 500) return "The analysis backend returned an error. Try again shortly.";
  if (e?.code === "ECONNABORTED") return "The request timed out. Deep analyses can exceed the limit — try fewer hops.";
  if (e?.message === "Network Error") return "Cannot reach the MKChain API. Check your connection.";
  return e?.message || fallback;
}

export const endpoints = {
  // Analysis endpoints
  analyze: (body: { address: string; chain: string; hops: number }) =>
    api.post<Analysis>("/api/analyze", body).then((r) => r.data),

  listAnalyses: (limit = 50) =>
    api.get<Analysis[] | { analyses: Analysis[] }>("/api/analyses", { params: { limit } }).then((r) => {
      const d = r.data as Analysis[] | { analyses?: Analysis[] };
      return Array.isArray(d) ? d : (d.analyses ?? []);
    }),

  getAnalysis: (id: string) => api.get<Analysis>(`/api/analyses/${id}`).then((r) => r.data),

  deleteAnalysis: (id: string) => api.delete(`/api/analyses/${id}`).then((r) => r.data),

  reportPdf: (id: string) =>
    api.get<Blob>(`/api/reports/${id}/pdf`, { responseType: "blob" }).then((r) => r.data),

  regenerateSummary: (id: string) =>
    api.post<{ ai_summary?: string; summary?: string }>(`/api/reports/${id}/ai-summary`).then((r) => r.data),

  // Dark web endpoints
  darkwebStats: () => api.get<DarkwebStats>("/api/darkweb/stats").then((r) => r.data),

  darkwebCheck: (address: string) => api.get(`/api/darkweb/check/${address}`).then((r) => r.data),

  darkwebSearch: (params: { q?: string; category?: string; chain?: string }) =>
    api
      .get<DarkwebEntity[] | { results?: DarkwebEntity[]; entities?: DarkwebEntity[] }>("/api/darkweb/search", {
        params,
      })
      .then((r) => normalizeEntities(r.data)),

  darkwebEntities: () =>
    api
      .get<DarkwebEntity[] | { entities?: DarkwebEntity[] }>("/api/darkweb/entities")
      .then((r) => normalizeEntities(r.data)),

  darkwebEntity: (id: string | number) =>
    api.get<DarkwebEntity>(`/api/darkweb/entity/${id}`).then((r) => r.data),

  // Compare endpoint
  compare: (body: { address_a: string; chain_a: string; address_b: string; chain_b: string }) =>
    api.post<CompareResult>("/api/compare", body).then((r) => r.data),

  // Alert endpoints
  watchAdd: (body: { address: string; chain: string; label?: string; alert_threshold?: number }) =>
    api.post<{ message: string; id: number }>("/api/alerts/watch", body).then((r) => r.data),

  watchList: () =>
    api
      .get<WatchedAddress[] | { watched?: WatchedAddress[] }>("/api/alerts/watched")
      .then((r) => (Array.isArray(r.data) ? r.data : (r.data.watched ?? []))),

  watchRemove: (id: string) => api.delete(`/api/alerts/watch/${id}`).then((r) => r.data),

  alertFeed: () =>
    api
      .get<AlertItem[] | { alerts?: AlertItem[] }>("/api/alerts/feed")
      .then((r) => (Array.isArray(r.data) ? r.data : (r.data.alerts ?? []))),

  alertRead: (alertIds: Array<string | number>) =>
    api.post("/api/alerts/read", { alert_ids: alertIds.map(Number) }).then((r) => r.data),

  checkNow: (id: string) => api.post(`/api/alerts/check-now/${id}`).then((r) => r.data),

  // Bitcoin endpoint
  btcDeep: (address: string) => api.get<BtcDeep>(`/api/btc/deep/${address}`).then((r) => r.data),

  // ========================================================================
  // ORGANIZATION MANAGEMENT - NEW ENDPOINTS
  // ========================================================================
  
  listOrganizations: () =>
    api.get('/api/organizations').then((r) => r.data),

  createOrganization: (body: { name: string; slug?: string }) =>
    api.post('/api/organizations', body).then((r) => r.data),

  getOrganization: (id: string) =>
    api.get(`/api/organizations/${id}`).then((r) => r.data),

  updateOrganization: (id: string, body: { name?: string }) =>
    api.patch(`/api/organizations/${id}`,   body).then((r) => r.data),

  deleteOrganization: (id: string) =>
    api.delete(`/api/organizations/${id}`).then((r) => r.data),

  // Member Management
  listMembers: (orgId: string) =>
    api.get(`/api/organizations/${orgId}/members`).then((r) => r.data),

  inviteMember: (orgId: string, body: { email: string; role: string }) =>
    api.post(`/api/organizations/${orgId}/members/invite`, body).then((r) => r.data),

  updateMemberRole: (orgId: string, memberId: string, role: string) =>
    api.patch(`/api/organizations/${orgId}/members/${memberId}`,   { role }).then((r) => r.data),

  removeMember: (orgId: string, memberId: string) =>
    api.delete(`/api/organizations/${orgId}/members/${memberId}`).then((r) => r.data),

  // Invite Management
  getInvite: (token: string) =>
    api.get<InviteDetails>(`/api/organizations/invites/${token}`).then((r) => r.data),

  acceptInvite: (token: string) =>
    api.post(`/api/organizations/invites/${token}/accept`).then((r) => r.data),

  // ========================================================================
  // BILLING & SUBSCRIPTION ENDPOINTS
  // ========================================================================
  
  // Dashboard and overview - Composite endpoint that fetches all billing data
  getBillingDashboard: async (): Promise<BillingDashboard> => {
    const [subscription, usage, payment_methods, invoices] = await Promise.all([
      api.get('/api/billing/subscriptions').then(r => r.data),
      api.get('/api/billing/usage/current').then(r => r.data),
      api.get('/api/billing/payment-methods').then(r => r.data),
      api.get('/api/billing/invoices', { params: { page_size: 5 } }).then(r => r.data?.invoices || r.data || []),
    ]);
    
    return {
      subscription,
      usage,
      payment_methods,
      recent_invoices: Array.isArray(invoices) ? invoices : [],
      plan_limits: subscription.plan_limits || {},
    };
  },

  // Subscription management
  getCurrentSubscription: () =>
    api.get('/api/billing/subscriptions').then((r) => r.data),

  createSubscription: (body: { plan_tier: string; payment_method_id?: string; use_trial?: boolean }) =>
    api.post('/api/billing/subscriptions', body).then((r) => r.data),

  updateSubscription: (body: { new_plan_tier: string }) =>
    api.put('/api/billing/subscriptions', body).then((r) => r.data),

  cancelSubscription: (immediate = false) =>
    api.delete('/api/billing/subscriptions', { params: { immediate } }).then((r) => r.data),

  previewProration: (new_plan_tier: string) =>
    api.post('/api/billing/subscriptions/preview', { new_plan_tier }).then((r) => r.data),

  // Payment methods
  listPaymentMethods: () =>
    api.get('/api/billing/payment-methods').then((r) => r.data),

  addPaymentMethod: (payment_method_id: string) =>
    api.post('/api/billing/payment-methods', { payment_method_id }).then((r) => r.data),

  setDefaultPaymentMethod: (id: number) =>
    api.put(`/api/billing/payment-methods/${id}/default`).then((r) => r.data),

  removePaymentMethod: (id: number) =>
    api.delete(`/api/billing/payment-methods/${id}`).then((r) => r.data),

  // Usage and analytics
  getCurrentUsage: () =>
    api.get('/api/billing/usage/current').then((r) => r.data),

  getUsageHistory: (periods = 12) =>
    api.get('/api/billing/usage/history', { params: { periods } }).then((r) => r.data),

  // Invoices
  listInvoices: (pageSize?: number) =>
    api.get('/api/billing/invoices', { params: { page_size: pageSize } }).then((r) => r.data?.invoices || r.data || []),

  getInvoice: (id: number) =>
    api.get(`/api/billing/invoices/${id}`).then((r) => r.data),

  // Two-factor authentication
  twoFactorStatus: () => api.get<TwoFactorStatus>("/api/auth/2fa/status").then((r) => r.data),

  /** Starts setup: a new secret, its QR code and 10 backup codes. 2FA stays off until enabled. */
  twoFactorSetup: () => api.post<TwoFactorSetup>("/api/auth/2fa/setup").then((r) => r.data),

  twoFactorEnable: (code: string) => api.post("/api/auth/2fa/enable", { code }).then((r) => r.data),

  /** Takes a current authenticator code or an unused backup code. */
  twoFactorDisable: (code: string) => api.post("/api/auth/2fa/disable", { code }).then((r) => r.data),

  regenerateBackupCodes: () =>
    api.post<{ backup_codes: string[] }>("/api/auth/2fa/backup-codes/regenerate").then((r) => r.data.backup_codes),

  /** Emails a one-time code to the address on the signed-in account. */
  twoFactorRecoveryRequest: () =>
    api
      .post<{ success: boolean; message: string; expires_in_minutes: number }>("/api/auth/2fa/recovery/request")
      .then((r) => r.data),

  twoFactorRecoveryVerify: (recoveryCode: string) =>
    api.post("/api/auth/2fa/recovery/verify", { recovery_code: recoveryCode }).then((r) => r.data),
};

function normalizeEntities(
  data: DarkwebEntity[] | { results?: DarkwebEntity[]; entities?: DarkwebEntity[] },
): DarkwebEntity[] {
  if (Array.isArray(data)) return data;
  return data?.entities ?? data?.results ?? [];
}

/**
 * Open the live alert stream (server-sent events). EventSource can't send an
 * Authorization header, so this reads the stream with fetch instead.
 * Resolves when the stream ends; rejects on network or HTTP errors.
 */
export async function readAlertStream(options: {
  afterId?: number | undefined;
  signal: AbortSignal;
  onOpen?: () => void;
  onAlert: (alert: AlertItem) => void;
}): Promise<void> {
  const params = options.afterId !== undefined ? `?after_id=${options.afterId}` : "";
  const response = await fetch(`${API_URL}/api/alerts/stream${params}`, {
    headers: { ...(await authHeaders()), Accept: "text/event-stream" },
    signal: options.signal,
  });
  if (response.status === 401) {
    await handleUnauthorized();
    throw new Error("Not signed in");
  }
  if (!response.ok || !response.body) {
    throw new Error(`Alert stream failed (HTTP ${response.status})`);
  }
  options.onOpen?.();

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value.replace(/\r\n/g, "\n");
    let end: number;
    while ((end = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const data = frame
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trimStart())
        .join("\n");
      if (!data) continue; // keep-alive comment or retry hint
      try {
        const event = JSON.parse(data) as { type?: string } & AlertItem;
        if (event.type === "alert") {
          const { type: _frameType, ...alert } = event;
          options.onAlert(alert);
        }
      } catch {
        /* ignore malformed frames */
      }
    }
  }
}

export default api;
