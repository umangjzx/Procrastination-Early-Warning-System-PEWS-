let switchesLastInterval = 0;

chrome.tabs.onActivated.addListener(() => {
  switchesLastInterval += 1;
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.status === "complete") {
    switchesLastInterval += 1;
  }
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.type === "getTabSwitches") {
    sendResponse({ tab_switches: switchesLastInterval });
    switchesLastInterval = 0;
    return false;
  }
  if (message.type === "collect") {
    fetch("http://127.0.0.1:8000/collect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(message.payload)
    })
      .then((res) => res.json())
      .then((data) => sendResponse(data))
      .catch((err) => sendResponse({ error: String(err) }));
    return true; // keep the channel open for the async reply
  }
  return false;
});
