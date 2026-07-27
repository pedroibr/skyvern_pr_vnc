import { useMutation, useQueryClient } from "@tanstack/react-query";

import { getClient } from "@/api/AxiosClient";
import { toast } from "@/components/ui/use-toast";
import { useCredentialGetter } from "@/hooks/useCredentialGetter";
import { type BrowserProfile } from "@/routes/browserProfiles/types";

function useUpdateBrowserProfileMutation({
  onSuccess,
}: {
  onSuccess?: (profile: BrowserProfile) => void;
} = {}) {
  const credentialGetter = useCredentialGetter();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      browserProfileId,
      name,
      description,
      proxyUrl,
      openrouterApiKey,
      clearOpenrouterApiKey,
      defaultStorageConnectionId,
    }: {
      browserProfileId: string;
      name: string;
      description: string | null;
      proxyUrl: string | null;
      openrouterApiKey: string | null;
      clearOpenrouterApiKey: boolean;
      defaultStorageConnectionId: string | null;
    }) => {
      const client = await getClient(credentialGetter, "sans-api-v1");
      return client.patch<string, { data: BrowserProfile }>(
        `/browser_profiles/${browserProfileId}`,
        {
          name,
          description,
          proxy_url: proxyUrl,
          openrouter_api_key: openrouterApiKey,
          clear_openrouter_api_key: clearOpenrouterApiKey,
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
        title: "Profile Updated",
        description: "The browser profile has been updated successfully.",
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

export { useUpdateBrowserProfileMutation };
