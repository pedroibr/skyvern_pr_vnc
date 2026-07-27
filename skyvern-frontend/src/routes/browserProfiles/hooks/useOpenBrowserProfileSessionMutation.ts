import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { getClient } from "@/api/AxiosClient";
import { ProxyLocation } from "@/api/types";
import { toast } from "@/components/ui/use-toast";
import { useCredentialGetter } from "@/hooks/useCredentialGetter";
import { type BrowserSession } from "@/routes/workflows/types/browserSessionTypes";

function useOpenBrowserProfileSessionMutation({
  onSuccess,
}: {
  onSuccess?: () => void;
} = {}) {
  const credentialGetter = useCredentialGetter();
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  return useMutation({
    mutationFn: async ({
      browserProfileId,
      proxyLocation,
      proxyUrl,
      timeout,
      storageConnectionId,
    }: {
      browserProfileId: string;
      proxyLocation: ProxyLocation | null;
      proxyUrl: string | null;
      timeout: number | null;
      storageConnectionId: string | null;
    }) => {
      const client = await getClient(credentialGetter, "sans-api-v1");
      return client.post<string, { data: BrowserSession }>(
        `/browser_profiles/${browserProfileId}/browser_sessions`,
        {
          proxy_location: proxyLocation,
          proxy_url: proxyUrl,
          timeout,
          storage_connection_id: storageConnectionId,
        },
      );
    },
    onSuccess: (response) => {
      queryClient.invalidateQueries({
        queryKey: ["browser_sessions"],
      });
      toast({
        variant: "success",
        title: "Session Created",
        description: "A new browser session was opened from this profile.",
      });
      onSuccess?.();
      navigate(`/browser-session/${response.data.browser_session_id}`);
    },
    onError: (error) => {
      toast({
        variant: "destructive",
        title: "Error",
        description: error.message,
      });
    },
  });
}

export { useOpenBrowserProfileSessionMutation };
