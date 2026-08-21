import { invoke } from "@tauri-apps/api/core";

type Method = "GET" | "POST";

export async function api<T>(path: string, method: Method = "GET", body?: Record<string, unknown>): Promise<T> {
  if (import.meta.env.DEV && !("__TAURI_INTERNALS__" in window)) {
    const devToken = import.meta.env.VITE_OMEGA_AUTH_TOKEN;
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (devToken) headers.Authorization = `Bearer ${devToken}`;
    const response = await fetch(path, {
      method,
      headers,
      body: method === "POST" ? JSON.stringify(body ?? {}) : undefined
    });
    const parsed = await response.json() as T & { error?: { message?: string } };
    if (!response.ok) throw new Error(parsed.error?.message || `Local core returned ${response.status}`);
    return parsed;
  }
  const response = await invoke<{ status: number; body: string }>("api_request", { method, path, body: body ?? null });
  const parsed = JSON.parse(response.body) as T & { error?: { message?: string } };
  if (response.status >= 400) throw new Error(parsed.error?.message || `Local core returned ${response.status}`);
  return parsed;
}

export async function uploadAttachment(file: File): Promise<{ name: string; path: string; size: number }> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  const chunk = 0x8000;
  for (let index = 0; index < bytes.length; index += chunk) {
    binary += String.fromCharCode(...bytes.subarray(index, index + chunk));
  }
  return api("/api/attachments", "POST", { name: file.name, content_base64: btoa(binary) });
}
