chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "save-to-prompt-vault",
    title: "Save selection to Prompt Vault Inbox",
    contexts: ["selection"],
  });
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId !== "save-to-prompt-vault" || !info.selectionText) return;
  const { vaultUrl, vaultToken } = await chrome.storage.local.get(["vaultUrl", "vaultToken"]);
  if (!vaultUrl || !vaultToken) {
    console.warn("Prompt Vault URL or Personal Access Token not configured in extension popup.");
    return;
  }
  const endpoint = `${vaultUrl.replace(/\/$/, "")}/api/inbox/capture`;
  await fetch(endpoint, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${vaultToken}`,
    },
    body: JSON.stringify({
      text: info.selectionText,
      source: "Browser Extension",
      source_url: tab?.url || info.pageUrl || null,
      run_auto_file: true,
    }),
  });
});
