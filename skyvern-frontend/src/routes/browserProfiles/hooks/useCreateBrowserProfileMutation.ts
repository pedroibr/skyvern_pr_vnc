import { useMutation, useQueryClient } from "@tanstack/react-query";

import { getClient } from "@/api/AxiosClient";
import { toast } from "@/components/ui/use-toast";
import { useCredentialGetter } from "@/hooks/useCredentialGetter";
import { type BrowserProfile } from "@/routes/browserProfiles/types";

function useCreateBrowserProfileMutation({
  onSuccess,
}: {
  onSuccess?: (profile: BrowserProfile) => void;
} = {}) {
  const credentialGetter = useCredentialGetter();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      name,
      description,
      browserSessionId,
      proxyUrl,
      openrouterApiKey,
      defaultStorageConnectionId,
    }: {
      name: string;
      description: string | null;
      browserSessionId: string;
      proxyUrl: string | null;
      openrouterApiKey: string | null;
      defaultStorageConnectionId: string | null;
    }) => {
      const client = await getClient(credentialGetter, "sans-api-v1");
      return client.post<string, { data: BrowserProfile }>(
        "/browser_profiles",
        {
          name,
          description,
          browser_session_id: browserSessionId,
          proxy_url: proxyUrl,
          openrouter_api_key: openrouterApiKey,
          default_storage_connection_id: defaultStorageConnectionId,
        },
      );
    },
    onSuccess: (response) => {
      queryClient.invalidateQueries({
        queryKey: ["browser_profiles"],
      });
      toast({
        variant: "success",
        title: "Profile Created",
        description: "The browser profile has been created successfully.",
      });
      onSuccess?.(response.data);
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

export { useCreateBrowserProfileMutation };
