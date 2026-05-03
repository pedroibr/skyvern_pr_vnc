import { useMutation, useQueryClient } from "@tanstack/react-query";

import { getClient } from "@/api/AxiosClient";
import { toast } from "@/components/ui/use-toast";
import { useCredentialGetter } from "@/hooks/useCredentialGetter";

function useDeleteBrowserProfileMutation() {
  const credentialGetter = useCredentialGetter();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (browserProfileId: string) => {
      const client = await getClient(credentialGetter, "sans-api-v1");
      return client.delete(`/browser_profiles/${browserProfileId}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["browser_profiles"],
      });
      toast({
        variant: "success",
        title: "Profile Deleted",
        description: "The browser profile has been deleted successfully.",
      });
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

export { useDeleteBrowserProfileMutation };
