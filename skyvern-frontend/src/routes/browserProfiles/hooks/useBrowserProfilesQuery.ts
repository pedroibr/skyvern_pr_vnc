import { useQuery } from "@tanstack/react-query";

import { getClient } from "@/api/AxiosClient";
import { useCredentialGetter } from "@/hooks/useCredentialGetter";
import { type BrowserProfile } from "@/routes/browserProfiles/types";

function useBrowserProfilesQuery() {
  const credentialGetter = useCredentialGetter();

  return useQuery<BrowserProfile[]>({
    queryKey: ["browser_profiles"],
    queryFn: async () => {
      const client = await getClient(credentialGetter, "sans-api-v1");
      return client.get("/browser_profiles").then((response) => response.data);
    },
  });
}

export { useBrowserProfilesQuery };
