import { cookies, headers } from "next/headers";

export const BACKEND_URL = process.env.BACKEND_INTERNAL_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type ServerFetchOptions = Omit<RequestInit, "body"> & {
  body?: unknown;
  revalidate?: number | false;
  tags?: string[];
};

export async function serverFetch<T>(path: string, options: ServerFetchOptions = {}): Promise<T> {
  const { body, revalidate, tags, ...init } = options;
  const cookieStore = await cookies();
  const requestHeaders = await headers();

  const response = await fetch(`${BACKEND_URL}/api/v1${path}`, {
    ...init,
    headers: {
      "content-type": "application/json",
      cookie: cookieStore.toString(),
      "x-request-id": requestHeaders.get("x-request-id") ?? "",
      ...(init.headers as Record<string, string> | undefined),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    next: tags || revalidate !== undefined ? { tags, revalidate } : undefined,
    cache: revalidate === undefined && !tags ? "no-store" : undefined,
  });

  if (response.status === 204) return undefined as T;

  const payload = await response.json().catch(() => null);

  if (!response.ok) {
    const error = payload?.error ?? {};
    throw new ApiError(
      response.status,
      error.code ?? "unknown_error",
      error.message ?? response.statusText,
      error.details ?? {},
    );
  }

  return payload as T;
}
