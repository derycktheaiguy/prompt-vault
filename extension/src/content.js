(async function initPromptVaultPanel() {
  const selectorsUrl = chrome.runtime.getURL("selectors.json");
  let selectorConfig = { platforms: {} };
  try {
    const resp = await fetch(selectorsUrl);
    selectorConfig = await resp.json();
  } catch (err) {
    console.warn("Prompt Vault: Could not load selectors.json", err);
  }

  const host = window.location.hostname;
  const platformSpec = selectorConfig.platforms[host] || {
    profile_id: "generic",
    selectors: ["textarea", "div[contenteditable='true']"],
  };

  function insertTextIntoChatBox(text) {
    for (const sel of platformSpec.selectors) {
      const el = document.querySelector(sel);
      if (!el) continue;
      el.focus();
      if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") {
        el.value = text;
        el.dispatchEvent(new Event("input", { bubbles: true }));
        return { inserted: true, selector: sel };
      }
      if (el.isContentEditable) {
        el.innerText = text;
        el.dispatchEvent(new InputEvent("input", { bubbles: true, data: text }));
        return { inserted: true, selector: sel };
      }
    }
    // Clipboard fallback when chat site changes layout
    navigator.clipboard.writeText(text);
    return { inserted: false, fallback: "clipboard" };
  }

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg.type === "PV_INSERT_PROMPT") {
      const outcome = insertTextIntoChatBox(msg.text);
      sendResponse(outcome);
    }
    return true;
  });
})();
