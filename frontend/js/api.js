const LOCAL_API_BASE_URL = "http://127.0.0.1:8000";
const PROD_API_BASE_URL = "https://finanru-app.onrender.com";

const DEFAULT_API_BASE_URL =
  typeof window !== "undefined" &&
  (window.location.hostname === "127.0.0.1" ||
    window.location.hostname === "localhost")
    ? LOCAL_API_BASE_URL
    : PROD_API_BASE_URL;

const TOKEN_STORAGE_KEY = "finanru_access_token";
const BASE_URL_STORAGE_KEY = "finanru_api_base_url";

export function getBaseUrl() {
  const saved = localStorage.getItem(BASE_URL_STORAGE_KEY);
  return (saved && saved.trim().replace(/\/+$/, "")) || DEFAULT_API_BASE_URL;
}

export function setBaseUrl(url) {
  if (url && url.trim()) {
    localStorage.setItem(BASE_URL_STORAGE_KEY, url.trim().replace(/\/+$/, ""));
  } else {
    localStorage.removeItem(BASE_URL_STORAGE_KEY);
  }
}

export function getToken() {
  return localStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

export function setToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function clearSession() {
  localStorage.removeItem(TOKEN_STORAGE_KEY);
}

async function request(path, { method = "GET", body = null, auth = true } = {}) {
  const headers = {
    Accept: "application/json",
  };

  if (body !== null) {
    headers["Content-Type"] = "application/json";
  }

  if (auth) {
    const token = getToken();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }

  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const response = await fetch(`${getBaseUrl()}${normalizedPath}`, {
    method,
    headers,
    body: body !== null ? JSON.stringify(body) : undefined,
  });

  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json();
  } else {
    const text = await response.text();
    data = text ? { detail: text } : null;
  }

  if (!response.ok) {
    const message =
      (data && (data.detail || data.message)) ||
      `Error HTTP ${response.status}`;
    const error = new Error(message);
    error.status = response.status;
    error.data = data;
    throw error;
  }

  return data;
}

// Autenticación
export async function login(email, password) {
  const data = await request("/api/auth/login", {
    method: "POST",
    body: { email, password },
    auth: false,
  });
  if (data && data.access_token) {
    setToken(data.access_token);
  }
  return data;
}

export async function getMe() {
  return request("/api/auth/me");
}

// Billetera
export async function getWalletSummary() {
  return request("/api/wallet/summary");
}

// Transacciones
export async function listTransactions({ anio = null, mes = null } = {}) {
  const params = new URLSearchParams();
  if (anio !== null) params.set("anio", String(anio));
  if (mes !== null) params.set("mes", String(mes));
  const query = params.toString() ? `?${params.toString()}` : "";
  return request(`/api/tx${query}`);
}

export async function createTransaction(payload) {
  return request("/api/tx", {
    method: "POST",
    body: payload,
  });
}

export async function deleteTransaction(txId) {
  return request(`/api/tx/${txId}`, {
    method: "DELETE",
  });
}

// Analítica y simulador
export async function getMonthlyAnalytics({ anio = null, mes = null } = {}) {
  const params = new URLSearchParams();
  if (anio !== null) params.set("anio", String(anio));
  if (mes !== null) params.set("mes", String(mes));
  const query = params.toString() ? `?${params.toString()}` : "";
  return request(`/api/analytics/monthly${query}`);
}

export async function simulatePurchase({ monto_compra, anio = null, mes = null }) {
  return request("/api/analytics/simulate-purchase", {
    method: "POST",
    body: { monto_compra, anio, mes },
  });
}