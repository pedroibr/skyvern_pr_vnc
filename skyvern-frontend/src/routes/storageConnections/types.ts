type StorageProvider = "cloudflare_r2" | "s3_compatible";

interface StorageConnection {
  storage_connection_id: string;
  organization_id: string;
  name: string;
  provider: StorageProvider;
  bucket_name: string;
  endpoint_url: string;
  region: string;
  key_prefix: string | null;
  access_key_id_hint: string;
  has_secret_access_key: boolean;
  presigned_url_ttl_seconds: number;
  is_default: boolean;
  last_tested_at: string | null;
  last_test_error: string | null;
  created_at: string;
  modified_at: string;
  deleted_at: string | null;
}

interface StorageConnectionInput {
  name: string;
  provider: StorageProvider;
  bucket_name: string;
  endpoint_url: string;
  region: string;
  key_prefix: string | null;
  access_key_id: string;
  secret_access_key: string;
  presigned_url_ttl_seconds: number;
  is_default: boolean;
}

export {
  type StorageConnection,
  type StorageConnectionInput,
  type StorageProvider,
};
