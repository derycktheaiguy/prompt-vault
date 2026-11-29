import { useCallback, useEffect, useState } from "react";
import { KeyRound } from "lucide-react";
import { apiFetch, copyToClipboardWithFallback } from "../api";

type Scope = "copy-only" | "read" | "write";

interface ApiToken {
  id: string;
  name: string;
  token_prefix: string;
  scopes: string[];
  last_used_at: string | null;
  expires_at: string | null;
  created_at: string;
}

interface CreatedToken {
  name: string;
  token: string;
}

const SCOPE_OPTIONS: { value: Scope; label: string; help: string }[] = [
  { value: "copy-only", label: "Copy only", help: "Browse, search, and copy prompts. Good for the browser extension." },
  { value: "read", label: "Read", help: "Everything Copy only can do, plus read all data and export." },
  { value: "write", label: "Write", help: "Create and edit prompts, favorites, and inbox items. Needed for `vault add`." },
];

const EXPIRY_OPTIONS = [
  { value: 30, label: "30 days" },
  { value: 90, label: "90 days" },
  { value: 365, label: "1 year" },
  { value: 0, label: "Never" },
];

function formatDate(iso: string | null): string {
  if (!iso) return "Never";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString();
}

export default function TokensPanel({
  userRole,
  showToast,
}: {
  userRole?: string;
  showToast: (msg: string) => void;
}) {
  const [tokens, setTokens] = useState<ApiToken[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [scope, setScope] = useState<Scope>("copy-only");
  const [expiresInDays, setExpiresInDays] = useState(90);
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<CreatedToken | null>(null);

  const canWrite = userRole === "Admin" || userRole === "Editor";

  const loadTokens = useCallback(async () => {
    try {
      setTokens(await apiFetch<ApiToken[]>("/api/auth/tokens"));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTokens();
  }, [loadTokens]);

  const createToken = async () => {
    const trimmed = name.trim();
    if (!trimmed) {
      showToast("Give the token a name, such as \"Laptop CLI\".");
      return;
    }
    setCreating(true);
    try {
      const res = await apiFetch<{ name: string; token: string }>("/api/auth/tokens", {
        method: "POST",
        body: JSON.stringify({
          name: trimmed,
          scopes: [scope],
          expires_in_days: expiresInDays || null,
        }),
      });
      setCreated({ name: res.name, token: res.token });
      setName("");
      await loadTokens();
    } catch (e) {
      showToast(`Could not create token: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setCreating(false);
    }
  };

  const revokeToken = async (t: ApiToken) => {
    if (!window.confirm(`Revoke "${t.name}"? Anything using it stops working immediately. This cannot be undone.`)) {
      return;
    }
    try {
      await apiFetch(`/api/auth/tokens/${t.id}`, { method: "DELETE" });
      showToast(`Revoked "${t.name}".`);
      await loadTokens();
    } catch (e) {
      showToast(`Could not revoke token: ${e instanceof Error ? e.message : String(e)}`);
    }
  };

  const copyCreated = async () => {
    if (!created) return;
    const ok = await copyToClipboardWithFallback(created.token);
    showToast(ok ? "Token copied. Store it somewhere safe." : "Copy failed. Select the token and copy it by hand.");
  };

  return (
    <div className="p-5 rounded-xl border border-zinc-300 dark:border-zinc-800 bg-white dark:bg-zinc-900 space-y-4">
      <div>
        <h3 className="font-bold text-sm">Personal Access Tokens</h3>
                  <p className="text-xs text-zinc-600 dark:text-zinc-400">
          Tokens let the <code>vault</code> CLI and the browser extension sign in as you. Give each device its own token
          with the smallest scope it needs. No token can manage providers, keys, users, or settings.
        </p>
      </div>

      {created && (
        <div
          role="alert"
          className="p-4 rounded-lg border border-amber-500/60 bg-amber-50 dark:bg-amber-500/10 space-y-2"
        >
          <p className="text-sm font-semibold">
            Copy your new token for "{created.name}" now. It will not be shown again.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <code
              data-testid="new-token-value"
              className="flex-1 min-w-0 break-all px-3 py-2 rounded bg-zinc-100 dark:bg-zinc-950 text-xs font-mono select-all"
            >
              {created.token}
            </code>
            <button
              type="button"
              onClick={copyCreated}
              className="px-3 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-semibold"
            >
              Copy token
            </button>
            <button
              type="button"
              onClick={() => setCreated(null)}
              className="px-3 py-2 rounded-lg border border-zinc-300 dark:border-zinc-700 text-xs"
            >
              I saved it
            </button>
          </div>
        </div>
      )}

      <div className="grid gap-3 md:grid-cols-[1fr_auto_auto_auto] items-end">
        <label className="text-xs space-y-1">
          <span className="font-semibold">Name</span>
          <input
            type="text"
            value={name}
            maxLength={128}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") createToken();
            }}
            placeholder="Token name (e.g. Laptop CLI)"
            className="w-full px-3 py-2 rounded-lg border border-zinc-300 dark:border-zinc-700 bg-transparent text-sm"
          />
        </label>
        <label className="text-xs space-y-1">
          <span className="font-semibold">Scope</span>
          <select
            value={scope}
            onChange={(e) => setScope(e.target.value as Scope)}
            aria-label="Token scope"
            className="w-full px-3 py-2 rounded-lg border border-zinc-300 dark:border-zinc-700 bg-transparent text-sm"
          >
            {SCOPE_OPTIONS.filter((o) => o.value !== "write" || canWrite).map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs space-y-1">
          <span className="font-semibold">Expires</span>
          <select
            value={expiresInDays}
            onChange={(e) => setExpiresInDays(Number(e.target.value))}
            aria-label="Token expiry"
            className="w-full px-3 py-2 rounded-lg border border-zinc-300 dark:border-zinc-700 bg-transparent text-sm"
          >
            {EXPIRY_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={createToken}
          disabled={creating}
          className="w-full md:w-auto px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 disabled:opacity-60 text-zinc-950 text-sm font-semibold"
        >
          {creating ? "Creating..." : "Create token"}
        </button>
      </div>
      <p className="text-xs text-zinc-600 dark:text-zinc-400">{SCOPE_OPTIONS.find((o) => o.value === scope)?.help}</p>

      <div className="border-t border-zinc-200 dark:border-zinc-800 pt-3">
        {loading ? (
          <p className="text-xs text-zinc-600 dark:text-zinc-400">Loading tokens...</p>
        ) : error ? (
          <p className="text-xs text-red-600 dark:text-red-400">Could not load tokens: {error}</p>
        ) : tokens.length === 0 ? (
          <div className="py-6 text-center space-y-2">
            <KeyRound className="w-8 h-8 mx-auto text-amber-600 dark:text-amber-400" />
            <p className="text-sm font-semibold">No tokens yet</p>
            <p className="text-xs text-zinc-600 dark:text-zinc-400 max-w-sm mx-auto">
              Create a token above for the <code>vault</code> CLI or browser extension. It will
              appear here with its scope, expiry, and last use so you can revoke it anytime.
            </p>
          </div>
        ) : (
          <ul className="divide-y divide-zinc-200 dark:divide-zinc-800" aria-label="Active tokens">
            {tokens.map((t) => (
              <li key={t.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-sm font-semibold truncate">{t.name}</p>
        <p className="text-xs text-zinc-600 dark:text-zinc-400">
                    <code>{t.token_prefix}...</code> · {t.scopes.join(", ")} · created {formatDate(t.created_at)} ·
                    expires {formatDate(t.expires_at)} · last used {t.last_used_at ? formatDate(t.last_used_at) : "never"}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => revokeToken(t)}
                  className="px-3 py-1.5 rounded-lg border border-red-300 dark:border-red-900 text-red-700 dark:text-red-400 text-xs font-semibold hover:bg-red-50 dark:hover:bg-red-950"
                >
                  Revoke
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
