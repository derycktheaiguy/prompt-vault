let csrfTokenMemory = "";

export function setCsrfToken(token: string | null | undefined) {
  if (token) {
    csrfTokenMemory = token;
  }
}

export function getCsrfCookie(): string {
  if (csrfTokenMemory) return csrfTokenMemory;
  const match = document.cookie.match(/(?:^|;\s*)pv_csrf=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : "";
}

export async function apiFetch<T = any>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const csrf = getCsrfCookie();
  if (csrf) {
    headers.set("X-CSRF-Token", csrf);
  }
  const resp = await fetch(path, {
    ...options,
    headers,
    credentials: "include",
  });
  if (!resp.ok) {
    let errDetail = `HTTP ${resp.status}`;
    try {
      const data = await resp.json();
      errDetail = data.detail || JSON.stringify(data);
    } catch {
      errDetail = await resp.text();
    }
    throw new Error(errDetail);
  }
  return resp.json();
}

export async function copyToClipboardWithFallback(text: string): Promise<boolean> {
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall through to hidden textarea fallback
    }
  }
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.style.position = "fixed";
  textarea.style.left = "-9999px";
  textarea.style.top = "0";
  document.body.appendChild(textarea);
  textarea.focus();
  textarea.select();
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  document.body.removeChild(textarea);
  return ok;
}
