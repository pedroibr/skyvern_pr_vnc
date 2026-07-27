import {
  ArchiveIcon,
  CheckCircledIcon,
  Pencil1Icon,
  PlusIcon,
  ReloadIcon,
  TrashIcon,
} from "@radix-ui/react-icons";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerHeader,
  DrawerTitle,
} from "@/components/ui/drawer";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  useCreateStorageConnectionMutation,
  useDeleteStorageConnectionMutation,
  useStorageConnectionsQuery,
  useTestStorageConnectionMutation,
  useUpdateStorageConnectionMutation,
} from "@/routes/storageConnections/hooks";
import {
  type StorageConnection,
  type StorageConnectionInput,
} from "@/routes/storageConnections/types";

const EMPTY_FORM: StorageConnectionInput = {
  name: "",
  provider: "cloudflare_r2",
  bucket_name: "",
  endpoint_url: "",
  region: "auto",
  key_prefix: "",
  access_key_id: "",
  secret_access_key: "",
  presigned_url_ttl_seconds: 900,
  is_default: false,
};

function StorageConnections() {
  const { data: connections = [], isLoading } = useStorageConnectionsQuery();
  const createMutation = useCreateStorageConnectionMutation();
  const updateMutation = useUpdateStorageConnectionMutation();
  const testMutation = useTestStorageConnectionMutation();
  const deleteMutation = useDeleteStorageConnectionMutation();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editing, setEditing] = useState<StorageConnection | null>(null);
  const [form, setForm] = useState<StorageConnectionInput>(EMPTY_FORM);

  const isSaving = createMutation.isPending || updateMutation.isPending;
  const formIsValid = useMemo(
    () =>
      Boolean(
        form.name.trim() &&
          form.bucket_name.trim() &&
          form.endpoint_url.trim() &&
          form.region.trim() &&
          (editing || form.access_key_id.trim()) &&
          (editing || form.secret_access_key.trim()),
      ),
    [editing, form],
  );

  function openCreate() {
    setEditing(null);
    setForm(EMPTY_FORM);
    setDrawerOpen(true);
  }

  function openEdit(connection: StorageConnection) {
    setEditing(connection);
    setForm({
      name: connection.name,
      provider: connection.provider,
      bucket_name: connection.bucket_name,
      endpoint_url: connection.endpoint_url,
      region: connection.region,
      key_prefix: connection.key_prefix,
      access_key_id: "",
      secret_access_key: "",
      presigned_url_ttl_seconds: connection.presigned_url_ttl_seconds,
      is_default: connection.is_default,
    });
    setDrawerOpen(true);
  }

  function save() {
    const normalized: StorageConnectionInput = {
      ...form,
      name: form.name.trim(),
      bucket_name: form.bucket_name.trim(),
      endpoint_url: form.endpoint_url.trim().replace(/\/+$/, ""),
      region: form.region.trim(),
      key_prefix: form.key_prefix?.trim() || null,
      access_key_id: form.access_key_id.trim(),
      secret_access_key: form.secret_access_key.trim(),
    };

    if (editing) {
      const update: Partial<StorageConnectionInput> = { ...normalized };
      if (!update.access_key_id) delete update.access_key_id;
      if (!update.secret_access_key) delete update.secret_access_key;
      updateMutation.mutate(
        {
          storageConnectionId: editing.storage_connection_id,
          input: update,
        },
        { onSuccess: () => setDrawerOpen(false) },
      );
      return;
    }

    createMutation.mutate(normalized, {
      onSuccess: () => setDrawerOpen(false),
    });
  }

  return (
    <div className="px-8">
      <div className="space-y-5">
        <div className="flex items-center gap-2">
          <ArchiveIcon className="size-6" />
          <h1 className="text-2xl">Buckets</h1>
        </div>
        <p className="text-slate-300">
          Connect Cloudflare R2 or another S3-compatible bucket for Playwright
          downloads. Credentials are write-only and encrypted by the backend.
        </p>
      </div>

      <div className="mt-6 space-y-4">
        <div className="flex justify-end">
          <Button onClick={openCreate}>
            <PlusIcon className="mr-2 h-4 w-4" />
            Connect bucket
          </Button>
        </div>
        <div className="rounded-lg border">
          <Table>
            <TableHeader className="bg-slate-elevation2">
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Provider</TableHead>
                <TableHead>Bucket</TableHead>
                <TableHead>Endpoint</TableHead>
                <TableHead>Credentials</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {isLoading ? (
                <TableRow>
                  <TableCell colSpan={7}>Loading...</TableCell>
                </TableRow>
              ) : connections.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={7}>
                    No buckets connected. Connect one to enable the Playwright
                    download action.
                  </TableCell>
                </TableRow>
              ) : (
                connections.map((connection) => (
                  <TableRow key={connection.storage_connection_id}>
                    <TableCell>
                      <div className="flex items-center gap-2">
                        <span>{connection.name}</span>
                        {connection.is_default ? (
                          <Badge variant="secondary">Default</Badge>
                        ) : null}
                      </div>
                    </TableCell>
                    <TableCell>
                      {connection.provider === "cloudflare_r2"
                        ? "Cloudflare R2"
                        : "S3 compatible"}
                    </TableCell>
                    <TableCell className="font-mono text-xs">
                      {connection.bucket_name}
                    </TableCell>
                    <TableCell
                      className="max-w-64 truncate font-mono text-xs"
                      title={connection.endpoint_url}
                    >
                      {connection.endpoint_url}
                    </TableCell>
                    <TableCell className="font-mono text-xs">
                      {connection.access_key_id_hint}
                    </TableCell>
                    <TableCell>
                      {connection.last_tested_at === null ? (
                        <Badge variant="secondary">Not tested</Badge>
                      ) : connection.last_test_error ? (
                        <Badge variant="destructive">Failed</Badge>
                      ) : (
                        <Badge className="bg-green-900 text-green-50">
                          Connected
                        </Badge>
                      )}
                    </TableCell>
                    <TableCell>
                      <div className="flex justify-end gap-2">
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={testMutation.isPending}
                          onClick={() =>
                            testMutation.mutate(
                              connection.storage_connection_id,
                            )
                          }
                        >
                          {testMutation.isPending ? (
                            <ReloadIcon className="mr-1 h-4 w-4 animate-spin" />
                          ) : (
                            <CheckCircledIcon className="mr-1 h-4 w-4" />
                          )}
                          Test
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          aria-label={`Edit ${connection.name}`}
                          onClick={() => openEdit(connection)}
                        >
                          <Pencil1Icon />
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          aria-label={`Disconnect ${connection.name}`}
                          disabled={deleteMutation.isPending}
                          onClick={() => {
                            if (
                              window.confirm(
                                `Disconnect bucket "${connection.name}"?`,
                              )
                            ) {
                              deleteMutation.mutate(
                                connection.storage_connection_id,
                              );
                            }
                          }}
                        >
                          <TrashIcon />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </div>
      </div>

      <Drawer direction="right" open={drawerOpen} onOpenChange={setDrawerOpen}>
        <DrawerContent className="bottom-2 right-0 top-2 mt-0 h-full w-[30rem] overflow-y-auto rounded border-0 p-6">
          <DrawerHeader>
            <DrawerTitle>
              {editing ? "Edit bucket connection" : "Connect bucket"}
            </DrawerTitle>
            <DrawerDescription>
              Connect an existing bucket. For Cloudflare R2, use the S3 API
              endpoint and an Object Read & Write token scoped to this bucket.
            </DrawerDescription>
          </DrawerHeader>
          <div className="mt-4 space-y-4 px-4">
            <Field label="Connection name">
              <Input
                value={form.name}
                placeholder="Production downloads"
                onChange={(event) =>
                  setForm({ ...form, name: event.target.value })
                }
              />
            </Field>
            <Field label="Provider">
              <select
                className="h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm"
                value={form.provider}
                onChange={(event) =>
                  setForm({
                    ...form,
                    provider: event.target
                      .value as StorageConnectionInput["provider"],
                    region:
                      event.target.value === "cloudflare_r2"
                        ? "auto"
                        : form.region,
                  })
                }
              >
                <option value="cloudflare_r2">Cloudflare R2</option>
                <option value="s3_compatible">S3 compatible</option>
              </select>
            </Field>
            <Field label="Bucket name">
              <Input
                value={form.bucket_name}
                placeholder="skyvern-downloads"
                onChange={(event) =>
                  setForm({ ...form, bucket_name: event.target.value })
                }
              />
            </Field>
            <Field label="S3 endpoint">
              <Input
                value={form.endpoint_url}
                placeholder="https://ACCOUNT_ID.r2.cloudflarestorage.com"
                onChange={(event) =>
                  setForm({ ...form, endpoint_url: event.target.value })
                }
              />
            </Field>
            <Field label="Region">
              <Input
                value={form.region}
                placeholder="auto"
                onChange={(event) =>
                  setForm({ ...form, region: event.target.value })
                }
              />
            </Field>
            <Field label="Object prefix (optional)">
              <Input
                value={form.key_prefix ?? ""}
                placeholder="skyvern"
                onChange={(event) =>
                  setForm({ ...form, key_prefix: event.target.value })
                }
              />
            </Field>
            <Field
              label={
                editing
                  ? "Access Key ID (leave empty to keep current)"
                  : "Access Key ID"
              }
            >
              <Input
                value={form.access_key_id}
                autoComplete="off"
                onChange={(event) =>
                  setForm({ ...form, access_key_id: event.target.value })
                }
              />
            </Field>
            <Field
              label={
                editing
                  ? "Secret Access Key (leave empty to keep current)"
                  : "Secret Access Key"
              }
            >
              <Input
                type="password"
                value={form.secret_access_key}
                autoComplete="new-password"
                onChange={(event) =>
                  setForm({ ...form, secret_access_key: event.target.value })
                }
              />
            </Field>
            <Field label="Signed URL validity (seconds)">
              <Input
                type="number"
                min={60}
                max={604800}
                value={form.presigned_url_ttl_seconds}
                onChange={(event) =>
                  setForm({
                    ...form,
                    presigned_url_ttl_seconds: Number(event.target.value),
                  })
                }
              />
            </Field>
            <div className="flex items-center justify-between rounded-md border p-3">
              <div>
                <Label>Organization default</Label>
                <p className="mt-1 text-xs text-slate-400">
                  Used when neither the session nor its profile selects a
                  bucket.
                </p>
              </div>
              <Switch
                checked={form.is_default}
                onCheckedChange={(checked) =>
                  setForm({ ...form, is_default: checked })
                }
              />
            </div>
            <Button
              className="w-full"
              disabled={!formIsValid || isSaving}
              onClick={save}
            >
              {isSaving ? (
                <ReloadIcon className="mr-2 h-4 w-4 animate-spin" />
              ) : null}
              {editing ? "Save changes" : "Connect bucket"}
            </Button>
          </div>
        </DrawerContent>
      </Drawer>
    </div>
  );
}

function Field({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-2">
      <Label>{label}</Label>
      {children}
    </div>
  );
}

export { StorageConnections };
