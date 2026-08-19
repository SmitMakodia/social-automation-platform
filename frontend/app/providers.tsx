"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { ApiClientError } from "@/lib/api-client";

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            gcTime: 5 * 60_000,
            refetchOnWindowFocus: false,
            retry: (failureCount, error) => {
              if (error instanceof ApiClientError && error.status < 500) return false;
              return failureCount < 2;
            },
          },
          mutations: { retry: false },
        },
      }),
  );

  useEffect(() => {
    function onUnauthorised(event: Event) {
      const detail = (event as CustomEvent).detail;
      if (detail?.status === 401 && window.location.pathname !== "/login") {
        window.location.href = "/login";
      }
    }
    window.addEventListener("api-error", onUnauthorised);
    return () => window.removeEventListener("api-error", onUnauthorised);
  }, []);

  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
