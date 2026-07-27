import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getClient } from "@/api/AxiosClient";
import { toast } from "@/components/ui/use-toast";
import { useCredentialGetter } from "@/hooks/useCredentialGetter";
import {
  type StorageConnection,
  type StorageConnectionInput,
} from "@/routes/storageConnections/types";

function useStorageConnectionsQuery() {
  const credentialGetter = useCredentialGetter();
  return useQuery<Array<StorageConnection>>({
    queryKey: ["storage_connections"],
    queryFn: async () => {
      const client = await getClient(credentialGetter, "sans-api-v1");
      return client
        .get<Array<StorageConnection>>("/storage_connections")
        .then((response) => response.data);
    },
  });
}

function useCreateStorageConnectionMutation() {
  const credentialGetter = useCredentialGetter();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: StorageConnectionInput) => {
      const client = await getClient(credentialGetter, "sans-api-v1");
      return client
        .post<StorageConnection>("/storage_connections", input)
        .then((response) => response.data);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["storage_connections"] });
      toast({
        variant: "success",
        title: "Bucket connected",
        description: "The S3-compatible bucket is ready to be assigned.",
      });
    },
    onError: (error) => {
      toast({
        variant: "destructive",
        title: "Unable to connect bucket",
        description: error.message,
      });
    },
  });
}

function useUpdateStorageConnectionMutation() {
  const credentialGetter = useCredentialGetter();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      storageConnectionId,
      input,
    }: {
      storageConnectionId: string;
      input: Partial<StorageConnectionInput>;
    }) => {
      const client = await getClient(credentialGetter, "sans-api-v1");
      return client
        .patch<StorageConnection>(
          `/storage_connections/${storageConnectionId}`,
          input,
        )
        .then((response) => response.data);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["storage_connections"] });
      toast({
        variant: "success",
        title: "Bucket updated",
        description: "The storage connection was updated.",
      });
    },
    onError: (error) => {
      toast({
        variant: "destructive",
        title: "Unable to update bucket",
        description: error.message,
      });
    },
  });
}

function useTestStorageConnectionMutation() {
  const credentialGetter = useCredentialGetter();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (storageConnectionId: string) => {
      const client = await getClient(credentialGetter, "sans-api-v1");
      return client
        .post<{
          storage_connection_id: string;
          status: string;
          error: string | null;
        }>(`/storage_connections/${storageConnectionId}/test`)
        .then((response) => response.data);
    },
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["storage_connections"] });
      toast({
        variant: result.status === "success" ? "success" : "destructive",
        title:
          result.status === "success"
            ? "Connection successful"
            : "Connection failed",
        description:
          result.error ?? "Skyvern can access the configured bucket.",
      });
    },
    onError: (error) => {
      toast({
        variant: "destructive",
        title: "Connection test failed",
        description: error.message,
      });
    },
  });
}

function useDeleteStorageConnectionMutation() {
  const credentialGetter = useCredentialGetter();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (storageConnectionId: string) => {
      const client = await getClient(credentialGetter, "sans-api-v1");
      await client.delete(`/storage_connections/${storageConnectionId}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["storage_connections"] });
      toast({
        variant: "success",
        title: "Bucket disconnected",
        description: "The unused storage connection was removed.",
      });
    },
    onError: (error) => {
      toast({
        variant: "destructive",
        title: "Unable to disconnect bucket",
        description: error.message,
      });
    },
  });
}

export {
  useCreateStorageConnectionMutation,
  useDeleteStorageConnectionMutation,
  useStorageConnectionsQuery,
  useTestStorageConnectionMutation,
  useUpdateStorageConnectionMutation,
};
