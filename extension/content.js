console.log("PEWS content script loaded");
let lastScrollY = window.scrollY;
let lastMouseX = 0;
let lastMouseY = 0;
let mouseDistance = 0;
let lastActivityTime = Date.now();

function resetMouseBase(e) {
  lastMouseX = e.clientX;
  lastMouseY = e.clientY;
}
window.addEventListener("mousemove", resetMouseBase, { once: true });

document.addEventListener("mousemove", (e) => {
  const dx = e.clientX - lastMouseX;
  const dy = e.clientY - lastMouseY;
  mouseDistance += Math.hypot(dx, dy);
  lastMouseX = e.clientX;
  lastMouseY = e.clientY;
  lastActivityTime = Date.now();
});

document.addEventListener("scroll", () => {
  lastActivityTime = Date.now();
});

function collectAndSend() {
  // Background tabs would each report a made-up "idle" reading and steal the tab-switch count.
  if (document.visibilityState !== "visible") return;

  const now = Date.now();
  const scrollSpeed = Math.abs(window.scrollY - lastScrollY); // pixels per interval (3 seconds)
  lastScrollY = window.scrollY;
  const idleTime = now - lastActivityTime;

  chrome.runtime.sendMessage({ type: "getTabSwitches" }, (response) => {
    if (chrome.runtime.lastError) return; // extension reloaded; this tab's script is stale

    const payload = {
      tab_switches: response?.tab_switches ?? 0,
      scroll_speed: scrollSpeed,
      mouse_distance: mouseDistance,
      idle_time: idleTime,
      // Only the site's origin leaves the page, never the path or query string.
      url: window.location.origin
    };
    mouseDistance = 0;

    // The service worker makes the request: a content script's fetch carries the page's origin,
    // which the backend's CORS rule (extension + localhost only) correctly refuses.
    chrome.runtime.sendMessage({ type: "collect", payload }, (result) => {
      if (chrome.runtime.lastError || !result || result.error) return;
      const score = result.distraction_probability;
      if (score >= 70) showWarningOverlay(score);
    });
  });
}

function showWarningOverlay(score) {
  let existing = document.getElementById("pews-overlay");
  if (existing) {
    existing.remove();
  }

  const overlay = document.createElement("div");
  overlay.id = "pews-overlay";
  overlay.style.position = "fixed";
  overlay.style.top = "10px";
  overlay.style.right = "10px";
  overlay.style.zIndex = "999999";
  overlay.style.padding = "10px 14px";
  overlay.style.background = "rgba(220, 38, 38, 0.95)";
  overlay.style.color = "#fff";
  overlay.style.borderRadius = "999px";
  overlay.style.fontSize = "13px";
  overlay.style.fontFamily = "system-ui, sans-serif";
  overlay.style.boxShadow = "0 10px 30px rgba(0,0,0,0.2)";

  overlay.textContent =
    "🔥 Distraction risk: " + score + "% – take a 2-min break?";

  document.body.appendChild(overlay);

  setTimeout(() => {
    overlay.remove();
  }, 4000);
}

// send every 3s
setInterval(collectAndSend, 3000);
