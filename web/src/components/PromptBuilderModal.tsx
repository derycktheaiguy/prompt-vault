import React, { useState } from "react";
import { apiFetch, copyToClipboardWithFallback } from "../api";
import { Sparkles, CheckCircle2, AlertCircle, Copy, Save } from "lucide-react";

interface Props {
  categories: any[];
  lastCopyProfile: string;
  onPromptSaved: () => void;
  showToast: (msg: string) => void;
}

export const PromptBuilderModal: React.FC<Props> = ({
  categories,
  lastCopyProfile,
  onPromptSaved,
  showToast,
}) => {
  const [activeTab, setActiveTab] = useState<"quick_form" | "clarity_engine">("quick_form");

  // Tab 1: Quick Form Builder state (Exact 8 fields from Pasted image.png)
  const [task, setTask] = useState("");
  const [role, setRole] = useState("");
  const [audience, setAudience] = useState("");
  const [context, setContext] = useState("");
  const [outputFormat, setOutputFormat] = useState("Let the model decide");
  const [tone, setTone] = useState("Neutral");
  const [length, setLength] = useState("Any");
  const [example, setExample] = useState("");
  const [rules, setRules] = useState("");
  const [categoryId, setCategoryId] = useState<string>("");
  const [builtResult, setBuiltResult] = useState<any | null>(null);
  const [variationView, setVariationView] = useState<"main" | "shorter" | "detailed">("main");
  const [loading, setLoading] = useState(false);

  // Tab 2: Interactive Clarity Engine (95% rubric) state
  const [draftInput, setDraftInput] = useState("");
  const [claritySession, setClaritySession] = useState<any | null>(null);
  const [questionAnswers, setQuestionAnswers] = useState<Record<number, string>>({});

  const handleBuildQuickForm = async (saveToLibrary: boolean) => {
    if (!task.trim()) {
      showToast("Please fill in 'WHAT SHOULD THE AI DO?' (required)");
      return;
    }
    setLoading(true);
    try {
      const res = await apiFetch("/api/librarian/build-form", {
        method: "POST",
        body: JSON.stringify({
          task,
          role,
          audience,
          context,
          output_format: outputFormat,
          tone,
          length,
          example,
          rules,
          platform: lastCopyProfile,
          save_to_library: saveToLibrary,
          category_id: categoryId || null,
        }),
      });
      setBuiltResult(res);
      if (saveToLibrary) {
        showToast("Prompt built and saved to library!");
        onPromptSaved();
      } else {
        showToast(`Prompt built (Clarity estimate: ${res.clarity.weighted_score}%)`);
      }
    } catch (e: any) {
      showToast(`Error: ${e.message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleStartClaritySession = async () => {
    if (!draftInput.trim()) return;
    setLoading(true);
    try {
      const res = await apiFetch("/api/librarian/clarity/start", {
        method: "POST",
        body: JSON.stringify({ draft: draftInput }),
      });
      setClaritySession(res);
      setQuestionAnswers({});
    } catch (e: any) {
      showToast(`Error: ${e.message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleSubmitClarityAnswers = async (forceProceed = false) => {
    if (!claritySession) return;
    const answersList = Object.values(questionAnswers).filter((v) => v && v.trim());
    if (!answersList.length && !forceProceed) {
      showToast("Please answer at least one clarifying question.");
      return;
    }
    setLoading(true);
    try {
      const res = await apiFetch(`/api/librarian/clarity/${claritySession.session_id}/answer`, {
        method: "POST",
        body: JSON.stringify({
          answers: answersList.length ? answersList : ["Proceed with current assumptions"],
          force_proceed: forceProceed,
        }),
      });
      setClaritySession(res);
      setQuestionAnswers({});
      if (res.draft_result) {
        setBuiltResult(res.draft_result);
      }
    } catch (e: any) {
      showToast(`Error: ${e.message}`);
    } finally {
      setLoading(false);
    }
  };

  const currentDisplayedPrompt = () => {
    if (!builtResult) return "";
    if (variationView === "shorter") return builtResult.variations?.shorter || builtResult.body;
    if (variationView === "detailed") return builtResult.variations?.detailed || builtResult.body;
    return builtResult.body;
  };

  return (
    <div className="space-y-6">
      {/* Dual-Tab Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-300 dark:border-zinc-800 pb-3">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setActiveTab("quick_form")}
            className={`px-4 py-2 text-sm font-bold uppercase tracking-wider border-2 transition ${
              activeTab === "quick_form"
                ? "bg-lime-400 text-zinc-950 border-zinc-950 shadow-[3px_3px_0px_0px_rgba(0,0,0,1)]"
                : "bg-zinc-100 dark:bg-zinc-800 text-zinc-700 dark:text-zinc-300 border-zinc-400 dark:border-zinc-700"
            }`}
          >
            1. Quick Form Builder
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("clarity_engine")}
            className={`px-4 py-2 text-sm font-bold uppercase tracking-wider border-2 transition flex items-center gap-2 ${
              activeTab === "clarity_engine"
                ? "bg-amber-500 text-zinc-950 border-zinc-950 shadow-[3px_3px_0px_0px_rgba(0,0,0,1)]"
                : "bg-zinc-100 dark:bg-zinc-800 text-zinc-700 dark:text-zinc-300 border-zinc-400 dark:border-zinc-700"
            }`}
          >
            <Sparkles className="w-4 h-4" />
            2. Interactive Clarity Engine (95% Rule)
          </button>
        </div>
        <span className="text-xs text-zinc-500 dark:text-zinc-400 font-mono">
          Mode B: Draft to Structured Prompt
        </span>
      </div>

      {activeTab === "quick_form" ? (
        /* TAB 1: Exact UI from Pasted image.png */
        <div className="bg-[#e8e8e5] dark:bg-zinc-900 border-2 border-zinc-900 dark:border-zinc-700 p-6 space-y-5 font-mono text-zinc-900 dark:text-zinc-100">
          <div>
            <label className="block text-xs font-bold uppercase tracking-wider mb-1.5">
              WHAT SHOULD THE AI DO?{" "}
              <span className="text-zinc-600 dark:text-zinc-400 font-normal lowercase">(required)</span>
            </label>
            <textarea
              rows={3}
              value={task}
              onChange={(e) => setTask(e.target.value)}
              placeholder="Write a cover letter for a junior data analyst job at a hospital"
              className="w-full p-3 bg-[#f7f7f5] dark:bg-zinc-950 border-2 border-zinc-900 dark:border-zinc-600 text-sm focus:outline-none focus:ring-2 focus:ring-lime-400"
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider mb-1.5">
                ROLE{" "}
                <span className="text-zinc-600 dark:text-zinc-400 font-normal lowercase">
                  (who it should act as)
                </span>
              </label>
              <input
                type="text"
                value={role}
                onChange={(e) => setRole(e.target.value)}
                placeholder="an experienced career coach"
                className="w-full p-2.5 bg-[#f7f7f5] dark:bg-zinc-950 border-2 border-zinc-900 dark:border-zinc-600 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider mb-1.5">
                AUDIENCE{" "}
                <span className="text-zinc-600 dark:text-zinc-400 font-normal lowercase">
                  (who reads the result)
                </span>
              </label>
              <input
                type="text"
                value={audience}
                onChange={(e) => setAudience(e.target.value)}
                placeholder="first-time buyers, my manager, 10th graders"
                className="w-full p-2.5 bg-[#f7f7f5] dark:bg-zinc-950 border-2 border-zinc-900 dark:border-zinc-600 text-sm"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-bold uppercase tracking-wider mb-1.5">
              CONTEXT{" "}
              <span className="text-zinc-600 dark:text-zinc-400 font-normal lowercase">
                (what it needs to know: facts, background, your draft)
              </span>
            </label>
            <textarea
              rows={3}
              value={context}
              onChange={(e) => setContext(e.target.value)}
              placeholder="Paste notes, data or the text to work on"
              className="w-full p-3 bg-[#f7f7f5] dark:bg-zinc-950 border-2 border-zinc-900 dark:border-zinc-600 text-sm"
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider mb-1.5">
                OUTPUT FORMAT
              </label>
              <select
                value={outputFormat}
                onChange={(e) => setOutputFormat(e.target.value)}
                className="w-full p-2.5 bg-[#f7f7f5] dark:bg-zinc-950 border-2 border-zinc-900 dark:border-zinc-600 text-sm"
              >
                <option value="Let the model decide">Let the model decide</option>
                <option value="Structured Markdown with headings & bullets">
                  Structured Markdown with headings &amp; bullets
                </option>
                <option value="Step-by-step action checklist">Step-by-step action checklist</option>
                <option value="Comparison table + executive summary">
                  Comparison table + executive summary
                </option>
                <option value="Strict JSON object">Strict JSON object</option>
                <option value="Email / message ready to send">Email / message ready to send</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider mb-1.5">
                TONE
              </label>
              <select
                value={tone}
                onChange={(e) => setTone(e.target.value)}
                className="w-full p-2.5 bg-[#f7f7f5] dark:bg-zinc-950 border-2 border-zinc-900 dark:border-zinc-600 text-sm ring-2 ring-lime-400"
              >
                <option value="Neutral">Neutral</option>
                <option value="Direct and authoritative">Direct and authoritative</option>
                <option value="Conversational and warm">Conversational and warm</option>
                <option value="Executive and concise">Executive and concise</option>
                <option value="Technical and precise">Technical and precise</option>
                <option value="Persuasive and conversion-focused">
                  Persuasive and conversion-focused
                </option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider mb-1.5">
                LENGTH
              </label>
              <select
                value={length}
                onChange={(e) => setLength(e.target.value)}
                className="w-full p-2.5 bg-[#f7f7f5] dark:bg-zinc-950 border-2 border-zinc-900 dark:border-zinc-600 text-sm"
              >
                <option value="Any">Any</option>
                <option value="Brief (under 200 words)">Brief (under 200 words)</option>
                <option value="Standard (300 to 500 words)">Standard (300 to 500 words)</option>
                <option value="Comprehensive (800+ words)">Comprehensive (800+ words)</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider mb-1.5">
                EXAMPLE{" "}
                <span className="text-zinc-600 dark:text-zinc-400 font-normal lowercase">
                  (optional: a sample of what good looks like)
                </span>
              </label>
              <input
                type="text"
                value={example}
                onChange={(e) => setExample(e.target.value)}
                placeholder="A line or two in the style you want"
                className="w-full p-2.5 bg-[#f7f7f5] dark:bg-zinc-950 border-2 border-zinc-900 dark:border-zinc-600 text-sm"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-bold uppercase tracking-wider mb-1.5">
              RULES{" "}
              <span className="text-zinc-600 dark:text-zinc-400 font-normal lowercase">
                (one per line: must do / must avoid)
              </span>
            </label>
            <textarea
              rows={3}
              value={rules}
              onChange={(e) => setRules(e.target.value)}
              placeholder={"Use US spelling\nNo jargon\nCite the source of every number"}
              className="w-full p-3 bg-[#f7f7f5] dark:bg-zinc-950 border-2 border-zinc-900 dark:border-zinc-600 text-sm"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 pt-2">
            <div className="flex items-center gap-3">
              <button
                type="button"
                disabled={loading}
                onClick={() => handleBuildQuickForm(false)}
                className="px-6 py-3 bg-[#b8ff01] hover:bg-[#a3e600] text-zinc-950 font-extrabold uppercase tracking-wider border-2 border-zinc-950 shadow-[4px_4px_0px_0px_rgba(0,0,0,1)] transition"
              >
                {loading ? "BUILDING..." : "BUILD PROMPT"}
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={() => handleBuildQuickForm(true)}
                className="px-4 py-3 bg-zinc-900 text-white hover:bg-zinc-800 font-bold text-xs uppercase tracking-wider border-2 border-zinc-950 flex items-center gap-2"
              >
                <Save className="w-4 h-4" />
                Build &amp; Save to Vault
              </button>
            </div>

            <div className="flex items-center gap-2">
              <span className="text-xs font-bold uppercase">Category:</span>
              <select
                value={categoryId}
                onChange={(e) => setCategoryId(e.target.value)}
                className="p-2 bg-[#f7f7f5] dark:bg-zinc-950 border-2 border-zinc-900 dark:border-zinc-600 text-xs"
              >
                <option value="">Auto / Default</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>
      ) : (
        /* TAB 2: Interactive Clarity Engine (Section 6.5 - The 95% Rule) */
        <div className="bg-white dark:bg-zinc-900 border border-zinc-300 dark:border-zinc-800 rounded-lg p-6 space-y-5">
          <div>
            <label className="block text-sm font-semibold mb-1">
              Paste your rough draft or prompt idea
            </label>
            <p className="text-xs text-zinc-500 dark:text-zinc-400 mb-2">
              The Librarian scores your draft across all 8 dimensions (Goal, Audience, Inputs,
              Output Format, Constraints, Success Criteria, Platform, Context) and asks up to 3
              questions per round until the Clarity estimate reaches 95% (and no dimension is below 80%).
            </p>
        <div className="flex flex-wrap gap-2">
              <textarea
                rows={3}
                value={draftInput}
                onChange={(e) => setDraftInput(e.target.value)}
                placeholder="e.g. I need a prompt that helps me write weekly jobsite safety briefings for my HVAC crew..."
                className="flex-1 p-3 rounded border border-zinc-300 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 text-sm font-mono"
              />
            </div>
            <button
              type="button"
              disabled={loading || !draftInput.trim()}
              onClick={handleStartClaritySession}
              className="mt-3 px-4 py-2 bg-amber-600 hover:bg-amber-500 text-zinc-950 rounded text-sm font-semibold"
            >
              Evaluate Clarity &amp; Start Session
            </button>
          </div>

          {claritySession && (
            <div className="border-t border-zinc-200 dark:border-zinc-800 pt-4 space-y-4">
              {/* Live Clarity Meter */}
              <div className="p-4 rounded-lg bg-zinc-100 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-800">
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center gap-2">
                    {claritySession.clarity.is_ready ? (
                      <CheckCircle2 className="w-5 h-5 text-emerald-500" />
                    ) : (
                      <AlertCircle className="w-5 h-5 text-amber-500" />
                    )}
                    <span className="font-bold text-sm">
                      {claritySession.clarity.label}: {claritySession.clarity.weighted_score}%
                    </span>
                    <span className="text-xs text-zinc-600 dark:text-zinc-400">
                      (Target: 95%+ weighted, min 80% per dimension | Round {claritySession.round_count})
                    </span>
                  </div>
                  <span className="text-xs font-mono px-2 py-0.5 rounded bg-amber-500/20 text-amber-700 dark:text-amber-400">
                    Weakest: {claritySession.clarity.weakest_dimension} (
                    {claritySession.clarity.min_dimension_score}%)
                  </span>
                </div>
                <div className="w-full h-2.5 bg-zinc-300 dark:bg-zinc-800 rounded-full overflow-hidden">
                  <div
                    className={`h-full transition-all ${
                      claritySession.clarity.is_ready ? "bg-emerald-500" : "bg-amber-500"
                    }`}
                    style={{ width: `${Math.min(100, claritySession.clarity.weighted_score)}%` }}
                  />
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mt-3">
                  {Object.entries(claritySession.clarity.dimensions).map(([dim, score]: [string, any]) => (
                    <div
                      key={dim}
                      className="text-xs p-1.5 rounded bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 flex justify-between"
                    >
                      <span className="truncate">{dim}</span>
                      <span className={`font-mono font-bold ${score >= 80 ? "text-emerald-600 dark:text-emerald-400" : "text-amber-700 dark:text-amber-400"}`}>
                        {score}%
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Clarifying Questions */}
              {claritySession.questions && claritySession.questions.length > 0 && (
                <div className="space-y-4">
                  <h4 className="text-sm font-bold">
                    Clarifying Questions (Max 3 per round):
                  </h4>
                  {claritySession.questions.map((q: any, idx: number) => (
                    <div
                      key={idx}
                      className="p-3 rounded border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 space-y-2"
                    >
                      <div className="text-xs font-mono text-amber-700 dark:text-amber-400 uppercase">
                        Dimension: {q.dimension}
                      </div>
                      <p className="text-sm font-medium">{q.question}</p>
                      <div className="flex flex-wrap gap-1.5">
                        {(q.options || []).map((opt: string) => (
                          <button
                            key={opt}
                            type="button"
                            onClick={() =>
                              setQuestionAnswers((prev) => ({
                                ...prev,
                                [idx]: `${q.dimension}: ${opt}`,
                              }))
                            }
                            className={`text-xs px-2.5 py-1 rounded border transition ${
                              questionAnswers[idx] === `${q.dimension}: ${opt}`
                                ? "bg-amber-600 text-zinc-950 border-amber-600"
                                : "bg-white dark:bg-zinc-900 border-zinc-300 dark:border-zinc-700 hover:border-amber-500"
                            }`}
                          >
                            {opt}
                          </button>
                        ))}
                      </div>
                      <input
                        type="text"
                        value={questionAnswers[idx] || ""}
                        onChange={(e) =>
                          setQuestionAnswers((prev) => ({ ...prev, [idx]: e.target.value }))
                        }
                        placeholder="Or type your custom answer..."
                        className="w-full p-2 text-xs rounded border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-900"
                      />
                    </div>
                  ))}

                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      disabled={loading}
                      onClick={() => handleSubmitClarityAnswers(false)}
                      className="px-4 py-2 bg-amber-600 hover:bg-amber-500 text-zinc-950 rounded text-sm font-semibold"
                    >
                      Submit Answers &amp; Re-Score
                    </button>
                    {claritySession.round_count >= 1 && (
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => handleSubmitClarityAnswers(true)}
                        className="px-3 py-2 border border-zinc-400 dark:border-zinc-700 rounded text-xs hover:bg-zinc-100 dark:hover:bg-zinc-800"
                      >
                        Proceed Now (List remaining assumptions at top)
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Built Prompt Result & Variations Preview */}
      {builtResult && (
        <div className="p-5 rounded-lg border-2 border-amber-500/60 bg-white dark:bg-zinc-900 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-bold">{builtResult.title}</h3>
              <p className="text-xs text-zinc-600 dark:text-zinc-400">{builtResult.summary}</p>
            </div>
            <div className="flex items-center gap-2">
              <div className="flex rounded border border-zinc-300 dark:border-zinc-700 overflow-hidden text-xs">
                <button
                  type="button"
                  onClick={() => setVariationView("main")}
                  className={`px-2.5 py-1 ${
                    variationView === "main" ? "bg-amber-600 text-zinc-950" : "bg-transparent"
                  }`}
                >
                  Standard 6-Section
                </button>
                <button
                  type="button"
                  onClick={() => setVariationView("shorter")}
                  className={`px-2.5 py-1 ${
                    variationView === "shorter" ? "bg-amber-600 text-zinc-950" : "bg-transparent"
                  }`}
                >
                  Shorter Variation
                </button>
                <button
                  type="button"
                  onClick={() => setVariationView("detailed")}
                  className={`px-2.5 py-1 ${
                    variationView === "detailed" ? "bg-amber-600 text-zinc-950" : "bg-transparent"
                  }`}
                >
                  Detailed Variation
                </button>
              </div>
              <button
                type="button"
                onClick={async () => {
                  await copyToClipboardWithFallback(currentDisplayedPrompt());
                  showToast("Copied built prompt to clipboard!");
                }}
                className="px-3 py-1.5 bg-amber-600 hover:bg-amber-500 text-zinc-950 rounded text-xs font-bold flex items-center gap-1.5"
              >
                <Copy className="w-3.5 h-3.5" />
                Copy Built Prompt
              </button>
            </div>
          </div>

          <pre className="p-4 rounded bg-zinc-100 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-800 text-xs font-mono whitespace-pre-wrap overflow-x-auto max-h-96">
            {currentDisplayedPrompt()}
          </pre>
        </div>
      )}
    </div>
  );
};
