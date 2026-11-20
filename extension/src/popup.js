document.addEventListener("DOMContentLoaded", async () => {
  const urlInput = document.getElementById("vaultUrl");
  const tokenInput = document.getElementById("vaultToken");
  const searchInput = document.getElementById("search");
  const resultsDiv = document.getElementById("results");

  const stored = await chrome.storage.local.get(["vaultUrl", "vaultToken"]);
  if (stored.vaultUrl) urlInput.value = stored.vaultUrl;
  if (stored.vaultToken) tokenInput.value = stored.vaultToken;

  function showMessage(text, color) {
    resultsDiv.replaceChildren();
    const msg = document.createElement("div");
    msg.style.fontSize = "11px";
    msg.style.color = color;
    msg.textContent = text;
    resultsDiv.appendChild(msg);
  }

  document.getElementById("saveCfg").addEventListener("click", async () => {
    const vaultUrl = urlInput.value.trim();
    let origin;
    try {
      const parsed = new URL(vaultUrl);
      if (parsed.protocol !== "https:" && parsed.protocol !== "http:") throw new Error("bad scheme");
      origin = `${parsed.origin}/*`;
    } catch {
      showMessage("Vault URL must start with http:// or https://", "#f87171");
      return;
    }
    // The extension may only call hosts the user grants, so ask for this vault's origin.
    const granted = await chrome.permissions.request({ origins: [origin] });
    if (!granted) {
      showMessage("Permission to reach your Vault was denied.", "#f87171");
      return;
    }
    await chrome.storage.local.set({
      vaultUrl,
      vaultToken: tokenInput.value.trim(),
    });
    loadPrompts("");
  });

  async function loadPrompts(q) {
    const { vaultUrl, vaultToken } = await chrome.storage.local.get(["vaultUrl", "vaultToken"]);
    if (!vaultUrl || !vaultToken) {
      showMessage("Configure your Vault URL & PAT below.", "#a1a1aa");
      return;
    }
    try {
      const base = vaultUrl.replace(/\/$/, "");
      const resp = await fetch(`${base}/api/prompts?q=${encodeURIComponent(q)}`, {
        headers: { Authorization: `Bearer ${vaultToken}` },
      });
      if (!resp.ok) throw new Error(`Vault returned HTTP ${resp.status}`);
      const list = await resp.json();
      // Favorites first
      list.sort((a, b) => (b.is_favorite ? 1 : 0) - (a.is_favorite ? 1 : 0));
      resultsDiv.replaceChildren();
      list.slice(0, 8).forEach((p) => {
        const row = document.createElement("div");
        row.className = "item";
        const label = document.createElement("span");
        // Prompt titles can come from imported content, so never render them as HTML.
        label.textContent = `${p.is_favorite ? "★ " : ""}${p.title}`;
        row.appendChild(label);
        const btn = document.createElement("button");
        btn.textContent = "Insert";
        btn.onclick = async () => {
          const copyResp = await fetch(`${base}/api/prompts/${p.id}/copy`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${vaultToken}`,
            },
            body: JSON.stringify({ profile_id: "generic", format: "plain" }),
          });
          if (!copyResp.ok) {
            btn.textContent = "Failed";
            return;
          }
          const data = await copyResp.json();
          const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
          if (tab?.id) {
            chrome.tabs.sendMessage(tab.id, { type: "PV_INSERT_PROMPT", text: data.text }, (res) => {
              if (!res || !res.inserted) {
                navigator.clipboard.writeText(data.text);
                btn.textContent = "Copied!";
              } else {
                btn.textContent = "Inserted!";
              }
            });
          }
        };
        row.appendChild(btn);
        resultsDiv.appendChild(row);
      });
    } catch (e) {
      showMessage(`Error: ${e.message}`, "#f87171");
    }
  }

  searchInput.addEventListener("input", (e) => loadPrompts(e.target.value));
  loadPrompts("");
});
