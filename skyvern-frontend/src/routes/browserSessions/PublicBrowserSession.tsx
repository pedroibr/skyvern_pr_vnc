import { useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "react-router-dom";

import { BrowserStream } from "@/components/BrowserStream";
import { LogoMinimized } from "@/components/LogoMinimized";
import { runsApiBaseUrl } from "@/util/env";

type PublicBrowserSessionResponse = {
  browser_session_id: string;
  current_url?: string | null;
  title?: string | null;
  completed_at?: string | null;
};

function PublicBrowserSession() {
  const { browserSessionId } = useParams();
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";

  const query = useQuery({
    queryKey: ["publicBrowserSession", browserSessionId, token],
    queryFn: async () => {
      const response = await fetch(
        `${runsApiBaseUrl}/public/browser_sessions/${browserSessionId}?token=${encodeURIComponent(token)}`,
      );
      if (!response.ok) {
        throw new Error("Public browser session is unavailable.");
      }
      return (await response.json()) as PublicBrowserSessionResponse;
    },
    enabled: !!browserSessionId && !!token,
    refetchInterval: 5000,
  });

  if (!browserSessionId || !token) {
    return (
      <div className="flex h-screen w-full items-center justify-center p-6">
        Invalid public browser session link.
      </div>
    );
  }

  if (query.isLoading) {
    return (
      <div className="flex h-screen w-full items-center justify-center p-6">
        Loading public browser session...
      </div>
    );
  }

  if (query.isError || !query.data || query.data.completed_at) {
    return (
      <div className="flex h-screen w-full items-center justify-center p-6">
        This public browser session is not available.
      </div>
    );
  }

  return (
    <div className="flex h-screen w-full flex-col gap-3 bg-slate-950 p-4 text-white">
      <div className="flex flex-shrink-0 items-center justify-between rounded-lg border border-white/10 bg-white/5 px-4 py-3">
        <div className="flex min-w-0 items-center gap-3">
          <LogoMinimized />
          <div className="min-w-0">
            <div className="text-sm font-semibold">Public Browser Session</div>
            <div className="truncate font-mono text-xs text-white/60">
              {query.data.current_url ?? browserSessionId}
            </div>
          </div>
        </div>
        <div className="rounded-full border border-emerald-400/40 bg-emerald-400/10 px-3 py-1 text-xs text-emerald-100">
          View only
        </div>
      </div>

      <div className="relative min-h-0 flex-1 overflow-hidden rounded-xl border border-white/10 bg-black">
        <BrowserStream
          browserSessionId={browserSessionId}
          interactive={false}
          isVisible={true}
          publicToken={token}
          showControlButtons={false}
        />
      </div>
    </div>
  );
}

export { PublicBrowserSession };
