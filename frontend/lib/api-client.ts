export class ApiClientError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
    readonly requestId = "",
  ) {
    super(message);
    this.name = "ApiClientError";
  }

  get isStaleVersion(): boolean {
    return this.code === "stale_version";
  }

  get isUnauthenticated(): boolean {
    return this.status === 401;
  }
}

type ClientFetchOptions = Omit<RequestInit, "body"> & { body?: unknown };

export async function apiFetch<T>(path: string, options: ClientFetchOptions = {}): Promise<T> {
  const { body, ...init } = options;

  const response = await fetch(`/api/proxy${path}`, {
    ...init,
    headers: {
      "content-type": "application/json",
      ...(init.headers as Record<string, string> | undefined),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "same-origin",
  });

  if (response.status === 204) return undefined as T;

  const payload = await response.json().catch(() => null);

  if (!response.ok) {
    const error = payload?.error ?? {};
    throw new ApiClientError(
      response.status,
      error.code ?? "unknown_error",
      error.message ?? response.statusText,
      error.details ?? {},
      error.request_id ?? "",
    );
  }

  return payload as T;
}

export function subscribeToEvents(
  path: string,
  handlers: { onMessage: (event: MessageEvent) => void; onError?: () => void },
): () => void {
  const source = new EventSource(`/api/proxy${path}`);
  source.onmessage = handlers.onMessage;
  source.onerror = () => handlers.onError?.();
  return () => source.close();
}
