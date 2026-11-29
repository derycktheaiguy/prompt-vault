import React, { useEffect, useState, useCallback, useRef } from "react";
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
  Menu,
  X,
  ArrowLeft,
  ArrowUp,
  ArrowDown,
} from "lucide-react";

type ThemeMode = "dark" | "light" | "system";


const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function useModalFocus(
  open: boolean,
  ref: React.RefObject<HTMLDivElement | null>,
  onClose: () => void
) {
  useEffect(() => {
    if (!open) return;
    const node = ref.current;
    if (!node) return;
    const previous = document.activeElement as HTMLElement | null;
    const getFocusable = () =>
      Array.from(node.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
        (el) => el.offsetParent !== null
      );
    const first = getFocusable()[0] ?? node;
    first.focus();

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = getFocusable();
      if (focusable.length === 0) return;
      const firstEl = focusable[0];
      const lastEl = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === firstEl) {
        event.preventDefault();
        lastEl.focus();
      } else if (!event.shiftKey && document.activeElement === lastEl) {
        event.preventDefault();
        firstEl.focus();
      }
    };

    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      previous?.focus?.();
    };
  }, [open, ref, onClose]);
}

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
  const [sidebarOpen, setSidebarOpen] = useState(false);

  // New Chain Modal
  const [chainModalOpen, setChainModalOpen] = useState(false);
  const [chainLibrary, setChainLibrary] = useState<any[]>([]);
  const [chainName, setChainName] = useState("");
  const [chainDescription, setChainDescription] = useState("");
  const [chainCategoryId, setChainCategoryId] = useState("");
  const [chainSteps, setChainSteps] = useState<
    Array<{ prompt_id: string; handoff_note: string }>
  >([]);
  const [chainSaving, setChainSaving] = useState(false);
  const chainModalRef = useRef<HTMLDivElement>(null);
  const fillModalRef = useRef<HTMLDivElement>(null);
  const editorModalRef = useRef<HTMLDivElement>(null);
  const paletteModalRef = useRef<HTMLDivElement>(null);
  const selectionSeq = useRef(0);
  const ratingSeq = useRef(0);
  const [ratingSaving, setRatingSaving] = useState(false);
  const [policySaving, setPolicySaving] = useState(false);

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
  // quality-gate-ignore: PAT-007 local Ollama default; the user can change it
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

  const closeChainModal = useCallback(() => setChainModalOpen(false), []);
  const closeFillModal = useCallback(() => setFillModalOpen(false), []);
  const closeEditorModal = useCallback(() => setEditorOpen(false), []);
  const closePalette = useCallback(() => setCommandPaletteOpen(false), []);

  useModalFocus(chainModalOpen, chainModalRef, closeChainModal);
  useModalFocus(fillModalOpen && !!selectedPrompt, fillModalRef, closeFillModal);
  useModalFocus(editorOpen, editorModalRef, closeEditorModal);
  useModalFocus(commandPaletteOpen, paletteModalRef, closePalette);

  // Navigation helpers: every nav/category change clears the selected prompt
  const goNav = (nav: typeof activeNav) => {
    selectionSeq.current += 1;
    setActiveNav(nav);
    setSelectedCategoryId(null);
    setSelectedPrompt(null);
    setSidebarOpen(false);
  };

  const selectCategory = (categoryId: string) => {
    selectionSeq.current += 1;
    setActiveNav("all");
    setSelectedCategoryId(categoryId);
    setSelectedPrompt(null);
    setSidebarOpen(false);
  };

  const clearSelection = () => {
    selectionSeq.current += 1;
    setSelectedPrompt(null);
  };

  const openPrompt = async (promptId: string) => {
    const seq = ++selectionSeq.current;
    try {
      const detail = await apiFetch(`/api/prompts/${promptId}`);
      if (seq === selectionSeq.current) setSelectedPrompt(detail);
    } catch (e: any) {
      if (seq === selectionSeq.current) showToast(`Could not open prompt: ${e.message}`);
    }
  };

  const ratePrompt = async (rating: number) => {
    if (!selectedPrompt || ratingSaving) return;
    const id = selectedPrompt.id;
    const previous = selectedPrompt.rating;
    const seq = ++ratingSeq.current;
    setSelectedPrompt((p: any) => (p && p.id === id ? { ...p, rating } : p));
    setPrompts((prev: any[]) =>
      prev.map((p) => (p.id === id ? { ...p, rating } : p))
    );
    setRatingSaving(true);
    try {
      const updated = await apiFetch(`/api/prompts/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ rating }),
      });
      if (seq === ratingSeq.current) {
        setSelectedPrompt((p: any) => (p && p.id === id ? updated : p));
        setPrompts((prev: any[]) =>
          prev.map((p) => (p.id === id ? { ...p, rating: updated.rating } : p))
        );
        showToast(`Rated "${updated.title}" ${rating} of 5.`);
      }
    } catch (e: any) {
      if (seq === ratingSeq.current) {
        setSelectedPrompt((p: any) => (p && p.id === id ? { ...p, rating: previous } : p));
        setPrompts((prev: any[]) =>
          prev.map((p) => (p.id === id ? { ...p, rating: previous } : p))
        );
        showToast(`Rating failed: ${e.message}`);
      }
    } finally {
      if (seq === ratingSeq.current) setRatingSaving(false);
    }
  };

  const openChainModal = async () => {
    setChainName("");
    setChainDescription("");
    setChainCategoryId("");
    setChainSteps([
      { prompt_id: "", handoff_note: "" },
      { prompt_id: "", handoff_note: "" },
    ]);
    setChainModalOpen(true);
    try {
      const fullList = await apiFetch("/api/prompts");
      setChainLibrary(fullList);
    } catch (e: any) {
      showToast(`Could not load prompts: ${e.message}`);
      setChainLibrary([]);
    }
  };

  const createChain = async () => {
    const steps = chainSteps
      .filter((s) => s.prompt_id)
      .map((s, idx) => ({
        prompt_id: s.prompt_id,
        step_number: idx + 1,
        handoff_note: s.handoff_note || undefined,
      }));
    if (!chainName.trim()) {
      showToast("Give the chain a name.");
      return;
    }
    if (steps.length < 2) {
      showToast("A chain needs at least 2 ordered prompts.");
      return;
    }
    if (new Set(steps.map((s) => s.prompt_id)).size !== steps.length) {
      showToast("Each step needs a different prompt.");
      return;
    }
    setChainSaving(true);
    try {
      const created = await apiFetch("/api/chains", {
        method: "POST",
        body: JSON.stringify({
          name: chainName.trim(),
          description: chainDescription.trim() || undefined,
          category_id: chainCategoryId || undefined,
          steps,
        }),
      });
      setChainModalOpen(false);
      await loadWorkspaceData();
      showToast(`Chain "${created.name}" created with ${steps.length} steps.`);
    } catch (e: any) {
      showToast(`Could not create chain: ${e.message}`);
    } finally {
      setChainSaving(false);
    }
  };

  const formatWhen = (iso: string | null | undefined) => {
    if (!iso) return "never";
    const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
    return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString();
  };

  const moveChainStep = (index: number, direction: -1 | 1) => {
    setChainSteps((prev) => {
      const next = [...prev];
      const target = index + direction;
      if (target < 0 || target >= next.length) return prev;
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  };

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
    try {
      const list = await apiFetch(`/api/prompts?${params.toString()}`);
      setPrompts(list);
    } catch (e: any) {
      showToast(`Could not load prompts: ${e.message}`);
    }
  }, [user, searchQuery, semanticSearch, activeNav, selectedCategoryId, showToast]);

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
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="admin@example.com"
                  className="w-full p-2.5 rounded bg-zinc-950 border border-zinc-700 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider mb-1">
                  Password
                </label>
                <input
                  type="password"
                  autoComplete="current-password"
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
                    2FA code (optional)
                  </label>
                  <input
                    type="text"
                    autoComplete="one-time-code"
                    inputMode="numeric"
                    value={totpCode}
                    onChange={(e) => setTotpCode(e.target.value)}
                    placeholder="6-digit code if 2FA is enabled"
                    className="w-full p-2.5 rounded bg-zinc-950 border border-zinc-700 text-sm font-mono"
                  />
                </div>
              )}
              <button
                type="submit"
                className="w-full py-3 rounded bg-amber-600 hover:bg-amber-500 text-zinc-950 font-bold text-sm transition"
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
    <div className="h-screen flex flex-col overflow-hidden bg-[#faf8f5] text-zinc-900 dark:bg-[#141416] dark:text-zinc-100">
      {/* Top Header */}
      <header className="border-b border-zinc-200 dark:border-zinc-800 bg-white/80 dark:bg-zinc-900/80 backdrop-blur sticky top-0 z-30">
        <div className="flex flex-wrap items-center gap-2 px-3 py-2 sm:px-4">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open navigation"
              className="lg:hidden p-1.5 rounded-lg border border-zinc-300 dark:border-zinc-800 hover:bg-zinc-100 dark:hover:bg-zinc-800"
            >
              <Menu className="w-5 h-5" />
            </button>
            <div className="flex items-center gap-2 font-bold text-base sm:text-lg tracking-tight min-w-0">
              <span className="w-3 h-3 rounded-full bg-amber-500 inline-block shrink-0" />
              <span className="truncate">Prompt Vault</span>
            </div>
            {policiesData.local_only_mode && (
              <span className="hidden md:inline-flex px-2.5 py-0.5 rounded-full text-xs font-mono font-semibold bg-emerald-500/20 text-emerald-700 dark:text-emerald-400 border border-emerald-500/30">
                LOCAL ONLY MODE
              </span>
            )}
          </div>

          {/* Universal Search Bar (second deliberate row below lg) */}
          <div className="order-last basis-full w-full lg:order-none lg:basis-auto lg:flex-1 lg:max-w-xl lg:mx-4">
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
                    ? "bg-amber-600 text-zinc-950"
                    : "bg-zinc-200 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-400"
                }`}
              >
                Vector
              </button>
            </div>
          </div>

          {/* Right Actions */}
          <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
            <button
              type="button"
              aria-label="New Prompt"
              title="New Prompt"
              onClick={() => {
                setEditId(null);
                setEditTitle("");
                setEditBody("");
                setEditTags("");
                setEditorOpen(true);
              }}
              className="px-2.5 sm:px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-bold flex items-center gap-1.5"
            >
              <Plus className="w-4 h-4" />
              <span className="hidden sm:inline">New Prompt</span>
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
        </div>
      </header>

      {/* Toast Notification */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-[60] max-w-[calc(100vw-2rem)] px-4 py-3 rounded-lg bg-zinc-900 text-white border border-amber-500 shadow-xl flex items-center gap-2 text-sm">
          <Check className="w-4 h-4 text-amber-400 shrink-0" />
          <span>{toast}</span>
        </div>
      )}

      {/* Responsive workspace: sidebar becomes a drawer below lg */}
      <div className="flex-1 flex overflow-hidden min-h-0 relative">
        {sidebarOpen && (
          <div
            className="fixed inset-0 z-40 bg-black/60 lg:hidden"
            aria-hidden="true"
            onClick={() => setSidebarOpen(false)}
          />
        )}
        {/* LEFT PANEL: Favorites & Category Tree Sidebar */}
        <aside
          className={`fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] border-r border-zinc-200 dark:border-zinc-800 bg-[#faf8f5] dark:bg-[#141416] p-3 flex flex-col justify-between overflow-y-auto transition-transform duration-200 lg:static lg:z-auto lg:w-64 lg:max-w-none lg:translate-x-0 lg:bg-white/50 lg:dark:bg-zinc-900/50 ${
            sidebarOpen ? "translate-x-0" : "-translate-x-full"
          }`}
        >
          <div className="lg:hidden flex items-center justify-between pb-3 mb-2 border-b border-zinc-200 dark:border-zinc-800">
            <div className="flex items-center gap-2 font-bold text-base tracking-tight">
              <span className="w-3 h-3 rounded-full bg-amber-500 inline-block" />
              <span>Prompt Vault</span>
            </div>
            <button
              type="button"
              onClick={() => setSidebarOpen(false)}
              aria-label="Close navigation"
              className="p-1.5 rounded-lg hover:bg-zinc-200 dark:hover:bg-zinc-800"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
          <div className="space-y-5">
            {/* Primary Navigation */}
            <div className="space-y-1">
              <button
                type="button"
                onClick={() => goNav("favorites")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "favorites"
                    ? "bg-amber-500/15 text-amber-700 dark:text-amber-400"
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
                onClick={() => goNav("all")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "all" && !selectedCategoryId
                    ? "bg-amber-500/15 text-amber-700 dark:text-amber-400"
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
                onClick={() => goNav("inbox")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "inbox"
                    ? "bg-amber-500/15 text-amber-700 dark:text-amber-400"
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
                onClick={() => goNav("builder")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "builder"
                    ? "bg-amber-500/15 text-amber-700 dark:text-amber-400"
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
                onClick={() => goNav("chains")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "chains"
                    ? "bg-amber-500/15 text-amber-700 dark:text-amber-400"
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
                onClick={() => goNav("arena")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "arena"
                    ? "bg-amber-500/15 text-amber-700 dark:text-amber-400"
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
                onClick={() => goNav("settings")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "settings"
                    ? "bg-amber-500/15 text-amber-700 dark:text-amber-400"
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
                onClick={() => goNav("trash")}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-semibold ${
                  activeNav === "trash"
                    ? "bg-red-500/15 text-red-700 dark:text-red-400"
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
              <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-600 dark:text-zinc-400">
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
                  setSelectedCategoryId(null);
                  setSelectedPrompt(created);
                  setSidebarOpen(false);
                  loadPromptsList();
                  loadWorkspaceData();
                  showToast("Captured to Inbox with Librarian suggestion!");
                }}
                className="w-full py-1.5 rounded bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-bold"
              >
                Send to Inbox
              </button>
            </div>

            {/* Categories Tree */}
            <div>
              <div className="px-2 mb-1.5 text-[11px] font-bold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
                Categories ({categories.length})
              </div>
              <div className="space-y-0.5">
                {categories.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => selectCategory(c.id)}
                    className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded text-xs transition ${
                      selectedCategoryId === c.id
                        ? "bg-amber-500/20 text-amber-700 dark:text-amber-400 font-bold"
                        : "hover:bg-zinc-100 dark:hover:bg-zinc-800 text-zinc-600 dark:text-zinc-300"
                    }`}
                  >
                    <span className="truncate">{c.name}</span>
                    <span className="text-[11px] font-mono text-zinc-500 dark:text-zinc-400">{c.prompt_count}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Selection Export Tray (Section 6.3a) */}
          <div className="mt-4 pt-3 border-t border-zinc-200 dark:border-zinc-800 space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold">Export Tray</span>
              <span className="font-mono text-amber-700 dark:text-amber-400">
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
                className="px-2.5 py-1.5 rounded bg-teal-700 hover:bg-teal-600 text-white text-xs font-bold flex items-center gap-1"
              >
                <Download className="w-3.5 h-3.5" />
                Export
              </button>
            </div>
          </div>
        </aside>

        {/* CENTER & RIGHT PANELS depending on activeNav */}
        {activeNav === "builder" ? (
          <main className="flex-1 overflow-y-auto p-4 sm:p-6 w-full">
            <div className="max-w-5xl mx-auto w-full">
              <PromptBuilderModal
                categories={categories}
                lastCopyProfile={copyProfile}
                onPromptSaved={() => {
                  loadPromptsList();
                  loadWorkspaceData();
                }}
                showToast={showToast}
              />
            </div>
          </main>
        ) : activeNav === "chains" ? (
          <main className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-6 w-full">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0">
                <h2 className="text-xl font-bold">Lego Brick Content Systems &amp; Chains</h2>
                <p className="text-xs text-zinc-600 dark:text-zinc-400">
                  Multi-step ordered prompt systems with input/output handoff notes. Copy an entire
                  chain with one click.
                </p>
              </div>
              <button
                type="button"
                onClick={openChainModal}
                className="px-3 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-bold flex items-center gap-1.5"
              >
                <Plus className="w-4 h-4" />
                New Chain
              </button>
            </div>

            {chains.length === 0 ? (
              <div className="max-w-xl mx-auto p-8 rounded-xl border border-zinc-300 dark:border-zinc-800 bg-white dark:bg-zinc-900 text-center space-y-4">
                <GitMerge className="w-10 h-10 mx-auto text-amber-500" />
                <h3 className="text-lg font-bold">No chains yet</h3>
                <p className="text-sm text-zinc-600 dark:text-zinc-400">
                  A chain links two or more prompts in order, so the output of one step becomes the
                  input of the next. Build one to turn a single prompt into a repeatable workflow.
                </p>
                <button
                  type="button"
                  onClick={openChainModal}
                  className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-bold inline-flex items-center gap-1.5"
                >
                  <Plus className="w-4 h-4" />
                  Create Your First Chain
                </button>
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-6">
                {chains.map((ch) => (
                  <div
                    key={ch.id}
                    className="p-4 sm:p-5 rounded-xl border border-zinc-300 dark:border-zinc-800 bg-white dark:bg-zinc-900 space-y-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="text-lg font-bold text-amber-700 dark:text-amber-400">{ch.name}</h3>
                        <p className="text-xs text-zinc-600 dark:text-zinc-400">
                          {ch.description || "No description yet."}
                        </p>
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
                        className="px-4 py-2 rounded-lg border border-amber-500/60 text-amber-700 dark:text-amber-400 hover:bg-amber-500/10 text-xs font-bold flex items-center gap-1.5"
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
                            <div className="text-[11px] font-mono font-bold text-amber-700 dark:text-amber-400 uppercase">
                              Step {st.step_number}
                            </div>
                            <div className="font-semibold text-xs mt-0.5 break-words">{st.prompt.title}</div>
                            <p className="text-[11px] text-zinc-600 dark:text-zinc-400 mt-1 line-clamp-2">
                              {st.prompt.summary}
                            </p>
                          </div>
                          <div className="space-y-2 pt-2 border-t border-zinc-200 dark:border-zinc-800">
                            <div className="text-[10px] font-mono text-teal-700 dark:text-teal-400 break-words">
                              Handoff: {st.handoff_note || "none"}
                            </div>
                            <button
                              type="button"
                              onClick={() => handleCopyPrompt(st.prompt.id)}
                              className="w-full py-1 rounded bg-zinc-200 dark:bg-zinc-800 hover:bg-zinc-300 dark:hover:bg-zinc-700 text-zinc-700 dark:text-zinc-300 text-xs font-semibold transition"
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
            )}
          </main>
        ) : activeNav === "settings" ? (
          <main className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-8 max-w-5xl w-full">
            <div>
              <h2 className="text-xl font-bold">Providers &amp; Security</h2>
              <p className="text-xs text-zinc-600 dark:text-zinc-400">
                Manage OpenAI-compatible and Ollama native endpoints, Local Only Mode, and country/vendor policies.
              </p>
            </div>

            <TokensPanel userRole={user?.role} showToast={showToast} />

            {/* Policy Presets & Local Only Mode */}
            <div className="p-5 rounded-xl border border-zinc-300 dark:border-zinc-800 bg-white dark:bg-zinc-900 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h3 className="font-bold text-sm">Local Only Mode</h3>
                  <p className="text-xs text-zinc-600 dark:text-zinc-400">
                    One switch that blocks every cloud LLM provider across Auto-File, Builder, Arena, and fallback chains.
                  </p>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={policiesData.local_only_mode}
                  aria-label="Local Only Mode"
                  aria-busy={policySaving}
                  disabled={policySaving}
                  onClick={async () => {
                    if (policySaving) return;
                    const nextState = !policiesData.local_only_mode;
                    setPolicySaving(true);
                    try {
                      await apiFetch("/api/settings/local_only_mode", {
                        method: "PUT",
                        body: JSON.stringify({ value: { enabled: nextState } }),
                      });
                      await loadWorkspaceData();
                      showToast(`Local Only Mode ${nextState ? "ENABLED" : "DISABLED"}`);
                    } catch (e: any) {
                      showToast(`Could not update Local Only Mode: ${e.message}`);
                    } finally {
                      setPolicySaving(false);
                    }
                  }}
                  className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors disabled:opacity-60 ${
                    policiesData.local_only_mode ? "bg-emerald-600" : "bg-zinc-300 dark:bg-zinc-700"
                  }`}
                >
                  <span
                    className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${
                      policiesData.local_only_mode ? "translate-x-5" : "translate-x-0.5"
                    }`}
                  />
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
                        disabled={policySaving}
                        onClick={async () => {
                          if (policySaving) return;
                          setPolicySaving(true);
                          try {
                            await apiFetch("/api/policies/activate", {
                              method: "POST",
                              body: JSON.stringify({ preset_key: pr.key }),
                            });
                            await loadWorkspaceData();
                            showToast(`Activated policy: ${pr.label}`);
                          } catch (e: any) {
                            showToast(`Could not activate policy: ${e.message}`);
                          } finally {
                            setPolicySaving(false);
                          }
                        }}
                        className={`px-3 py-2 rounded-lg text-xs font-semibold border disabled:opacity-60 ${
                          isCurrent
                            ? "bg-amber-600 text-zinc-950 border-amber-600"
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
                <label className="text-xs space-y-1">
                  <span className="font-semibold">Provider name</span>
                  <input
                    type="text"
                    value={newProvName}
                    onChange={(e) => setNewProvName(e.target.value)}
                    placeholder="e.g. Ollama Local"
                    className="w-full p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs"
                  />
                </label>
                <label className="text-xs space-y-1">
                  <span className="font-semibold">Type</span>
                  <select
                    value={newProvType}
                    onChange={(e) => setNewProvType(e.target.value)}
                    className="w-full p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs"
                  >
                    <option value="openai_compatible">OpenAI-Compatible (/v1)</option>
                    <option value="ollama_native">Ollama Native (/api)</option>
                  </select>
                </label>
                <label className="text-xs space-y-1">
                  <span className="font-semibold">Base URL</span>
                  <input
                    type="text"
                    value={newProvUrl}
                    onChange={(e) => setNewProvUrl(e.target.value)}
                    placeholder="https://host/v1"
                    className="w-full p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs font-mono"
                  />
                </label>
                <label className="text-xs space-y-1">
                  <span className="font-semibold">API key</span>
                  <input
                    type="password"
                    autoComplete="off"
                    value={newProvKey}
                    onChange={(e) => setNewProvKey(e.target.value)}
                    placeholder="Encrypted with AES-256-GCM at rest"
                    className="w-full p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs"
                  />
                </label>
                <label className="text-xs space-y-1">
                  <span className="font-semibold">Origin</span>
                  <select
                    value={newProvOrigin}
                    onChange={(e) => setNewProvOrigin(e.target.value)}
                    className="w-full p-2 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs font-mono"
                  >
                    <option value="US">US</option>
                    <option value="LOCAL">LOCAL</option>
                    <option value="CN">CN</option>
                    <option value="EU">EU</option>
                  </select>
                </label>
                <label className="flex items-center gap-2 text-xs md:items-end md:pb-2">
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
                className="px-4 py-2 rounded bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-bold"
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
                      <span className="font-mono text-zinc-500 dark:text-zinc-400">({p.type})</span>{" "}
                      <span className="px-1.5 py-0.5 rounded bg-zinc-200 dark:bg-zinc-800 font-mono">
                        Origin: {p.origin}
                      </span>{" "}
                      {p.api_key_masked && (
                        <span className="font-mono text-emerald-500">Key: {p.api_key_masked}</span>
                      )}
                      <div className="text-[11px] font-mono text-zinc-600 dark:text-zinc-400">{p.base_url}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`px-2 py-0.5 rounded font-mono ${
                          p.allowed_by_policy
                            ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-400"
                            : "bg-red-500/20 text-red-700 dark:text-red-400"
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
                        className="px-2.5 py-1 rounded bg-zinc-200 dark:bg-zinc-800 hover:bg-amber-500 hover:text-zinc-950 font-semibold"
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
          <main className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-6 max-w-6xl w-full">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-xl font-bold flex items-center gap-2">
                  <Swords className="w-5 h-5 text-amber-500" />
                  Model Arena (Side-by-Side Comparison)
                </h2>
                <p className="text-xs text-zinc-600 dark:text-zinc-400">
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
                      <div className="text-zinc-600 dark:text-zinc-400">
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
                                <span className="text-zinc-500 dark:text-zinc-400">({prov.name})</span>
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
                className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 disabled:opacity-50 text-zinc-950 text-xs font-bold"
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
                        <span className="font-mono font-bold text-xs text-amber-700 dark:text-amber-400">
                          {res.model_id}
                        </span>
                        {res.winner && (
                          <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-700 dark:text-amber-400 text-[10px] font-bold">
                            WINNER
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] font-mono text-zinc-500 dark:text-zinc-400">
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
                      className="w-full py-1.5 rounded bg-zinc-200 dark:bg-zinc-800 hover:bg-amber-500 hover:text-zinc-950 text-xs font-bold transition"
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
            <section
              className={`${
                selectedPrompt ? "hidden lg:flex" : "flex"
              } w-full lg:w-80 min-w-0 border-r border-zinc-200 dark:border-zinc-800 flex-col overflow-y-auto bg-white/30 dark:bg-zinc-900/20`}
            >
              {activeNav === "favorites" && suggestedFavorites.length > 0 && (
                <div className="p-2.5 bg-amber-500/10 border-b border-amber-500/20 space-y-1">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-amber-700 dark:text-amber-400">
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
                        className="text-amber-700 dark:text-amber-400 font-bold hover:underline"
                      >
                        + Star
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {prompts.length === 0 ? (
                <div className="p-8 text-center space-y-3 text-zinc-600 dark:text-zinc-400">
                  <p className="text-sm font-medium">No prompts in this view yet.</p>
                  <p className="text-xs">
                    Paste your first prompt into the Quick Capture box in the menu or click{" "}
                    <strong>New Prompt</strong>.
                  </p>
                </div>
              ) : (
                <div className="divide-y divide-zinc-200 dark:divide-zinc-800">
                  {prompts.map((p) => (
                    <div
                      key={p.id}
                      role="button"
                      tabIndex={0}
                      aria-current={selectedPrompt?.id === p.id ? "true" : undefined}
                      onClick={() => openPrompt(p.id)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          openPrompt(p.id);
                        }
                      }}
                      className={`p-3.5 cursor-pointer transition hover:bg-zinc-100 dark:hover:bg-zinc-800/60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-amber-500 ${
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
                          aria-label={
                            p.variables?.length ? `Fill and copy ${p.title}` : `Copy ${p.title}`
                          }
                          onClick={async (e) => {
                            e.stopPropagation();
                            if (p.variables && p.variables.length > 0) {
                              const detail = await apiFetch(`/api/prompts/${p.id}`);
                              setSelectedPrompt(detail);
                              setFillValues({});
                              setFillModalOpen(true);
                            } else {
                              handleCopyPrompt(p.id);
                            }
                          }}
                          className="p-1 rounded text-zinc-600 dark:text-zinc-400 hover:bg-zinc-200 dark:hover:bg-zinc-800 hover:text-zinc-900 dark:hover:text-zinc-100 shrink-0"
                          title={p.variables?.length ? "Fill & Copy" : "Copy"}
                        >
                          <Copy className="w-3.5 h-3.5" />
                        </button>
                      </div>
                      <p className="text-[11px] text-zinc-600 dark:text-zinc-400 mt-1 line-clamp-2">
                        {p.summary || p.body}
                      </p>
                      <div className="flex flex-wrap items-center gap-1.5 mt-2">
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-zinc-200 dark:bg-zinc-800 font-mono">
                          {p.category_name}
                        </span>
                        {p.shortcut_slot && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-700 dark:text-amber-400 font-mono">
                            Alt+{p.shortcut_slot}
                          </span>
                        )}
                        {p.variables?.length > 0 && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-teal-500/20 text-teal-700 dark:text-teal-400 font-mono">
                            {p.variables.length} vars
                          </span>
                        )}
                        {p.rating > 0 && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-700 dark:text-amber-400 font-mono inline-flex items-center gap-0.5">
                            <Star className="w-2.5 h-2.5 fill-current" />
                            {p.rating}
                          </span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* RIGHT PANEL: Prompt Detail, Copy For Selector, Linter, Versions & Cost Preview */}
            <main
              className={`${
                selectedPrompt ? "flex" : "hidden lg:flex"
              } flex-1 min-w-0 overflow-y-auto p-4 sm:p-6 w-full`}
            >
              {!selectedPrompt ? (
                <div className="h-full min-h-[60vh] flex items-center justify-center p-6 w-full">
                  <div className="max-w-sm text-center space-y-3">
                    <div className="mx-auto w-12 h-12 rounded-full bg-amber-500/15 text-amber-700 dark:text-amber-400 flex items-center justify-center">
                      <Copy className="w-5 h-5" />
                    </div>
                    <h2 className="text-base font-bold">Select a prompt</h2>
                    <p className="text-sm text-zinc-600 dark:text-zinc-400">
                      Choose a prompt from the list to preview, rate, format, and copy it, or create
                      a new one.
                    </p>
                    <button
                      type="button"
                      onClick={() => {
                        setEditId(null);
                        setEditTitle("");
                        setEditBody("");
                        setEditTags("");
                        setEditorOpen(true);
                      }}
                      className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-bold inline-flex items-center gap-1.5"
                    >
                      <Plus className="w-4 h-4" />
                      New Prompt
                    </button>
                  </div>
                </div>
              ) : (
                <div className="max-w-4xl mx-auto space-y-6 w-full">
                  <button
                    type="button"
                    onClick={clearSelection}
                    className="lg:hidden inline-flex items-center gap-1.5 text-xs font-semibold text-zinc-700 dark:text-zinc-300 hover:underline"
                  >
                    <ArrowLeft className="w-4 h-4" />
                    Back to list
                  </button>

                  {/* Top Bar: Title, Star, Copy For Profile Selector, Primary Copy Button */}
                  <div className="flex flex-col gap-4 border-b border-zinc-200 dark:border-zinc-800 pb-4">
                    <div className="space-y-2 min-w-0">
                      <div className="flex items-center gap-2 min-w-0">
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
                          className="p-1 rounded hover:bg-zinc-200 dark:hover:bg-zinc-800 shrink-0"
                        >
                          <Star
                            className={`w-5 h-5 ${
                              selectedPrompt.is_favorite
                                ? "text-amber-500 fill-amber-500"
                                : "text-zinc-400"
                            }`}
                          />
                        </button>
                        <h2 className="text-lg sm:text-xl font-bold break-words">{selectedPrompt.title}</h2>
                      </div>
                      <p className="text-xs text-zinc-600 dark:text-zinc-400">{selectedPrompt.summary}</p>

                      {/* Rating, tags, works best on, last copied */}
                      <div className="flex flex-wrap items-center gap-2 text-[11px]">
                        <div className="flex items-center gap-0.5" role="group" aria-label="Prompt rating">
                          {[1, 2, 3, 4, 5].map((n) => (
                            <button
                              key={n}
                              type="button"
                              onClick={() => ratePrompt(n)}
                              aria-label={`Rate ${n} of 5`}
                              aria-pressed={selectedPrompt.rating >= n}
                              className="p-0.5 rounded hover:bg-zinc-200 dark:hover:bg-zinc-800"
                            >
                              <Star
                                className={`w-4 h-4 ${
                                  selectedPrompt.rating >= n
                                    ? "text-amber-500 fill-amber-500"
                                    : "text-zinc-400"
                                }`}
                              />
                            </button>
                          ))}
                          <span className="ml-1 text-zinc-600 dark:text-zinc-400">
                            {selectedPrompt.rating ? `${selectedPrompt.rating}/5` : "Not rated"}
                          </span>
                        </div>
                        {(selectedPrompt.tags || []).map((tag: string) => (
                          <span
                            key={tag}
                            className="px-1.5 py-0.5 rounded bg-zinc-200 dark:bg-zinc-800 font-mono text-zinc-700 dark:text-zinc-300"
                          >
                            {tag}
                          </span>
                        ))}
                        {selectedPrompt.works_best_on && (
                          <span className="px-1.5 py-0.5 rounded bg-teal-500/15 text-teal-700 dark:text-teal-400 font-mono">
                            Works best on: {selectedPrompt.works_best_on}
                          </span>
                        )}
                        {selectedPrompt.last_copied_at && (
                          <span className="text-zinc-600 dark:text-zinc-400">
                            Last copied {formatWhen(selectedPrompt.last_copied_at)}
                          </span>
                        )}
                      </div>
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

                      {selectedPrompt.variables?.length > 0 ? (
                        <>
                          <button
                            type="button"
                            onClick={() => {
                              setFillValues({});
                              setFillModalOpen(true);
                            }}
                            className="px-3.5 py-2 rounded-lg bg-teal-700 hover:bg-teal-600 text-white text-xs font-bold"
                          >
                            Fill &amp; Copy ({selectedPrompt.variables.length})
                          </button>
                          <button
                            type="button"
                            onClick={() => handleCopyPrompt(selectedPrompt.id)}
                            className="px-4 py-2 rounded-lg border border-zinc-300 dark:border-zinc-700 text-xs font-bold flex items-center gap-1.5"
                          >
                            <Copy className="w-4 h-4" />
                            Copy Now
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleCopyPrompt(selectedPrompt.id)}
                          className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-bold flex items-center gap-1.5 shadow"
                        >
                          <Copy className="w-4 h-4" />
                          Copy Now
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Inbox Librarian Auto-File Suggestion Card */}
                  {selectedPrompt.status === "inbox" && selectedPrompt.filing_suggestion && (
                    <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold uppercase tracking-wider text-amber-700 dark:text-amber-400 flex items-center gap-1.5">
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
                          className="px-3 py-1 rounded bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-bold"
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
                        <div className="text-zinc-600 dark:text-zinc-400">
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
                          <div key={s.id} className="text-red-700 dark:text-red-400 flex items-center gap-2">
                            <AlertTriangle className="w-4 h-4 shrink-0" />
                            <span>
                              <strong>Secret Scrubber ({s.label}):</strong> Found{" "}
                              <code>{s.masked}</code>
                            </span>
                          </div>
                        ))}
                        {lastCopyWarnings.lint.map((l, idx) => (
                          <div key={idx} className="text-amber-700 dark:text-amber-400 flex items-center gap-2">
                            <AlertTriangle className="w-4 h-4 shrink-0" />
                            <span>
                              <strong>Profile Linter:</strong> {l.message}
                            </span>
                          </div>
                        ))}
                        {lastCopyWarnings.notes.map((n, idx) => (
                          <div key={idx} className="text-zinc-600 dark:text-zinc-400">
                            <strong>API Note ({n.parameter}):</strong> {n.note}
                          </div>
                        ))}
                      </div>
                    )}

                  {/* Prompt Body Toggle: Rendered Markdown vs Monospace Raw */}
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => setRawView(false)}
                          className={`px-2.5 py-1 rounded text-xs font-semibold ${
                            !rawView
                              ? "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900"
                              : "text-zinc-600 dark:text-zinc-400"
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
                              : "text-zinc-600 dark:text-zinc-400"
                          }`}
                        >
                          Raw Monospace
                        </button>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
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
                          className="px-2.5 py-1 rounded border border-amber-600/50 text-amber-700 dark:text-amber-400 text-xs font-semibold flex items-center gap-1"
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
                        dangerouslySetInnerHTML={{ /* quality-gate-ignore: PAT-004 body is sanitized with DOMPurify in sanitizedHtml */ __html: sanitizedHtml(selectedPrompt.body) }}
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
                              className="px-3 py-1.5 rounded bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-bold"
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
                              <div className="text-[10px] font-mono uppercase text-zinc-500 dark:text-zinc-400 mb-1">
                                Selected Version (v{targetVer.version_number})
                              </div>
                              <pre className="p-3 rounded bg-white dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-800 text-xs font-mono whitespace-pre-wrap max-h-56 overflow-y-auto">
                                {targetVer.body}
                              </pre>
                            </div>
                            <div>
                              <div className="text-[10px] font-mono uppercase text-amber-700 dark:text-amber-400 mb-1">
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
                      <div className="flex flex-wrap items-baseline justify-between gap-1">
                        <div className="text-xs font-bold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
                          Token &amp; Cost Estimate
                        </div>
                        <div className="text-[10px] text-zinc-500 dark:text-zinc-400">
                          Prices from model profiles
                        </div>
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-2">
                        {selectedPrompt.cost_preview.slice(0, 6).map((cp: any) => (
                          <div
                            key={cp.model}
                            className="p-2.5 rounded bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 text-xs"
                          >
                            <div className="font-mono font-bold">{cp.model}</div>
                            <div className="text-zinc-600 dark:text-zinc-400">
                              ~{cp.tokens_in} input tokens ({cp.token_count_method}) | Est. $
                              {cp.estimated_total_cost_usd}
                            </div>
                            <div className="text-[10px] text-zinc-500 dark:text-zinc-400">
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
          <div
            ref={fillModalRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="fill-modal-title"
            tabIndex={-1}
            className="w-[calc(100vw-2rem)] max-w-lg max-h-[90vh] overflow-y-auto bg-white dark:bg-zinc-900 border border-zinc-300 dark:border-zinc-800 rounded-xl p-6 space-y-4 shadow-2xl"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="fill-modal-title" className="font-bold text-base">Fill Placeholders &amp; Copy</h3>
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
                className="px-4 py-2 rounded bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-bold"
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
          <div
            ref={editorModalRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="editor-modal-title"
            tabIndex={-1}
            className="w-[calc(100vw-2rem)] max-w-2xl max-h-[90vh] overflow-y-auto bg-white dark:bg-zinc-900 border border-zinc-300 dark:border-zinc-800 rounded-xl p-6 space-y-4 shadow-2xl"
          >
            <h3 id="editor-modal-title" className="font-bold text-base">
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
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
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
                className="px-4 py-2 rounded bg-amber-600 hover:bg-amber-500 text-zinc-950 text-xs font-bold"
              >
                Save Prompt
              </button>
            </div>
          </div>
        </div>
      )}

      {/* New Chain Modal */}
      {chainModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div
            ref={chainModalRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="chain-modal-title"
            tabIndex={-1}
            className="w-[calc(100vw-2rem)] max-w-2xl max-h-[90vh] overflow-y-auto bg-white dark:bg-zinc-900 border border-zinc-300 dark:border-zinc-800 rounded-xl p-4 sm:p-6 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between gap-2">
              <h3 id="chain-modal-title" className="font-bold text-base">New Chain</h3>
              <button
                type="button"
                onClick={() => setChainModalOpen(false)}
                aria-label="Close new chain dialog"
                className="p-1.5 rounded-lg hover:bg-zinc-200 dark:hover:bg-zinc-800"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3">
              <label className="block text-xs space-y-1">
                <span className="font-semibold">Name</span>
                <input
                  type="text"
                  value={chainName}
                  onChange={(e) => setChainName(e.target.value)}
                  placeholder="e.g. SEO article pipeline"
                  className="w-full p-2.5 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-sm"
                />
              </label>
              <label className="block text-xs space-y-1">
                <span className="font-semibold">Description</span>
                <textarea
                  rows={2}
                  value={chainDescription}
                  onChange={(e) => setChainDescription(e.target.value)}
                  placeholder="What this chain produces, and how the steps connect."
                  className="w-full p-2.5 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-sm"
                />
              </label>
              <label className="block text-xs space-y-1">
                <span className="font-semibold">Category</span>
                <select
                  value={chainCategoryId}
                  onChange={(e) => setChainCategoryId(e.target.value)}
                  className="w-full p-2.5 rounded bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700 text-xs"
                >
                  <option value="">No category</option>
                  {categories.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider">Steps</span>
                <span className="text-[11px] text-zinc-600 dark:text-zinc-400">
                  {chainSteps.filter((s) => s.prompt_id).length} selected / {chainSteps.length} rows
                </span>
              </div>
              {chainSteps.map((step, idx) => (
                <div
                  key={idx}
                  className="p-3 rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-mono font-bold">Step {idx + 1}</span>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => moveChainStep(idx, -1)}
                        disabled={idx === 0}
                        aria-label={`Move step ${idx + 1} up`}
                        className="p-1 rounded hover:bg-zinc-200 dark:hover:bg-zinc-800 disabled:opacity-40"
                      >
                        <ArrowUp className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => moveChainStep(idx, 1)}
                        disabled={idx === chainSteps.length - 1}
                        aria-label={`Move step ${idx + 1} down`}
                        className="p-1 rounded hover:bg-zinc-200 dark:hover:bg-zinc-800 disabled:opacity-40"
                      >
                        <ArrowDown className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setChainSteps((prev) => prev.filter((_, i) => i !== idx))}
                        disabled={chainSteps.length <= 1}
                        aria-label={`Remove step ${idx + 1}`}
                        className="p-1 rounded text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-950 disabled:opacity-40"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                  <select
                    value={step.prompt_id}
                    onChange={(e) =>
                      setChainSteps((prev) =>
                        prev.map((s, i) => (i === idx ? { ...s, prompt_id: e.target.value } : s))
                      )
                    }
                    aria-label={`Prompt for step ${idx + 1}`}
                    className="w-full p-2 rounded bg-white dark:bg-zinc-900 border border-zinc-300 dark:border-zinc-700 text-xs"
                  >
                    <option value="">Choose a prompt...</option>
                    {chainLibrary.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.title} ({p.category_name})
                      </option>
                    ))}
                  </select>
                  <input
                    type="text"
                    value={step.handoff_note}
                    onChange={(e) =>
                      setChainSteps((prev) =>
                        prev.map((s, i) => (i === idx ? { ...s, handoff_note: e.target.value } : s))
                      )
                    }
                    placeholder="Handoff note (optional): what step 2 receives..."
                    className="w-full p-2 rounded bg-white dark:bg-zinc-900 border border-zinc-300 dark:border-zinc-700 text-xs"
                  />
                </div>
              ))}
              <button
                type="button"
                onClick={() => setChainSteps((prev) => [...prev, { prompt_id: "", handoff_note: "" }])}
                className="px-3 py-1.5 rounded border border-zinc-300 dark:border-zinc-700 text-xs font-semibold inline-flex items-center gap-1.5 hover:bg-zinc-100 dark:hover:bg-zinc-800"
              >
                <Plus className="w-3.5 h-3.5" />
                Add Step
              </button>
            </div>

            <div className="flex flex-wrap justify-end gap-2 pt-2 border-t border-zinc-200 dark:border-zinc-800">
              <button
                type="button"
                onClick={() => setChainModalOpen(false)}
                className="px-4 py-2 rounded border border-zinc-300 dark:border-zinc-700 text-xs"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={createChain}
                disabled={
                  chainSaving ||
                  !chainName.trim() ||
                  chainSteps.filter((s) => s.prompt_id).length < 2
                }
                className="px-4 py-2 rounded bg-amber-600 hover:bg-amber-500 disabled:opacity-50 text-zinc-950 text-xs font-bold"
              >
                {chainSaving ? "Creating..." : "Create Chain"}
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
            ref={paletteModalRef}
            role="dialog"
            aria-modal="true"
            aria-label="Search prompts"
            tabIndex={-1}
            className="w-[calc(100vw-2rem)] max-w-xl max-h-[85vh] overflow-y-auto bg-white dark:bg-zinc-900 border border-amber-500 rounded-xl p-4 space-y-3 shadow-2xl"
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
                    <span className="text-zinc-500 dark:text-zinc-400">({p.category_name})</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      handleCopyPrompt(p.id);
                      setCommandPaletteOpen(false);
                    }}
                    className="px-2.5 py-1 rounded bg-amber-600 text-zinc-950 font-bold"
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
