document.addEventListener("DOMContentLoaded", async () => {
  const urlInput = document.getElementById("vaultUrl");
  const tokenInput = document.getElementById("vaultToken");
  const searchInput = document.getElementById("search");
  const resultsDiv = document.getElementById("results");

  const stored = await chrome.storage.local.get(["vaultUrl", "vaultToken"]);
  if (stored.vaultUrl) urlInput.value = stored.vaultUrl;
  if (stored.vaultToken) tokenInput.value = stored.vaultToken;

  document.getElementById("saveCfg").addEventListener("click", async () => {
    await chrome.storage.local.set({
      vaultUrl: urlInput.value.trim(),
      vaultToken: tokenInput.value.trim(),
    });
    loadPrompts("");
  });

  async function loadPrompts(q) {
    const { vaultUrl, vaultToken } = await chrome.storage.local.get(["vaultUrl", "vaultToken"]);
    if (!vaultUrl || !vaultToken) {
      resultsDiv.innerHTML = "<div style='font-size:11px;color:#a1a1aa'>Configure your Vault URL & PAT below.</div>";
      return;
    }
    try {
      const base = vaultUrl.replace(/\/$/, "");
      const resp = await fetch(`${base}/api/prompts?q=${encodeURIComponent(q)}`, {
        headers: { Authorization: `Bearer ${vaultToken}` },
      });
      const list = await resp.json();
      // Favorites first
      list.sort((a, b) => (b.is_favorite ? 1 : 0) - (a.is_favorite ? 1 : 0));
      resultsDiv.innerHTML = "";
      list.slice(0, 8).forEach((p) => {
        const row = document.createElement("div");
        row.className = "item";
        row.innerHTML = `<span>${p.is_favorite ? "★ " : ""}${p.title}</span>`;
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
      resultsDiv.innerHTML = `<div style='font-size:11px;color:#f87171'>Error: ${e.message}</div>`;
    }
  }

  searchInput.addEventListener("input", (e) => loadPrompts(e.target.value));
  loadPrompts("");
});
