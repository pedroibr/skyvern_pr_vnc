import { Label } from "@/components/ui/label";
import { useStorageConnectionsQuery } from "@/routes/storageConnections/hooks";

function StorageConnectionSelect({
  value,
  onChange,
  label = "Download bucket",
  defaultLabel = "Use inherited/default bucket",
}: {
  value: string | null;
  onChange: (value: string | null) => void;
  label?: string;
  defaultLabel?: string;
}) {
  const { data: connections = [], isLoading } = useStorageConnectionsQuery();

  return (
    <div className="space-y-2">
      <Label>{label}</Label>
      <select
        className="h-10 w-full rounded-md border border-slate-300 bg-background px-3 text-sm"
        value={value ?? ""}
        disabled={isLoading}
        onChange={(event) => onChange(event.target.value || null)}
      >
        <option value="">{defaultLabel}</option>
        {connections.map((connection) => (
          <option
            key={connection.storage_connection_id}
            value={connection.storage_connection_id}
          >
            {connection.name} ({connection.bucket_name})
            {connection.is_default ? " — organization default" : ""}
          </option>
        ))}
      </select>
      {connections.length === 0 && !isLoading ? (
        <p className="text-xs text-slate-400">
          No bucket connections are configured yet.
        </p>
      ) : null}
    </div>
  );
}

export { StorageConnectionSelect };
