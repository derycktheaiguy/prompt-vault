import React, { useEffect, useState, useCallback } from "react";
import DOMPurify from "dompurify";
import { marked } from "marked";
import { apiFetch, copyToClipboardWithFallback, setCsrfToken } from "./api";
import TokensPanel from "./components/TokensPanel";
import { PromptBuilderModal } from "./components/PromptBuilderModal";
import {
  Copy,
  Star,
  Folder,
  Inbox,
  Trash2,
  Plus,
  Search,
  Settings,
  Sun,
  Moon,
  Shield,
  Sparkles,
  Download,
  Upload,
  GitMerge,
  Swords,
  History,
  AlertTriangle,
  Check,
  Terminal,
  LogOut,
} from "lucide-react";

type ThemeMode = "dark" | "light" | "system";

export default function App() {
  const [needsSetup, setNeedsSetup] = useState<boolean | null>(null);
  const [user, setUser] = useState<any | null>(null);
  const [theme, setTheme] = useState<ThemeMode>(
    () => (localStorage.getItem("pv_theme") as ThemeMode) || "dark"
  );

  // Auth form
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [authError, setAuthError] = useState("");

  // Library state
  const [categories, setCategories] = useState<any[]>([]);
  const [prompts, setPrompts] = useState<any[]>([]);
  const [favorites, setFavorites] = useState<any[]>([]);
  const [suggestedFavorites, setSuggestedFavorites] = useState<any[]>([]);
  const [chains, setChains] = useState<any[]>([]);
  const [presets, setPresets] = useState<any[]>([]);
  const [profiles, setProfiles] = useState<any[]>([]);
  const [providers, setProviders] = useState<any[]>([]);
  const [policiesData, setPoliciesData] = useState<any>({ local_only_mode: false, policies: [] });

  // Active Navigation & Selection
  const [activeNav, setActiveNav] = useState<
    "favorites" | "all" | "inbox" | "chains" | "builder" | "arena" | "settings" | "trash"
  >("favorites");
  const [selectedCategoryId, setSelectedCategoryId] = useState<string | null>(null);
  const [selectedPrompt, setSelectedPrompt] = useState<any | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [semanticSearch, setSemanticSearch] = useState(false);
  const [copyProfile, setCopyProfile] = useState<string>("generic");
  const [rawView, setRawView] = useState<boolean>(false);

  // Fill & Copy Modal
  const [fillModalOpen, setFillModalOpen] = useState(false);
  const [fillValues, setFillValues] = useState<Record<string, string>>({});
  const [selectedPresetId, setSelectedPresetId] = useState("");

  // Create / Edit Prompt Modal
  const [editorOpen, setEditorOpen] = useState(false);
  const [editId, setEditId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editBody, setEditBody] = useState("");
  const [editCategory, setEditCategory] = useState("");
  const [editTags, setEditTags] = useState("");
  const [editWorksBest, setEditWorksBest] = useState("any");

  // Quick Capture & Import / Export Tray
  const [quickCaptureText, setQuickCaptureText] = useState("");
  const [selectedExportIds, setSelectedExportIds] = useState<string[]>([]);
  const [exportFormat, setExportFormat] = useState("json");
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);

  // Toast message
  const [toast, setToast] = useState<string | null>(null);
  const [lastCopyWarnings, setLastCopyWarnings] = useState<{
    lint: any[];
    secrets: any[];
    notes: any[];
  } | null>(null);

  // Settings new provider form
  const [newProvName, setNewProvName] = useState("");
  const [newProvType, setNewProvType] = useState("openai_compatible");
  const [newProvUrl, setNewProvUrl] = useState("http://host.docker.internal:11434/v1");
  const [newProvKey, setNewProvKey] = useState("");
  const [newProvOrigin, setNewProvOrigin] = useState("LOCAL");
  const [newProvLocal, setNewProvLocal] = useState(true);

  // Model Arena state
  const [arenaPromptId, setArenaPromptId] = useState<string>("");
  const [arenaSelectedModels, setArenaSelectedModels] = useState<
    Array<{ provider_id: string; model_id: string }>
  >([]);
  const [arenaInputs, setArenaInputs] = useState<Record<string, string>>({});
  const [arenaRun, setArenaRun] = useState<any | null>(null);
  const [arenaRunning, setArenaRunning] = useState(false);

  // Version History Diff Drawer state
  const [versionDrawerOpen, setVersionDrawerOpen] = useState(false);
  const [selectedVersionNum, setSelectedVersionNum] = useState<number | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 4000);
  }, []);

  // Theme application
  useEffect(() => {
    localStorage.setItem("pv_theme", theme);
    const isDark =
      theme === "dark" ||
      (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.classList.toggle("dark", isDark);
  }, [theme]);

  // Check initial auth status
  useEffect(() => {
    (async () => {
      try {
        const st = await apiFetch("/api/auth/status");
        setNeedsSetup(st.needs_setup);
        if (!st.needs_setup) {
          const me = await apiFetch("/api/auth/me");
          setUser(me.user);
          setCsrfToken(me.csrf_token);
          setCopyProfile(me.user.last_copy_profile || "generic");
        }
      } catch {
        setUser(null);
      }
    })();
  }, []);

  const loadWorkspaceData = useCallback(async () => {
    if (!user) return;
    try {
      const [cats, favData, chs, prs, profs, provs, pols] = await Promise.all([
        apiFetch("/api/categories"),
        apiFetch("/api/favorites"),
        apiFetch("/api/chains"),
        apiFetch("/api/presets"),
        apiFetch("/api/profiles"),
        apiFetch("/api/providers?include_blocked=true"),
        apiFetch("/api/policies"),
      ]);
      setCategories(cats);
      setFavorites(favData.favorites || []);
      setSuggestedFavorites(favData.suggested_favorites || []);
      setChains(chs);
      setPresets(prs);
      setProfiles(profs);
      setProviders(provs);
      setPoliciesData(pols);
    } catch (e: any) {
      console.error(e);
    }
  }, [user]);

  const loadPromptsList = useCallback(async () => {
    if (!user) return;
    const params = new URLSearchParams();
    if (searchQuery.trim()) {
      params.set("q", searchQuery.trim());
      if (semanticSearch) params.set("semantic", "true");
    }
    if (activeNav === "favorites") {
      params.set("favorites_only", "true");
    } else if (activeNav === "inbox") {
      params.set("view", "inbox");
    } else if (activeNav === "trash") {
      params.set("view", "trash");
    } else if (selectedCategoryId) {
      params.set("category_id", selectedCategoryId);
    }
    const list = await apiFetch(`/api/prompts?${params.toString()}`);
    setPrompts(list);
    if (list.length > 0 && !selectedPrompt) {
      const detail = await apiFetch(`/api/prompts/${list[0].id}`);
      setSelectedPrompt(detail);
    }
  }, [user, searchQuery, semanticSearch, activeNav, selectedCategoryId, selectedPrompt]);

  useEffect(() => {
    loadWorkspaceData();
  }, [loadWorkspaceData]);

  useEffect(() => {
    loadPromptsList();
  }, [loadPromptsList]);

  // Execute One-Click Copy
  const handleCopyPrompt = useCallback(
    async (promptId: string, varValues: Record<string, string> = {}, profileOverride?: string) => {
      try {
        const targetProf = profileOverride || copyProfile;
        const res = await apiFetch(`/api/prompts/${promptId}/copy`, {
          method: "POST",
          body: JSON.stringify({
            profile_id: targetProf,
            format: "plain",
            variable_values: varValues,
          }),
        });
        await copyToClipboardWithFallback(res.text);
        setLastCopyWarnings({
          lint: res.lint_issues || [],
          secrets: res.secret_findings || [],
          notes: res.settings_notes || [],
        });
        const warnCount = (res.lint_issues?.length || 0) + (res.secret_findings?.length || 0);
        showToast(
          warnCount > 0
            ? `Copied for ${res.vendor} (${warnCount} linter/scrubber notice${warnCount > 1 ? "s" : ""})`
            : `Copied "${res.title}" (${res.vendor})`
        );
        loadPromptsList();
      } catch (e: any) {
        showToast(`Copy failed: ${e.message}`);
      }
    },
    [copyProfile, showToast, loadPromptsList]
  );

  // Keyboard shortcuts: Ctrl+K / Cmd+K Command Palette & Alt+1..Alt+9 Favorite slots
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandPaletteOpen((prev) => !prev);
      }
      if (e.altKey && /^[1-9]$/.test(e.key)) {
        e.preventDefault();
        const slot = parseInt(e.key, 10);
        const fav = favorites.find((f) => f.shortcut_slot === slot) || favorites[slot - 1];
        if (fav) {
          handleCopyPrompt(fav.id);
        } else {
          showToast(`No favorite assigned to Alt+${slot}`);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [favorites, handleCopyPrompt, showToast]);

  // Setup or Login submit
  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError("");
    try {
      const endpoint = needsSetup ? "/api/auth/setup" : "/api/auth/login";
      const res = await apiFetch(endpoint, {
        method: "POST",
        body: JSON.stringify({ email, password, totp_code: totpCode || undefined }),
      });
      setUser(res.user);
      setCsrfToken(res.csrf_token);
      setNeedsSetup(false);
      showToast(needsSetup ? "Welcome to Prompt Vault! Admin account created." : "Signed in.");
    } catch (err: any) {
      setAuthError(err.message);
    }
  };

  if (needsSetup === null) {
    return (
      <div className="min-h-screen flex items-center justify-center font-mono text-sm">
        Initializing Prompt Vault...
      </div>
    );
  }

  if (needsSetup || !user) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4 bg-[#141416] text-zinc-100">
        <div className="w-full max-w-md bg-zinc-900 border border-zinc-800 rounded-xl p-8 shadow-2xl space-y-6">
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-amber-500">Prompt Vault</h1>
              <p className="text-xs text-zinc-400 mt-1">
                {needsSetup
                  ? "First-Run Setup Wizard: Create your Owner Admin account & initialize encryption."
                  : "Sign in to your self-hosted Prompt Vault"}
              </p>
            </div>
            <Shield className="w-8 h-8 text-amber-500" />
          </div>

          {authError && (
            <div className="p-3 rounded bg-red-500/10 border border-red-500/40 text-xs text-red-300">
              {authError}
            </div>
          )}

          <form onSubmit={handleAuthSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider mb-1">
                Email Address
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="admin@yourdomain.local"
                className="w-full p-2.5 rounded bg-zinc-950 border border-zinc-700 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider mb-1">
                Password (Argon2id)
              </label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Minimum 8 characters"
                className="w-full p-2.5 rounded bg-zinc-950 border border-zinc-700 text-sm"
              />
            </div>
            {!needsSetup && (
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider mb-1">
                  2FA TOTP Code (if enabled)
                </label>
                <input
                  type="text"
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value)}
                  placeholder="6-digit authenticator code"
                  className="w-full p-2.5 rounded bg-zinc-950 border border-zinc-700 text-sm font-mono"
                />
              </div>
            )}
            <button
              type="submit"
              className="w-full py-3 rounded bg-amber-600 hover:bg-amber-500 text-white font-bold text-sm transition"
            >
              {needsSetup ? "Initialize Vault & Create Admin" : "Sign In"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  const sanitizedHtml = (md: string) => {
    const rawHtml = marked.parse(md || "", { async: false }) as string;
    return DOMPurify.sanitize(rawHtml);
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#faf8f5] text-zinc-900 dark:bg-[#141416] dark:text-zinc-100">
      {/* Top Header */}
      <header className="h-14 border-b border-zinc-200 dark:border-zinc-800 px-4 flex items-center justify-between bg-white/80 dark:bg-zinc-900/80 backdrop-blur sticky top-0 z-30">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2 font-bold text-lg tracking-tight">
            <span className="w-3 h-3 rounded-full bg-amber-500 inline-block" />
            <span>Prompt Vault</span>
          </div>
          {policiesData.local_only_mode && (
            <span className="px-2.5 py-0.5 rounded-full text-xs font-mono font-semibold bg-emerald-500/20 text-emerald-400 border border-emerald-500/30">
              LOCAL ONLY MODE
            </span>
          )}
        </div>

        {/* Universal Search Bar */}
        <div className="flex-1 max-w-xl mx-4 flex items-center gap-2">
          <div className="relative flex-1">
            <Search className="w-4 h-4 absolute left-3 top-2.5 text-zinc-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search prompts, tags, summaries... (Ctrl+K)"
              className="w-full pl-9 pr-16 py-1.5 rounded-lg bg-zinc-100 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-800 text-sm"
            />
            <button
              type="button"
              onClick={() => setSemanticSearch((s) => !s)}
              title="Toggle Semantic Vector Search"
              className={`absolute right-1.5 top-1 px-2 py-0.5 rounded text-[11px] font-mono ${
                semanticSearch
                  ? "bg-amber-600 text-white"
                  : "bg-zinc-200 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-400"
              }`}
            >
              Vector
            </button>
          </div>
        </div>

        {/* Right Actions */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setEditId(null);
              setEditTitle("");
              setEditBody("");
              setEditTags("");
              setEditorOpen(true);
            }}
            className="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold flex items-center gap-1.5"
          >
            <Plus className="w-4 h-4" />
            New Prompt
          </button>

          <button
            type="button"
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            className="p-2 rounded-lg border border-zinc-300 dark:border-zinc-800 hover:bg-zinc-100 dark:hover:bg-zinc-800"
            title="Toggle Dark / Light Theme"
          >
            {theme === "dark" ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
          </button>

          <button
            type="button"
            onClick={async () => {
              await apiFetch("/api/auth/logout", { method: "POST" });
              setUser(null);
            }}
            className="p-2 rounded-lg border border-zinc-300 dark:border-zinc-800 hover:bg-zinc-100 dark:hover:bg-zinc-800"
            title="Sign Out"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </header>

      {/* Toast Notification */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 px-4 py-3 rounded-lg bg-zinc-900 text-white border border-amber-500 shadow-xl flex items-center gap-2 text-sm">
          <Check className="w-4 h-4 text-amber-400" />
          <span>{toast}</span>
        </div>
      )}

      {/* Three-Panel Desktop Workspace */}
      <div className="flex-1 flex overflow-hidden">
        {/* LEFT PANEL: Favorites & Category Tree Sidebar */}
        <aside className="w-64 border-r border-zinc-200 dark:border-zinc-800 bg-white/50 dark:bg-zinc-900/50 p-3 flex flex-col justify-between overflow-y-auto">
          <div className="space-y-5">
            {/* Primary Navigation */}
            <div className="space-y-1">
              <button
                type="button"
                onClick={() => {
                  setActiveNav("favorites");
                  setSelectedCategoryId(null);
                }}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "favorites"
                    ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                    : "hover:bg-zinc-100 dark:hover:bg-zinc-800"
                }`}
              >
                <span className="flex items-center gap-2">
                  <Star className="w-4 h-4 text-amber-500 fill-amber-500" />
                  Favorites (Alt+1..9)
                </span>
                <span className="font-mono">{favorites.length}</span>
              </button>

              <button
                type="button"
                onClick={() => {
                  setActiveNav("all");
                  setSelectedCategoryId(null);
                }}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "all" && !selectedCategoryId
                    ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                    : "hover:bg-zinc-100 dark:hover:bg-zinc-800"
                }`}
              >
                <span className="flex items-center gap-2">
                  <Folder className="w-4 h-4" />
                  All Prompts
                </span>
              </button>

              <button
                type="button"
                onClick={() => {
                  setActiveNav("inbox");
                  setSelectedCategoryId(null);
                }}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "inbox"
                    ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                    : "hover:bg-zinc-100 dark:hover:bg-zinc-800"
                }`}
              >
                <span className="flex items-center gap-2">
                  <Inbox className="w-4 h-4 text-amber-500" />
                  Inbox &amp; Auto-File
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveNav("builder")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "builder"
                    ? "bg-lime-500/20 text-lime-600 dark:text-lime-400"
                    : "hover:bg-zinc-100 dark:hover:bg-zinc-800"
                }`}
              >
                <span className="flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-lime-500" />
                  Prompt Builder
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveNav("chains")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "chains"
                    ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                    : "hover:bg-zinc-100 dark:hover:bg-zinc-800"
                }`}
              >
                <span className="flex items-center gap-2">
                  <GitMerge className="w-4 h-4" />
                  Lego Brick Chains
                </span>
                <span className="font-mono">{chains.length}</span>
              </button>

              <button
                type="button"
                onClick={() => setActiveNav("arena")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "arena"
                    ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                    : "hover:bg-zinc-100 dark:hover:bg-zinc-800"
                }`}
              >
                <span className="flex items-center gap-2">
                  <Swords className="w-4 h-4" />
                  Model Arena
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveNav("settings")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "settings"
                    ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                    : "hover:bg-zinc-100 dark:hover:bg-zinc-800"
                }`}
              >
                <span className="flex items-center gap-2">
                  <Settings className="w-4 h-4" />
                  Providers &amp; Security
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveNav("trash")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "trash"
                    ? "bg-red-500/15 text-red-400"
                    : "hover:bg-zinc-100 dark:hover:bg-zinc-800"
                }`}
              >
                <span className="flex items-center gap-2">
                  <Trash2 className="w-4 h-4" />
                  Trash (30d)
                </span>
              </button>
            </div>

            {/* Quick Capture Box to Inbox */}
            <div className="p-2.5 rounded-lg bg-zinc-100 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 space-y-2">
              <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-500">
                Quick Capture to Inbox
              </div>
              <textarea
                rows={2}
                value={quickCaptureText}
                onChange={(e) => setQuickCaptureText(e.target.value)}
                placeholder="Paste any raw prompt here..."
                className="w-full p-2 rounded bg-white dark:bg-zinc-900 border border-zinc-300 dark:border-zinc-800 text-xs font-mono"
              />
              <button
                type="button"
                onClick={async () => {
                  if (!quickCaptureText.trim()) return;
                  const created = await apiFetch("/api/inbox/capture", {
                    method: "POST",
                    body: JSON.stringify({ text: quickCaptureText, run_auto_file: true }),
                  });
                  setQuickCaptureText("");
                  setActiveNav("inbox");
                  setSelectedPrompt(created);
                  loadPromptsList();
                  loadWorkspaceData();
                  showToast("Captured to Inbox with Librarian suggestion!");
                }}
                className="w-full py-1.5 rounded bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold"
              >
                Send to Inbox
              </button>
            </div>

            {/* Categories Tree */}
            <div>
              <div className="px-2 mb-1.5 text-[11px] font-bold uppercase tracking-wider text-zinc-400">
                Categories ({categories.length})
              </div>
              <div className="space-y-0.5">
                {categories.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => {
                      setActiveNav("all");
                      setSelectedCategoryId(c.id);
                    }}
                    className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded text-xs transition ${
                      selectedCategoryId === c.id
                        ? "bg-amber-500/20 text-amber-500 font-bold"
                        : "hover:bg-zinc-100 dark:hover:bg-zinc-800 text-zinc-600 dark:text-zinc-300"
                    }`}
                  >
                    <span className="truncate">{c.name}</span>
                    <span className="text-[11px] font-mono text-zinc-400">{c.prompt_count}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Selection Export Tray (Section 6.3a) */}
          <div className="mt-4 pt-3 border-t border-zinc-200 dark:border-zinc-800 space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold">Export Tray</span>
              <span className="font-mono text-amber-500">
                {selectedExportIds.length ? `${selectedExportIds.length} picked` : "Whole Library"}
              </span>
            </div>
            <div className="flex gap-1.5">
              <select
                value={exportFormat}
                onChange={(e) => setExportFormat(e.target.value)}
                className="flex-1 p-1.5 rounded bg-zinc-100 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-800 text-xs"
              >
                <option value="json">JSON (Full)</option>
                <option value="markdown_zip">Markdown ZIP</option>
                <option value="markdown_single">Single .md</option>
                <option value="csv">CSV</option>
              </select>
              <button
                type="button"
                onClick={async () => {
                  const selection =
                    selectedExportIds.length > 0
                      ? { mode: "ids", prompt_ids: selectedExportIds }
                      : { mode: "all" };
                  const resp = await fetch("/api/export", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    credentials: "include",
                    body: JSON.stringify({
                      selection,
                      format: exportFormat,
                      options: { profile_id: copyProfile },
                    }),
                  });
                  const blob = await resp.blob();
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement("a");
                  a.href = url;
                  a.download = `prompt-vault-export.${
                    exportFormat === "markdown_zip"
                      ? "zip"
                      : exportFormat === "markdown_single"
                      ? "md"
                      : exportFormat
                  }`;
                  a.click();
                  showToast("Export downloaded (Secret Scrubber verified).");
                }}
                className="px-2.5 py-1.5 rounded bg-teal-600 hover:bg-teal-500 text-white text-xs font-bold flex items-center gap-1"
              >
                <Download className="w-3.5 h-3.5" />
                Export
              </button>
            </div>
          </div>
        </aside>

        {/* CENTER & RIGHT PANELS depending on activeNav */}
        {activeNav === "builder" ? (
          <main className="flex-1 overflow-y-auto p-6 max-w-5xl mx-auto">
            <PromptBuilderModal
              categories={categories}
              lastCopyProfile={copyProfile}
              onPromptSaved={() => {
                loadPromptsList();
                loadWorkspaceData();
              }}
              showToast={showToast}
            />
          </main>
        ) : activeNav === "chains" ? (
          <main className="flex-1 overflow-y-auto p-6 space-y-6">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-xl font-bold">Lego Brick Content Systems &amp; Chains</h2>
                <p className="text-xs text-zinc-500">
                  Multi-step ordered prompt systems with input/output handoff notes. Copy an entire
                  chain with one click.
                </p>
              </div>
            </div>
            <div className="grid grid-cols-1 gap-6">
              {chains.map((ch) => (
                <div
                  key={ch.id}
                  className="p-5 rounded-xl border border-zinc-300 dark:border-zinc-800 bg-white dark:bg-zinc-900 space-y-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="text-lg font-bold text-amber-500">{ch.name}</h3>
                      <p className="text-xs text-zinc-400">{ch.description}</p>
                    </div>
                    <button
                      type="button"
                      onClick={async () => {
                        const res = await apiFetch(`/api/chains/${ch.id}/copy`, {
                          method: "POST",
                          body: JSON.stringify({ profile_id: copyProfile }),
                        });
                        await copyToClipboardWithFallback(res.text);
                        showToast(`Copied all ${res.step_count} steps of "${ch.name}"!`);
                      }}
                      className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold flex items-center gap-1.5"
                    >
                      <Copy className="w-4 h-4" />
                      Copy Entire Chain ({copyProfile})
                    </button>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                    {ch.steps.map((st: any) => (
                      <div
                        key={st.id}
                        className="p-3 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 flex flex-col justify-between space-y-2"
                      >
                        <div>
                          <div className="text-[11px] font-mono font-bold text-amber-500 uppercase">
                            Step {st.step_number}
                          </div>
                          <div className="font-semibold text-xs mt-0.5">{st.prompt.title}</div>
                          <p className="text-[11px] text-zinc-500 mt-1 line-clamp-2">
                            {st.prompt.summary}
                          </p>
                        </div>
                        <div className="space-y-2 pt-2 border-t border-zinc-200 dark:border-zinc-800">
                          <div className="text-[10px] font-mono text-teal-500">
                            Handoff: {st.handoff_note}
                          </div>
                          <button
                            type="button"
                            onClick={() => handleCopyPrompt(st.prompt.id)}
                            className="w-full py-1 rounded bg-zinc-200 dark:bg-zinc-800 hover:bg-amber-600 hover:text-white text-xs font-semibold transition"
                          >
                            Copy Step {st.step_number}
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </main>
        ) : activeNav === "settings" ? (
          <main className="flex-1 overflow-y-auto p-6 space-y-8 max-w-5xl">
            <div>
              <h2 className="text-xl font-bold">Universal Provider Layer, Policy &amp; Security</h2>
              <p className="text-xs text-zinc-500">
                Manage OpenAI-compatible and Ollama native endpoints, Local Only Mode, and country/vendor policies.
              </p>
            </div>

            <TokensPanel userRole={user?.role} showToast={showToast} />

            {/* Policy Presets & Local Only Mode */}
            <div className="p-5 rounded-xl border border-zinc-300 dark:border-zinc-800 bg-white dark:bg-zinc-900 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h3 className="font-bold text-sm">Local Only Mode (Air-Gapped / Zero Cloud Egress)</h3>
                  <p className="text-xs text-zinc-500">
                    One switch that blocks every cloud LLM provider across Auto-File, Builder, Arena, and fallback chains.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    const nextState = !policiesData.local_only_mode;
                    await apiFetch("/api/settings/local_only_mode", {
                      method: "PUT",
                      body: JSON.stringify({ value: { enabled: nextState } }),
                    });
                    loadWorkspaceData();
                    showToast(`Local Only Mode ${nextState ? "ENABLED" : "DISABLED"}`);
                  }}
                  className={`px-4 py-2 rounded-lg text-xs font-bold ${
                    policiesData.local_only_mode
                      ? "bg-emerald-600 text-white"
                      : "bg-zinc-200 dark:bg-zinc-800"
                  }`}
                >
                  {policiesData.local_only_mode ? "Local Only: ON" : "Local Only: OFF"}
                </button>
              </div>

              <div className="border-t border-zinc-200 dark:border-zinc-800 pt-4">
                <div className="text-xs font-bold uppercase tracking-wider mb-2">
                  Provider Policy Presets
                </div>
                <div className="flex flex-wrap gap-2">
                  {[
                    { key: "all_providers", label: "All providers" },
                    { key: "us_frontier_only", label: "US frontier only (OpenAI, Anthropic, Google + Local)" },
                    { key: "local_only", label: "Local only" },
                  ].map((pr) => {
                    const activePol = policiesData.policies?.find((p: any) => p.is_active);
                    const isCurrent = activePol?.name?.toLowerCase().startsWith(pr.label.split(" (")[0].toLowerCase());
                    return (
                      <button
                        key={pr.key}
                        type="button"
                        onClick={async () => {
                          await apiFetch("/api/policies/activate", {
                            method: "POST",
                            body: JSON.stringify({ preset_key: pr.key }),
                          });
                          loadWorkspaceData();
                          showToast(`Activated policy: ${pr.label}`);
                        }}
                        className={`px-3 py-2 rounded-lg text-xs font-semibold border ${
                          isCurrent
                            ? "bg-amber-600 text-white border-amber-600"
                            : "border-zinc-300 dark:border-zinc-700"
                        }`}
                      >
                        {pr.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            {/* Add Provider Form */}
            <div className="p-5 rounded-xl border border-zinc-300 dark:border-zinc-800 bg-white dark:bg-zinc-900 space-y-4">
              <h3 className="font-bold text-sm">Add LLM Provider</h3>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <input
                  type="text"
                  value={newProvName}
                  onChange={(e) => setNewProvName(e.target.value)}
                  placeholder="Provider Name (e.g. Ollama Local)"
                  className="p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs"
                />
                <select
                  value={newProvType}
                  onChange={(e) => setNewProvType(e.target.value)}
                  className="p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs"
                >
                  <option value="openai_compatible">OpenAI-Compatible (/v1)</option>
                  <option value="ollama_native">Ollama Native (/api)</option>
                </select>
                <input
                  type="text"
                  value={newProvUrl}
                  onChange={(e) => setNewProvUrl(e.target.value)}
                  placeholder="Base URL (https://...)"
                  className="p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs font-mono"
                />
                <input
                  type="password"
                  value={newProvKey}
                  onChange={(e) => setNewProvKey(e.target.value)}
                  placeholder="API Key (AES-256-GCM encrypted at rest)"
                  className="p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs"
                />
                <input
                  type="text"
                  value={newProvOrigin}
                  onChange={(e) => setNewProvOrigin(e.target.value)}
                  placeholder="Origin (US, LOCAL, CN, EU)"
                  className="p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs font-mono"
                />
                <label className="flex items-center gap-2 text-xs">
                  <input
                    type="checkbox"
                    checked={newProvLocal}
                    onChange={(e) => setNewProvLocal(e.target.checked)}
                  />
                  Is Local Host Provider
                </label>
              </div>
              <button
                type="button"
                onClick={async () => {
                  try {
                    await apiFetch("/api/providers", {
                      method: "POST",
                      body: JSON.stringify({
                        name: newProvName,
                        type: newProvType,
                        base_url: newProvUrl,
                        api_key: newProvKey || undefined,
                        origin: newProvOrigin,
                        is_local: newProvLocal,
                      }),
                    });
                    setNewProvName("");
                    setNewProvKey("");
                    loadWorkspaceData();
                    showToast("Provider saved with encrypted key.");
                  } catch (e: any) {
                    showToast(`Error: ${e.message}`);
                  }
                }}
                className="px-4 py-2 rounded bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold"
              >
                Save Provider
              </button>

              {/* Configured Providers Table */}
              <div className="space-y-2 pt-3">
                {providers.map((p) => (
                  <div
                    key={p.id}
                    className="p-3 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 flex flex-wrap items-center justify-between gap-2 text-xs"
                  >
                    <div>
                      <span className="font-bold">{p.name}</span>{" "}
                      <span className="font-mono text-zinc-400">({p.type})</span>{" "}
                      <span className="px-1.5 py-0.5 rounded bg-zinc-200 dark:bg-zinc-800 font-mono">
                        Origin: {p.origin}
                      </span>{" "}
                      {p.api_key_masked && (
                        <span className="font-mono text-emerald-500">Key: {p.api_key_masked}</span>
                      )}
                      <div className="text-[11px] font-mono text-zinc-500">{p.base_url}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`px-2 py-0.5 rounded font-mono ${
                          p.allowed_by_policy
                            ? "bg-emerald-500/20 text-emerald-400"
                            : "bg-red-500/20 text-red-400"
                        }`}
                      >
                        {p.allowed_by_policy ? "Allowed" : "Blocked by Policy"}
                      </span>
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            const res = await apiFetch(`/api/providers/${p.id}/test`, {
                              method: "POST",
                            });
                            showToast(
                              `Connected to ${p.name}! Loaded ${res.model_count} live models (${res.latency_ms}ms).`
                            );
                            loadWorkspaceData();
                          } catch (e: any) {
                            showToast(`Test failed: ${e.message}`);
                          }
                        }}
                        className="px-2.5 py-1 rounded bg-zinc-200 dark:bg-zinc-800 hover:bg-amber-600 hover:text-white font-semibold"
                      >
                        Test Connection
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </main>
        ) : activeNav === "arena" ? (
          <main className="flex-1 overflow-y-auto p-6 space-y-6 max-w-6xl">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-xl font-bold flex items-center gap-2">
                  <Swords className="w-5 h-5 text-amber-500" />
                  Model Arena (Side-by-Side Comparison)
                </h2>
                <p className="text-xs text-zinc-500">
                  Run one prompt across 2 or 3 allowed models in parallel, compare latency/tokens/cost, and vote a winner to update &ldquo;Works best on&rdquo;.
                </p>
              </div>
            </div>

            <div className="p-5 rounded-xl border border-zinc-300 dark:border-zinc-800 bg-white dark:bg-zinc-900 space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-bold uppercase tracking-wider mb-1">
                    1. Select Prompt
                  </label>
                  <select
                    value={arenaPromptId || selectedPrompt?.id || ""}
                    onChange={(e) => {
                      setArenaPromptId(e.target.value);
                      setArenaInputs({});
                    }}
                    className="w-full p-2.5 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs"
                  >
                    <option value="">Choose a prompt...</option>
                    {prompts.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.title} ({p.category_name})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-bold uppercase tracking-wider mb-1">
                    2. Pick 2–3 Allowed Models ({arenaSelectedModels.length}/3 selected)
                  </label>
                  <div className="max-h-36 overflow-y-auto p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 space-y-1.5 text-xs">
                    {providers.filter((p) => p.allowed_by_policy).length === 0 ? (
                      <div className="text-zinc-500">
                        No allowed providers configured. Add and test a provider in Settings first.
                      </div>
                    ) : (
                      providers
                        .filter((p) => p.allowed_by_policy)
                        .map((prov) =>
                          (prov.cached_models || []).map((mId: string) => {
                            const checked = arenaSelectedModels.some(
                              (x) => x.provider_id === prov.id && x.model_id === mId
                            );
                            return (
                              <label key={`${prov.id}:${mId}`} className="flex items-center gap-2 cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={(e) => {
                                    if (e.target.checked) {
                                      if (arenaSelectedModels.length >= 3) {
                                        showToast("Select at most 3 models for Arena.");
                                        return;
                                      }
                                      setArenaSelectedModels((prev) => [
                                        ...prev,
                                        { provider_id: prov.id, model_id: mId },
                                      ]);
                                    } else {
                                      setArenaSelectedModels((prev) =>
                                        prev.filter(
                                          (x) => !(x.provider_id === prov.id && x.model_id === mId)
                                        )
                                      );
                                    }
                                  }}
                                />
                                <span className="font-mono">{mId}</span>
                                <span className="text-zinc-400">({prov.name})</span>
                              </label>
                            );
                          })
                        )
                    )}
                  </div>
                </div>
              </div>

              {(() => {
                const targetP = prompts.find((p) => p.id === (arenaPromptId || selectedPrompt?.id));
                if (!targetP || !targetP.variables?.length) return null;
                return (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-zinc-200 dark:border-zinc-800">
                    {targetP.variables.map((v: any) => (
                      <div key={v.name}>
                        <label className="block text-[11px] font-mono font-bold mb-1">
                          [{v.label}]
                        </label>
                        <input
                          type="text"
                          value={arenaInputs[v.label] || ""}
                          onChange={(e) =>
                            setArenaInputs((prev) => ({ ...prev, [v.label]: e.target.value }))
                          }
                          placeholder={`Value for ${v.label}`}
                          className="w-full p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs font-mono"
                        />
                      </div>
                    ))}
                  </div>
                );
              })()}

              <button
                type="button"
                disabled={arenaRunning || arenaSelectedModels.length === 0}
                onClick={async () => {
                  const targetId = arenaPromptId || selectedPrompt?.id;
                  if (!targetId) {
                    showToast("Please select a prompt first.");
                    return;
                  }
                  setArenaRunning(true);
                  try {
                    const res = await apiFetch("/api/arena/run", {
                      method: "POST",
                      body: JSON.stringify({
                        prompt_id: targetId,
                        models: arenaSelectedModels,
                        inputs: arenaInputs,
                      }),
                    });
                    setArenaRun(res);
                    showToast("Arena comparison complete!");
                  } catch (e: any) {
                    showToast(`Arena failed: ${e.message}`);
                  } finally {
                    setArenaRunning(false);
                  }
                }}
                className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 disabled:opacity-50 text-white text-xs font-bold"
              >
                {arenaRunning ? "Running Models in Parallel..." : "Run Arena Comparison"}
              </button>
            </div>

            {arenaRun && (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {(arenaRun.results || []).map((res: any) => (
                  <div
                    key={res.id}
                    className={`p-4 rounded-xl border bg-white dark:bg-zinc-900 flex flex-col justify-between space-y-3 ${
                      res.winner
                        ? "border-amber-500 ring-2 ring-amber-500/30"
                        : "border-zinc-300 dark:border-zinc-800"
                    }`}
                  >
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-bold text-xs text-amber-500">
                          {res.model_id}
                        </span>
                        {res.winner && (
                          <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-400 text-[10px] font-bold">
                            WINNER
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] font-mono text-zinc-400">
                        {res.latency_ms}ms | {res.tokens_in} in / {res.tokens_out} out | $
                        {res.cost_estimate}
                      </div>
                      <pre className="p-3 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 text-xs font-mono whitespace-pre-wrap max-h-72 overflow-y-auto">
                        {res.output}
                      </pre>
                    </div>
                    <button
                      type="button"
                      onClick={async () => {
                        const updated = await apiFetch(`/api/arena/${arenaRun.id}/vote`, {
                          method: "POST",
                          body: JSON.stringify({
                            winner_result_id: res.id,
                            ratings: { [res.id]: 5 },
                          }),
                        });
                        setArenaRun((prev: any) =>
                          prev
                            ? {
                                ...prev,
                                winner_model_id: updated.winner_model_id,
                                results: prev.results.map((r: any) => ({
                                  ...r,
                                  winner: r.id === res.id,
                                })),
                              }
                            : prev
                        );
                        loadPromptsList();
                        showToast(`Voted ${res.model_id} as winner! Updated "Works best on".`);
                      }}
                      className="w-full py-1.5 rounded bg-zinc-200 dark:bg-zinc-800 hover:bg-amber-600 hover:text-white text-xs font-bold transition"
                    >
                      Pick Winner (5★)
                    </button>
                  </div>
                ))}
              </div>
            )}
          </main>
        ) : (
          <>
            {/* CENTER PANEL: Prompt List */}
            <section className="w-80 border-r border-zinc-200 dark:border-zinc-800 flex flex-col overflow-y-auto bg-white/30 dark:bg-zinc-900/20">
              {activeNav === "favorites" && suggestedFavorites.length > 0 && (
                <div className="p-2.5 bg-amber-500/10 border-b border-amber-500/20 space-y-1">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-amber-500">
                    Suggested Favorites (Copied often)
                  </div>
                  {suggestedFavorites.map((sf) => (
                    <div key={sf.id} className="flex items-center justify-between text-xs">
                      <span className="truncate">{sf.title}</span>
                      <button
                        type="button"
                        onClick={async () => {
                          await apiFetch(`/api/favorites/${sf.id}`, {
                            method: "POST",
                            body: JSON.stringify({}),
                          });
                          loadWorkspaceData();
                          loadPromptsList();
                        }}
                        className="text-amber-500 font-bold hover:underline"
                      >
                        + Star
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {prompts.length === 0 ? (
                <div className="p-8 text-center space-y-3 text-zinc-500">
                  <p className="text-sm font-medium">No prompts in this view yet.</p>
                  <p className="text-xs">
                    Paste your first prompt into the Quick Capture box on the left or click{" "}
                    <strong>New Prompt</strong>.
                  </p>
                </div>
              ) : (
                <div className="divide-y divide-zinc-200 dark:divide-zinc-800">
                  {prompts.map((p) => (
                    <div
                      key={p.id}
                      onClick={async () => {
                        const detail = await apiFetch(`/api/prompts/${p.id}`);
                        setSelectedPrompt(detail);
                      }}
                      className={`p-3.5 cursor-pointer transition hover:bg-zinc-100 dark:hover:bg-zinc-800/60 ${
                        selectedPrompt?.id === p.id
                          ? "bg-amber-500/10 border-l-4 border-l-amber-500"
                          : ""
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <input
                            type="checkbox"
                            checked={selectedExportIds.includes(p.id)}
                            onClick={(e) => e.stopPropagation()}
                            onChange={(e) => {
                              setSelectedExportIds((prev) =>
                                e.target.checked
                                  ? [...prev, p.id]
                                  : prev.filter((id) => id !== p.id)
                              );
                            }}
                          />
                          <h4 className="font-semibold text-xs truncate">{p.title}</h4>
                        </div>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            if (p.variables && p.variables.length > 0) {
                              setSelectedPrompt(p);
                              setFillValues({});
                              setFillModalOpen(true);
                            } else {
                              handleCopyPrompt(p.id);
                            }
                          }}
                          className="px-2 py-0.5 rounded bg-amber-600 hover:bg-amber-500 text-white text-[11px] font-bold shrink-0"
                        >
                          {p.variables?.length ? "Fill & Copy" : "Copy"}
                        </button>
                      </div>
                      <p className="text-[11px] text-zinc-500 dark:text-zinc-400 mt-1 line-clamp-2">
                        {p.summary || p.body}
                      </p>
                      <div className="flex flex-wrap items-center gap-1.5 mt-2">
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-zinc-200 dark:bg-zinc-800 font-mono">
                          {p.category_name}
                        </span>
                        {p.shortcut_slot && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-400 font-mono">
                            Alt+{p.shortcut_slot}
                          </span>
                        )}
                        {p.variables?.length > 0 && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-teal-500/20 text-teal-400 font-mono">
                            {p.variables.length} vars
                          </span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* RIGHT PANEL: Prompt Detail, Copy For Selector, Linter, Versions & Cost Preview */}
            <main className="flex-1 overflow-y-auto p-6">
              {!selectedPrompt ? (
                <div className="h-full flex items-center justify-center text-zinc-400 text-sm">
                  Select a prompt to inspect, format for Claude/ChatGPT/Gemini, or copy.
                </div>
              ) : (
                <div className="max-w-4xl mx-auto space-y-6">
                  {/* Top Bar: Title, Star, Copy For Profile Selector, Primary Copy Button */}
                  <div className="flex flex-wrap items-start justify-between gap-4 border-b border-zinc-200 dark:border-zinc-800 pb-4">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={async () => {
                            if (selectedPrompt.is_favorite) {
                              await apiFetch(`/api/favorites/${selectedPrompt.id}`, {
                                method: "DELETE",
                              });
                            } else {
                              await apiFetch(`/api/favorites/${selectedPrompt.id}`, {
                                method: "POST",
                                body: JSON.stringify({}),
                              });
                            }
                            const updated = await apiFetch(`/api/prompts/${selectedPrompt.id}`);
                            setSelectedPrompt(updated);
                            loadWorkspaceData();
                            loadPromptsList();
                          }}
                          className="p-1 rounded hover:bg-zinc-200 dark:hover:bg-zinc-800"
                        >
                          <Star
                            className={`w-5 h-5 ${
                              selectedPrompt.is_favorite
                                ? "text-amber-500 fill-amber-500"
                                : "text-zinc-400"
                            }`}
                          />
                        </button>
                        <h2 className="text-xl font-bold">{selectedPrompt.title}</h2>
                      </div>
                      <p className="text-xs text-zinc-500">{selectedPrompt.summary}</p>
                    </div>

                    {/* Copy For Profile Selector + One-Click Copy + Fill & Copy */}
                    <div className="flex flex-wrap items-center gap-2">
                      <div className="flex items-center rounded-lg border border-zinc-300 dark:border-zinc-700 overflow-hidden text-xs">
                        <span className="px-2.5 py-1.5 bg-zinc-100 dark:bg-zinc-800 font-semibold">
                          Copy for:
                        </span>
                        <select
                          value={copyProfile}
                          onChange={(e) => setCopyProfile(e.target.value)}
                          className="px-2.5 py-1.5 bg-white dark:bg-zinc-900 font-mono font-bold focus:outline-none"
                        >
                          <option value="generic">Generic</option>
                          <option value="claude">Claude (XML)</option>
                          <option value="chatgpt">ChatGPT (MD + XML)</option>
                          <option value="gemini">Gemini (Consistent XML)</option>
                        </select>
                      </div>

                      {selectedPrompt.variables?.length > 0 && (
                        <button
                          type="button"
                          onClick={() => {
                            setFillValues({});
                            setFillModalOpen(true);
                          }}
                          className="px-3.5 py-2 rounded-lg bg-teal-600 hover:bg-teal-500 text-white text-xs font-bold"
                        >
                          Fill &amp; Copy ({selectedPrompt.variables.length})
                        </button>
                      )}

                      <button
                        type="button"
                        onClick={() => handleCopyPrompt(selectedPrompt.id)}
                        className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold flex items-center gap-1.5 shadow"
                      >
                        <Copy className="w-4 h-4" />
                        Copy Now
                      </button>
                    </div>
                  </div>

                  {/* Inbox Librarian Auto-File Suggestion Card */}
                  {selectedPrompt.status === "inbox" && selectedPrompt.filing_suggestion && (
                    <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold uppercase tracking-wider text-amber-400 flex items-center gap-1.5">
                          <Sparkles className="w-4 h-4" />
                          Librarian Auto-File Suggestion (Confidence:{" "}
                          {Math.round((selectedPrompt.filing_suggestion.confidence || 0.85) * 100)}%)
                        </span>
                        <button
                          type="button"
                          onClick={async () => {
                            const updated = await apiFetch(
                              `/api/librarian/auto-file/${selectedPrompt.id}/accept`,
                              {
                                method: "POST",
                                body: JSON.stringify({}),
                              }
                            );
                            setSelectedPrompt(updated);
                            loadPromptsList();
                            loadWorkspaceData();
                            showToast("Librarian filing suggestion accepted!");
                          }}
                          className="px-3 py-1 rounded bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold"
                        >
                          Accept &amp; File
                        </button>
                      </div>
                      <div className="text-xs space-y-1">
                        <div>
                          <strong>Suggested Category:</strong>{" "}
                          {selectedPrompt.filing_suggestion.category} |{" "}
                          <strong>Tags:</strong>{" "}
                          {(selectedPrompt.filing_suggestion.tags || []).join(", ")}
                        </div>
                        <div className="text-zinc-400">
                          <strong>Reason:</strong> {selectedPrompt.filing_suggestion.reason}
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Linter & Scrubber Notices from Last Copy */}
                  {lastCopyWarnings &&
                    (lastCopyWarnings.lint.length > 0 ||
                      lastCopyWarnings.secrets.length > 0 ||
                      lastCopyWarnings.notes.length > 0) && (
                      <div className="p-3.5 rounded-lg bg-zinc-100 dark:bg-zinc-900 border border-zinc-300 dark:border-zinc-800 space-y-2 text-xs">
                        {lastCopyWarnings.secrets.map((s) => (
                          <div key={s.id} className="text-red-400 flex items-center gap-2">
                            <AlertTriangle className="w-4 h-4 shrink-0" />
                            <span>
                              <strong>Secret Scrubber ({s.label}):</strong> Found{" "}
                              <code>{s.masked}</code>
                            </span>
                          </div>
                        ))}
                        {lastCopyWarnings.lint.map((l, idx) => (
                          <div key={idx} className="text-amber-400 flex items-center gap-2">
                            <AlertTriangle className="w-4 h-4 shrink-0" />
                            <span>
                              <strong>Profile Linter:</strong> {l.message}
                            </span>
                          </div>
                        ))}
                        {lastCopyWarnings.notes.map((n, idx) => (
                          <div key={idx} className="text-zinc-400">
                            <strong>API Note ({n.parameter}):</strong> {n.note}
                          </div>
                        ))}
                      </div>
                    )}

                  {/* Prompt Body Toggle: Rendered Markdown vs Monospace Raw */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => setRawView(false)}
                          className={`px-2.5 py-1 rounded text-xs font-semibold ${
                            !rawView
                              ? "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900"
                              : "text-zinc-500"
                          }`}
                        >
                          Preview
                        </button>
                        <button
                          type="button"
                          onClick={() => setRawView(true)}
                          className={`px-2.5 py-1 rounded text-xs font-semibold font-mono ${
                            rawView
                              ? "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900"
                              : "text-zinc-500"
                          }`}
                        >
                          Raw Monospace
                        </button>
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={async () => {
                            const imp = await apiFetch(
                              `/api/librarian/improve/${selectedPrompt.id}`,
                              { method: "POST" }
                            );
                            setEditId(selectedPrompt.id);
                            setEditTitle(selectedPrompt.title);
                            setEditBody(imp.improved_body);
                            setEditCategory(selectedPrompt.category_id || "");
                            setEditTags((selectedPrompt.tags || []).join(", "));
                            setEditorOpen(true);
                            showToast(
                              `Librarian Improve suggested ${imp.improvements.length} enhancement(s). Review before saving.`
                            );
                          }}
                          className="px-2.5 py-1 rounded border border-amber-500/50 text-amber-500 text-xs font-semibold flex items-center gap-1"
                        >
                          <Sparkles className="w-3.5 h-3.5" />
                          Improve Prompt
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setVersionDrawerOpen((v) => !v);
                            const vers = selectedPrompt.versions || [];
                            if (vers.length > 0 && selectedVersionNum === null) {
                              setSelectedVersionNum(vers[0].version_number);
                            }
                          }}
                          className="px-2.5 py-1 rounded border border-zinc-300 dark:border-zinc-700 text-xs flex items-center gap-1"
                        >
                          <History className="w-3.5 h-3.5" />
                          History ({selectedPrompt.versions?.length || 1})
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setEditId(selectedPrompt.id);
                            setEditTitle(selectedPrompt.title);
                            setEditBody(selectedPrompt.body);
                            setEditCategory(selectedPrompt.category_id || "");
                            setEditTags((selectedPrompt.tags || []).join(", "));
                            setEditorOpen(true);
                          }}
                          className="px-2.5 py-1 rounded border border-zinc-300 dark:border-zinc-700 text-xs"
                        >
                          Edit
                        </button>
                      </div>
                    </div>

                    {rawView ? (
                      <pre className="p-5 rounded-xl bg-zinc-100 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-800 font-mono text-xs whitespace-pre-wrap leading-relaxed">
                        {selectedPrompt.body}
                      </pre>
                    ) : (
                      <div
                        className="p-5 rounded-xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 prose dark:prose-invert max-w-none text-sm leading-relaxed"
                        dangerouslySetInnerHTML={{ __html: sanitizedHtml(selectedPrompt.body) }}
                      />
                    )}
                  </div>

                  {/* Version History Side-by-Side Diff & One-Click Restore Drawer */}
                  {versionDrawerOpen && selectedPrompt.versions && (
                    <div className="p-4 rounded-xl bg-zinc-100 dark:bg-zinc-900 border border-amber-500/40 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <History className="w-4 h-4 text-amber-500" />
                          <span className="text-xs font-bold uppercase tracking-wider">
                            Version History &amp; Side-by-Side Diff
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          <select
                            value={selectedVersionNum ?? ""}
                            onChange={(e) => setSelectedVersionNum(Number(e.target.value))}
                            className="p-1.5 rounded bg-white dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs font-mono"
                          >
                            {selectedPrompt.versions.map((ver: any) => (
                              <option key={ver.id} value={ver.version_number}>
                                v{ver.version_number} — {ver.change_note || "Edit"} ({ver.created_by})
                              </option>
                            ))}
                          </select>
                          {selectedVersionNum !== null && (
                            <button
                              type="button"
                              onClick={async () => {
                                const restored = await apiFetch(
                                  `/api/prompts/${selectedPrompt.id}/restore-version/${selectedVersionNum}`,
                                  { method: "POST" }
                                );
                                setSelectedPrompt(restored);
                                setVersionDrawerOpen(false);
                                loadPromptsList();
                                showToast(`Restored version #${selectedVersionNum}!`);
                              }}
                              className="px-3 py-1.5 rounded bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold"
                            >
                              Restore v{selectedVersionNum}
                            </button>
                          )}
                        </div>
                      </div>

                      {(() => {
                        const targetVer = selectedPrompt.versions.find(
                          (v: any) => v.version_number === selectedVersionNum
                        );
                        if (!targetVer) return null;
                        return (
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                            <div>
                              <div className="text-[10px] font-mono uppercase text-zinc-400 mb-1">
                                Selected Version (v{targetVer.version_number})
                              </div>
                              <pre className="p-3 rounded bg-white dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-800 text-xs font-mono whitespace-pre-wrap max-h-56 overflow-y-auto">
                                {targetVer.body}
                              </pre>
                            </div>
                            <div>
                              <div className="text-[10px] font-mono uppercase text-amber-500 mb-1">
                                Current Active Body
                              </div>
                              <pre className="p-3 rounded bg-white dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-800 text-xs font-mono whitespace-pre-wrap max-h-56 overflow-y-auto">
                                {selectedPrompt.body}
                              </pre>
                            </div>
                          </div>
                        );
                      })()}
                    </div>
                  )}

                  {/* Token & Cost Preview (Section 6.11) */}
                  {selectedPrompt.cost_preview && (
                    <div className="p-4 rounded-xl bg-zinc-100 dark:bg-zinc-900/60 border border-zinc-200 dark:border-zinc-800 space-y-2">
                      <div className="text-xs font-bold uppercase tracking-wider text-zinc-400">
                        Token &amp; Cost Preview (Prices from /model-profiles/*.yaml)
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                        {selectedPrompt.cost_preview.slice(0, 6).map((cp: any) => (
                          <div
                            key={cp.model}
                            className="p-2.5 rounded bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 text-xs"
                          >
                            <div className="font-mono font-bold">{cp.model}</div>
                            <div className="text-zinc-500">
                              ~{cp.tokens_in} input tokens ({cp.token_count_method}) | Est. $
                              {cp.estimated_total_cost_usd}
                            </div>
                            <div className="text-[10px] text-zinc-400">
                              Verified: {cp.last_verified}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </main>
          </>
        )}
      </div>

      {/* Fill and Copy Modal (Section 6.2) */}
      {fillModalOpen && selectedPrompt && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="w-full max-w-lg bg-white dark:bg-zinc-900 border border-zinc-300 dark:border-zinc-800 rounded-xl p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-base">Fill Placeholders &amp; Copy</h3>
              <select
                value={selectedPresetId}
                onChange={(e) => {
                  const pid = e.target.value;
                  setSelectedPresetId(pid);
                  const pr = presets.find((x) => x.id === pid);
                  if (pr) {
                    setFillValues(pr.values || {});
                  }
                }}
                className="p-1.5 rounded bg-zinc-100 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs"
              >
                <option value="">Load Saved Preset...</option>
                {presets.map((pr) => (
                  <option key={pr.id} value={pr.id}>
                    {pr.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-3 max-h-80 overflow-y-auto">
              {(selectedPrompt.variables || []).map((v: any) => (
                <div key={v.name}>
                  <label className="block text-xs font-mono font-bold mb-1">[{v.label}]</label>
                  <input
                    type="text"
                    value={fillValues[v.label] || fillValues[v.name] || ""}
                    onChange={(e) =>
                      setFillValues((prev) => ({
                        ...prev,
                        [v.label]: e.target.value,
                        [v.name]: e.target.value,
                      }))
                    }
                    placeholder={`Enter value for ${v.label}...`}
                    className="w-full p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs font-mono"
                  />
                </div>
              ))}
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setFillModalOpen(false)}
                className="px-4 py-2 rounded border border-zinc-300 dark:border-zinc-700 text-xs"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={async () => {
                  await handleCopyPrompt(selectedPrompt.id, fillValues);
                  setFillModalOpen(false);
                }}
                className="px-4 py-2 rounded bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold"
              >
                Fill &amp; Copy for {copyProfile}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Create / Edit Prompt Modal */}
      {editorOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="w-full max-w-2xl bg-white dark:bg-zinc-900 border border-zinc-300 dark:border-zinc-800 rounded-xl p-6 space-y-4 shadow-2xl">
            <h3 className="font-bold text-base">
              {editId ? "Edit Prompt (Creates New Version)" : "Create New Prompt"}
            </h3>
            <div className="space-y-3">
              <input
                type="text"
                value={editTitle}
                onChange={(e) => setEditTitle(e.target.value)}
                placeholder="Prompt Title"
                className="w-full p-2.5 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-sm font-semibold"
              />
              <div className="grid grid-cols-2 gap-3">
                <select
                  value={editCategory}
                  onChange={(e) => setEditCategory(e.target.value)}
                  className="p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs"
                >
                  <option value="">Select Category...</option>
                  {categories.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  value={editTags}
                  onChange={(e) => setEditTags(e.target.value)}
                  placeholder="Tags (comma-separated)"
                  className="p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs"
                />
              </div>
              <textarea
                rows={10}
                value={editBody}
                onChange={(e) => setEditBody(e.target.value)}
                placeholder="Prompt body... Use [BRACKETED FIELDS] or {{double_braces}} for variables."
                className="w-full p-3 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs font-mono"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setEditorOpen(false)}
                className="px-4 py-2 rounded border border-zinc-300 dark:border-zinc-700 text-xs"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={async () => {
                  const tagList = editTags
                    .split(",")
                    .map((t) => t.trim())
                    .filter(Boolean);
                  const saved = editId
                    ? await apiFetch(`/api/prompts/${editId}`, {
                        method: "PATCH",
                        body: JSON.stringify({
                          title: editTitle,
                          body: editBody,
                          category_id: editCategory || null,
                          tags: tagList,
                          works_best_on: editWorksBest,
                        }),
                      })
                    : await apiFetch("/api/prompts", {
                        method: "POST",
                        body: JSON.stringify({
                          title: editTitle,
                          body: editBody,
                          category_id: editCategory || null,
                          tags: tagList,
                          works_best_on: editWorksBest,
                        }),
                      });
                  setSelectedPrompt(saved);
                  setEditorOpen(false);
                  loadPromptsList();
                  loadWorkspaceData();
                  showToast(editId ? "Saved new prompt version!" : "Prompt created!");
                }}
                className="px-4 py-2 rounded bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold"
              >
                Save Prompt
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Command Palette (Ctrl+K / Cmd+K) */}
      {commandPaletteOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/70 flex items-start justify-center pt-20 p-4"
          onClick={() => setCommandPaletteOpen(false)}
        >
          <div
            className="w-full max-w-xl bg-white dark:bg-zinc-900 border border-amber-500 rounded-xl p-4 space-y-3 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <input
              type="text"
              autoFocus
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Type to search and press Copy (Favorites shown first)..."
              className="w-full p-3 rounded-lg bg-zinc-100 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-800 text-sm font-mono"
            />
            <div className="max-h-72 overflow-y-auto divide-y divide-zinc-200 dark:divide-zinc-800">
              {prompts.slice(0, 10).map((p) => (
                <div
                  key={p.id}
                  className="py-2 px-2 flex items-center justify-between hover:bg-zinc-100 dark:hover:bg-zinc-800 rounded text-xs"
                >
                  <div>
                    <span className="font-bold">{p.title}</span>{" "}
                    <span className="text-zinc-400">({p.category_name})</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      handleCopyPrompt(p.id);
                      setCommandPaletteOpen(false);
                    }}
                    className="px-2.5 py-1 rounded bg-amber-600 text-white font-bold"
                  >
                    Copy ({copyProfile})
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
