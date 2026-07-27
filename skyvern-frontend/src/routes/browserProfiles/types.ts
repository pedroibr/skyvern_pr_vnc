interface BrowserProfile {
  browser_profile_id: string;
  organization_id: string;
  name: string;
  description: string | null;
  proxy_url: string | null;
  default_storage_connection_id: string | null;
  has_openrouter_api_key: boolean;
  created_at: string;
  modified_at: string;
  deleted_at: string | null;
}

export { type BrowserProfile };
