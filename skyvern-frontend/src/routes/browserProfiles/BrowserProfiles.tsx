import {
  DotsHorizontalIcon,
  GlobeIcon,
  Pencil2Icon,
  PlusIcon,
  ReloadIcon,
  TrashIcon,
} from "@radix-ui/react-icons";
import { useMemo, useState } from "react";

import { ProxyLocation } from "@/api/types";
import { HelpTooltip } from "@/components/HelpTooltip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerHeader,
  DrawerTitle,
} from "@/components/ui/drawer";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ProxySelector } from "@/components/ProxySelector";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useBrowserProfilesQuery } from "@/routes/browserProfiles/hooks/useBrowserProfilesQuery";
import { useCreateBrowserProfileMutation } from "@/routes/browserProfiles/hooks/useCreateBrowserProfileMutation";
import { useDeleteBrowserProfileMutation } from "@/routes/browserProfiles/hooks/useDeleteBrowserProfileMutation";
import { useOpenBrowserProfileSessionMutation } from "@/routes/browserProfiles/hooks/useOpenBrowserProfileSessionMutation";
import { useUpdateBrowserProfileMutation } from "@/routes/browserProfiles/hooks/useUpdateBrowserProfileMutation";
import { type BrowserProfile } from "@/routes/browserProfiles/types";
import { useBrowserSessionsQuery } from "@/routes/browserSessions/hooks/useBrowserSessionsQuery";
import { CopyText } from "@/routes/workflows/editor/Workspace";
import { basicTimeFormat } from "@/util/timeFormat";
import { StorageConnectionSelect } from "@/routes/storageConnections/StorageConnectionSelect";

type ProfileFormState = {
  name: string;
  description: string;
  browserSessionId: string;
  proxyUrl: string;
  openrouterApiKey: string;
  clearOpenrouterApiKey: boolean;
  defaultStorageConnectionId: string | null;
};

type OpenSessionFormState = {
  proxyLocation: ProxyLocation;
  proxyUrl: string;
  timeoutMinutes: number;
  storageConnectionId: string | null;
};

type DrawerMode = "create" | "edit" | "openSession" | null;

const defaultCreateFormState: ProfileFormState = {
  name: "",
  description: "",
  browserSessionId: "",
  proxyUrl: "",
  openrouterApiKey: "",
  clearOpenrouterApiKey: false,
  defaultStorageConnectionId: null,
};

const defaultOpenSessionFormState: OpenSessionFormState = {
  proxyLocation: ProxyLocation.None,
  proxyUrl: "",
  timeoutMinutes: 60,
  storageConnectionId: null,
};

function normalizeOptionalString(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}

function BrowserProfiles() {
  const [drawerMode, setDrawerMode] = useState<DrawerMode>(null);
  const [createForm, setCreateForm] = useState<ProfileFormState>(
    defaultCreateFormState,
  );
  const [editingProfile, setEditingProfile] = useState<BrowserProfile | null>(
    null,
  );
  const [editForm, setEditForm] = useState<ProfileFormState>(
    defaultCreateFormState,
  );
  const [openSessionProfile, setOpenSessionProfile] =
    useState<BrowserProfile | null>(null);
  const [openSessionForm, setOpenSessionForm] = useState<OpenSessionFormState>(
    defaultOpenSessionFormState,
  );

  const { data: profiles = [], isLoading } = useBrowserProfilesQuery();
  const { data: recentBrowserSessions = [] } = useBrowserSessionsQuery(1, 50);

  const closedBrowserSessions = useMemo(
    () =>
      recentBrowserSessions.filter(
        (browserSession) => browserSession.completed_at !== null,
      ),
    [recentBrowserSessions],
  );

  const createBrowserProfileMutation = useCreateBrowserProfileMutation({
    onSuccess: () => {
      setDrawerMode(null);
      setCreateForm(defaultCreateFormState);
    },
  });
  const updateBrowserProfileMutation = useUpdateBrowserProfileMutation({
    onSuccess: () => {
      setDrawerMode(null);
      setEditingProfile(null);
      setEditForm(defaultCreateFormState);
    },
  });
  const deleteBrowserProfileMutation = useDeleteBrowserProfileMutation();
  const openBrowserProfileSessionMutation =
    useOpenBrowserProfileSessionMutation({
      onSuccess: () => {
        setDrawerMode(null);
        setOpenSessionProfile(null);
        setOpenSessionForm(defaultOpenSessionFormState);
      },
    });

  function handleDeleteProfile(profile: BrowserProfile) {
    if (
      !window.confirm(
        `Delete browser profile "${profile.name}" (${profile.browser_profile_id})?`,
      )
    ) {
      return;
    }
    deleteBrowserProfileMutation.mutate(profile.browser_profile_id);
  }

  function openEditDrawer(profile: BrowserProfile) {
    setEditingProfile(profile);
    setEditForm({
      name: profile.name,
      description: profile.description ?? "",
      browserSessionId: "",
      proxyUrl: profile.proxy_url ?? "",
      openrouterApiKey: "",
      clearOpenrouterApiKey: false,
      defaultStorageConnectionId: profile.default_storage_connection_id,
    });
    setDrawerMode("edit");
  }

  function openSessionDrawer(profile: BrowserProfile) {
    setOpenSessionProfile(profile);
    setOpenSessionForm(defaultOpenSessionFormState);
    setDrawerMode("openSession");
  }

  function handleDrawerOpenChange(open: boolean) {
    if (open) {
      return;
    }
    setDrawerMode(null);
    setEditingProfile(null);
    setOpenSessionProfile(null);
    setCreateForm(defaultCreateFormState);
    setEditForm(defaultCreateFormState);
    setOpenSessionForm(defaultOpenSessionFormState);
  }

  return (
    <div className="px-8">
      <div className="space-y-5">
        <div className="flex items-center gap-2">
          <GlobeIcon className="size-6" />
          <h1 className="text-2xl">Profiles</h1>
        </div>
        <p className="max-w-3xl text-slate-300">
          Save reusable browser profiles from Browser Sessions, manage their
          default proxy and OpenRouter API key, and open fresh Browser Sessions
          from those profiles.
        </p>
      </div>

      <div className="mt-6 space-y-4">
        <div className="flex justify-end">
          <Button
            disabled={createBrowserProfileMutation.isPending}
            onClick={() => {
              setDrawerMode("create");
            }}
          >
            {createBrowserProfileMutation.isPending ? (
              <ReloadIcon className="mr-2 h-4 w-4 animate-spin" />
            ) : (
              <PlusIcon className="mr-2 h-4 w-4" />
            )}
            Create
          </Button>
        </div>

        <div className="rounded-lg border">
          <Table className="w-full table-fixed">
            <TableHeader className="rounded-t-lg bg-slate-elevation2">
              <TableRow>
                <TableHead className="w-1/5 text-slate-400">Name</TableHead>
                <TableHead className="w-1/4 text-slate-400">
                  Description
                </TableHead>
                <TableHead className="w-1/6 text-slate-400">
                  Default Proxy
                </TableHead>
                <TableHead className="w-1/6 text-slate-400">
                  OpenRouter Key
                </TableHead>
                <TableHead className="w-1/6 text-slate-400">
                  Download Bucket
                </TableHead>
                <TableHead className="w-1/5 text-slate-400">Created</TableHead>
                <TableHead className="w-1/5 text-slate-400">ID</TableHead>
                <TableHead className="w-16 text-right text-slate-400">
                  Actions
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {isLoading ? (
                <TableRow>
                  <TableCell colSpan={8}>Loading...</TableCell>
                </TableRow>
              ) : profiles.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={8}>No browser profiles found</TableCell>
                </TableRow>
              ) : (
                profiles.map((profile) => {
                  const hasDefaultProxy = Boolean(profile.proxy_url);
                  return (
                    <TableRow key={profile.browser_profile_id}>
                      <TableCell className="font-medium">
                        {profile.name}
                      </TableCell>
                      <TableCell className="truncate text-slate-300">
                        {profile.description || (
                          <span className="opacity-50">No description</span>
                        )}
                      </TableCell>
                      <TableCell>
                        {hasDefaultProxy ? (
                          <Badge className="bg-green-900 text-green-50 hover:bg-green-900/80">
                            Configured
                          </Badge>
                        ) : (
                          <Badge className="bg-gray-800 text-orange-50 hover:bg-gray-900">
                            None
                          </Badge>
                        )}
                      </TableCell>
                      <TableCell>
                        {profile.has_openrouter_api_key ? (
                          <Badge className="bg-sky-900 text-sky-50 hover:bg-sky-900/80">
                            Configured
                          </Badge>
                        ) : (
                          <Badge className="bg-gray-800 text-orange-50 hover:bg-gray-900">
                            None
                          </Badge>
                        )}
                      </TableCell>
                      <TableCell>
                        {profile.default_storage_connection_id ? (
                          <Badge className="bg-violet-900 text-violet-50 hover:bg-violet-900/80">
                            Configured
                          </Badge>
                        ) : (
                          <Badge className="bg-gray-800 text-orange-50 hover:bg-gray-900">
                            Inherited
                          </Badge>
                        )}
                      </TableCell>
                      <TableCell title={basicTimeFormat(profile.created_at)}>
                        {basicTimeFormat(profile.created_at)}
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center font-mono text-sm">
                          <div className="truncate opacity-75">
                            {profile.browser_profile_id}
                          </div>
                          <CopyText
                            className="opacity-75 hover:opacity-100"
                            text={profile.browser_profile_id}
                          />
                        </div>
                      </TableCell>
                      <TableCell className="text-right">
                        <DropdownMenu modal={false}>
                          <DropdownMenuTrigger asChild>
                            <Button size="icon" variant="ghost">
                              <DotsHorizontalIcon />
                            </Button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent align="end">
                            <DropdownMenuItem
                              onSelect={() => {
                                openSessionDrawer(profile);
                              }}
                            >
                              Open Session
                            </DropdownMenuItem>
                            <DropdownMenuItem
                              onSelect={() => {
                                openEditDrawer(profile);
                              }}
                            >
                              <Pencil2Icon className="mr-2 h-4 w-4" />
                              Edit
                            </DropdownMenuItem>
                            <DropdownMenuItem
                              onSelect={() => {
                                handleDeleteProfile(profile);
                              }}
                              className="text-red-300 focus:text-red-200"
                            >
                              <TrashIcon className="mr-2 h-4 w-4" />
                              Delete
                            </DropdownMenuItem>
                          </DropdownMenuContent>
                        </DropdownMenu>
                      </TableCell>
                    </TableRow>
                  );
                })
              )}
            </TableBody>
          </Table>
        </div>
      </div>

      <Drawer
        direction="right"
        open={drawerMode !== null}
        onOpenChange={handleDrawerOpenChange}
      >
        <DrawerContent className="bottom-2 right-0 top-2 mt-0 h-full w-96 rounded border-0 p-6">
          <DrawerHeader>
            <DrawerTitle>
              {drawerMode === "create"
                ? "Create Profile"
                : drawerMode === "edit"
                  ? "Edit Profile"
                  : "Open Session"}
            </DrawerTitle>
            <DrawerDescription>
              {drawerMode === "create" ? (
                <>
                  Create a reusable browser profile from a completed Browser
                  Session.
                  <div className="mt-8 flex flex-col gap-4">
                    <div className="space-y-2">
                      <Label>Name</Label>
                      <Input
                        value={createForm.name}
                        placeholder="Amazon seller profile"
                        onChange={(event) => {
                          setCreateForm({
                            ...createForm,
                            name: event.target.value,
                          });
                        }}
                      />
                    </div>
                    <div className="space-y-2">
                      <Label>Description</Label>
                      <Input
                        value={createForm.description}
                        placeholder="Optional description"
                        onChange={(event) => {
                          setCreateForm({
                            ...createForm,
                            description: event.target.value,
                          });
                        }}
                      />
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-center gap-2">
                        <Label>Browser Session ID</Label>
                        <HelpTooltip content="Use a completed Browser Session with a persisted archive. You can paste the ID manually or pick one of the recent closed sessions below." />
                      </div>
                      <Input
                        value={createForm.browserSessionId}
                        placeholder="pbs_123456"
                        onChange={(event) => {
                          setCreateForm({
                            ...createForm,
                            browserSessionId: event.target.value,
                          });
                        }}
                      />
                    </div>
                    <div className="space-y-2">
                      <Label>Recent Closed Sessions</Label>
                      <select
                        className="h-10 w-full rounded-md border border-slate-300 bg-background px-3"
                        value={createForm.browserSessionId}
                        onChange={(event) => {
                          setCreateForm({
                            ...createForm,
                            browserSessionId: event.target.value,
                          });
                        }}
                      >
                        <option value="">Select a recent closed session</option>
                        {closedBrowserSessions.map((browserSession) => (
                          <option
                            key={browserSession.browser_session_id}
                            value={browserSession.browser_session_id}
                          >
                            {browserSession.browser_session_id}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-center gap-2">
                        <Label>Default Proxy URL</Label>
                        <HelpTooltip content="Optional default proxy for this profile. New Browser Sessions and API runs that use this profile will use this proxy unless an explicit proxy URL is provided." />
                      </div>
                      <Input
                        value={createForm.proxyUrl}
                        placeholder="http://user:pass@host:port"
                        onChange={(event) => {
                          setCreateForm({
                            ...createForm,
                            proxyUrl: event.target.value,
                          });
                        }}
                      />
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-center gap-2">
                        <Label>Default OpenRouter API Key</Label>
                        <HelpTooltip content="Optional default OpenRouter API key for workflows or block runs that use this profile. Request-level op_api_key still overrides this value." />
                      </div>
                      <Input
                        type="password"
                        value={createForm.openrouterApiKey}
                        placeholder="sk-or-v1-..."
                        onChange={(event) => {
                          setCreateForm({
                            ...createForm,
                            openrouterApiKey: event.target.value,
                          });
                        }}
                      />
                    </div>
                    <StorageConnectionSelect
                      label="Default Download Bucket"
                      value={createForm.defaultStorageConnectionId}
                      onChange={(defaultStorageConnectionId) =>
                        setCreateForm({
                          ...createForm,
                          defaultStorageConnectionId,
                        })
                      }
                    />
                    <Button
                      disabled={
                        createBrowserProfileMutation.isPending ||
                        createForm.name.trim() === "" ||
                        createForm.browserSessionId.trim() === ""
                      }
                      className="mt-6 w-full"
                      onClick={() => {
                        createBrowserProfileMutation.mutate({
                          name: createForm.name.trim(),
                          description: normalizeOptionalString(
                            createForm.description,
                          ),
                          browserSessionId: createForm.browserSessionId.trim(),
                          proxyUrl: normalizeOptionalString(
                            createForm.proxyUrl,
                          ),
                          openrouterApiKey: normalizeOptionalString(
                            createForm.openrouterApiKey,
                          ),
                          defaultStorageConnectionId:
                            createForm.defaultStorageConnectionId,
                        });
                      }}
                    >
                      {createBrowserProfileMutation.isPending ? (
                        <ReloadIcon className="mr-2 h-4 w-4 animate-spin" />
                      ) : (
                        <PlusIcon className="mr-2 h-4 w-4" />
                      )}
                      Create
                    </Button>
                  </div>
                </>
              ) : drawerMode === "edit" ? (
                <>
                  Update this browser profile, default proxy, and default
                  OpenRouter API key.
                  <div className="mt-8 flex flex-col gap-4">
                    <div className="space-y-2">
                      <Label>Name</Label>
                      <Input
                        value={editForm.name}
                        placeholder="Amazon seller profile"
                        onChange={(event) => {
                          setEditForm({
                            ...editForm,
                            name: event.target.value,
                          });
                        }}
                      />
                    </div>
                    <div className="space-y-2">
                      <Label>Description</Label>
                      <Input
                        value={editForm.description}
                        placeholder="Optional description"
                        onChange={(event) => {
                          setEditForm({
                            ...editForm,
                            description: event.target.value,
                          });
                        }}
                      />
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-center gap-2">
                        <Label>Default Proxy URL</Label>
                        <HelpTooltip content="Optional default proxy for this profile. It will be used unless the Browser Session or API request passes another proxy URL explicitly." />
                      </div>
                      <Input
                        value={editForm.proxyUrl}
                        placeholder="http://user:pass@host:port"
                        onChange={(event) => {
                          setEditForm({
                            ...editForm,
                            proxyUrl: event.target.value,
                          });
                        }}
                      />
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-center gap-2">
                        <Label>Default OpenRouter API Key</Label>
                        <HelpTooltip content="Optional default OpenRouter API key for workflows or block runs that use this profile. Leave blank to keep the existing stored key." />
                      </div>
                      {editingProfile?.has_openrouter_api_key ? (
                        <div className="text-sm text-slate-300">
                          Existing key:{" "}
                          <Badge className="bg-sky-900 text-sky-50 hover:bg-sky-900/80">
                            Configured
                          </Badge>
                        </div>
                      ) : null}
                      <Input
                        type="password"
                        value={editForm.openrouterApiKey}
                        placeholder={
                          editingProfile?.has_openrouter_api_key
                            ? "Leave blank to keep existing key"
                            : "sk-or-v1-..."
                        }
                        disabled={editForm.clearOpenrouterApiKey}
                        onChange={(event) => {
                          setEditForm({
                            ...editForm,
                            openrouterApiKey: event.target.value,
                          });
                        }}
                      />
                      {editingProfile?.has_openrouter_api_key ? (
                        <label className="flex items-center gap-2 text-sm text-slate-300">
                          <input
                            type="checkbox"
                            checked={editForm.clearOpenrouterApiKey}
                            onChange={(event) => {
                              setEditForm({
                                ...editForm,
                                clearOpenrouterApiKey: event.target.checked,
                                openrouterApiKey: event.target.checked
                                  ? ""
                                  : editForm.openrouterApiKey,
                              });
                            }}
                          />
                          Clear stored OpenRouter API key
                        </label>
                      ) : null}
                    </div>
                    <StorageConnectionSelect
                      label="Default Download Bucket"
                      value={editForm.defaultStorageConnectionId}
                      onChange={(defaultStorageConnectionId) =>
                        setEditForm({
                          ...editForm,
                          defaultStorageConnectionId,
                        })
                      }
                    />
                    <Button
                      disabled={
                        updateBrowserProfileMutation.isPending ||
                        editingProfile === null ||
                        editForm.name.trim() === ""
                      }
                      className="mt-6 w-full"
                      onClick={() => {
                        if (!editingProfile) {
                          return;
                        }
                        updateBrowserProfileMutation.mutate({
                          browserProfileId: editingProfile.browser_profile_id,
                          name: editForm.name.trim(),
                          description: normalizeOptionalString(
                            editForm.description,
                          ),
                          proxyUrl: normalizeOptionalString(editForm.proxyUrl),
                          openrouterApiKey: normalizeOptionalString(
                            editForm.openrouterApiKey,
                          ),
                          clearOpenrouterApiKey: editForm.clearOpenrouterApiKey,
                          defaultStorageConnectionId:
                            editForm.defaultStorageConnectionId,
                        });
                      }}
                    >
                      {updateBrowserProfileMutation.isPending ? (
                        <ReloadIcon className="mr-2 h-4 w-4 animate-spin" />
                      ) : (
                        <Pencil2Icon className="mr-2 h-4 w-4" />
                      )}
                      Save
                    </Button>
                  </div>
                </>
              ) : (
                <>
                  Open a new Browser Session from this profile. An explicit
                  Custom Proxy URL overrides the profile default proxy.
                  <div className="mt-8 flex flex-col gap-4">
                    <div className="space-y-2">
                      <div className="flex gap-2">
                        <Label>Proxy Location</Label>
                        <HelpTooltip content="Optional fallback when no explicit proxy URL is provided here and the profile has no default proxy." />
                      </div>
                      <ProxySelector
                        value={openSessionForm.proxyLocation}
                        onChange={(value) => {
                          setOpenSessionForm({
                            ...openSessionForm,
                            proxyLocation: value,
                          });
                        }}
                      />
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-center gap-2">
                        <Label>Custom Proxy URL</Label>
                        <HelpTooltip content="Optional explicit proxy URL for this Browser Session. This overrides the profile default proxy." />
                      </div>
                      <Input
                        value={openSessionForm.proxyUrl}
                        placeholder="http://user:pass@host:port"
                        onChange={(event) => {
                          setOpenSessionForm({
                            ...openSessionForm,
                            proxyUrl: event.target.value,
                          });
                        }}
                      />
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-center gap-2">
                        <Label>Timeout (Minutes)</Label>
                        <HelpTooltip content="Duration to keep the Browser Session open. Automatically extends as it is used." />
                      </div>
                      <Input
                        value={openSessionForm.timeoutMinutes}
                        placeholder="timeout (minutes)"
                        onChange={(event) => {
                          const value =
                            event.target.value === ""
                              ? null
                              : Number(event.target.value);
                          if (value) {
                            setOpenSessionForm({
                              ...openSessionForm,
                              timeoutMinutes: value,
                            });
                          }
                        }}
                      />
                    </div>
                    <StorageConnectionSelect
                      value={openSessionForm.storageConnectionId}
                      defaultLabel="Use profile or organization default"
                      onChange={(storageConnectionId) =>
                        setOpenSessionForm({
                          ...openSessionForm,
                          storageConnectionId,
                        })
                      }
                    />
                    <Button
                      disabled={
                        openBrowserProfileSessionMutation.isPending ||
                        openSessionProfile === null
                      }
                      className="mt-6 w-full"
                      onClick={() => {
                        if (!openSessionProfile) {
                          return;
                        }
                        openBrowserProfileSessionMutation.mutate({
                          browserProfileId:
                            openSessionProfile.browser_profile_id,
                          proxyLocation: openSessionForm.proxyLocation,
                          proxyUrl: normalizeOptionalString(
                            openSessionForm.proxyUrl,
                          ),
                          timeout: openSessionForm.timeoutMinutes,
                          storageConnectionId:
                            openSessionForm.storageConnectionId,
                        });
                      }}
                    >
                      {openBrowserProfileSessionMutation.isPending ? (
                        <ReloadIcon className="mr-2 h-4 w-4 animate-spin" />
                      ) : (
                        <GlobeIcon className="mr-2 h-4 w-4" />
                      )}
                      Open Session
                    </Button>
                  </div>
                </>
              )}
            </DrawerDescription>
          </DrawerHeader>
        </DrawerContent>
      </Drawer>
    </div>
  );
}

export { BrowserProfiles };
