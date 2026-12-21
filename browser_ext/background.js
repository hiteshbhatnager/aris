// NOVA Browser Bridge — Manifest V3 Service Worker (plain JS, zero dependencies)
const HOST_NAME = "com.nova.browser_bridge";
let port = null;
let pushTimer = null;

function connectHost() {
  if (port) return;
  try {
    port = chrome.runtime.connectNative(HOST_NAME);
  } catch (err) {
    port = null;
    return;
  }

  port.onMessage.addListener(async (msg) => {
    if (!msg || typeof msg !== "object") return;
    const reqId = msg.req_id || "";
    const cmd = msg.cmd || "";
    try {
      if (cmd === "list_tabs") {
        const tabs = await chrome.tabs.query({});
        sendSafe({
          req_id: reqId,
          ok: true,
          tabs: tabs.map((t) => ({
            id: String(t.id),
            windowId: t.windowId,
            active: Boolean(t.active),
            title: String(t.title || ""),
            url: String(t.url || ""),
          })),
        });
      } else if (cmd === "activate_tab") {
        const id = Number(msg.tab_id);
        const tab = await chrome.tabs.update(id, { active: true });
        if (tab && tab.windowId != null) {
          await chrome.windows.update(tab.windowId, { focused: true });
        }
        sendSafe({ req_id: reqId, ok: true });
      } else if (cmd === "open_tab") {
        const url = String(msg.url || "about:blank");
        if (!/^https?:\/\//i.test(url) && url !== "about:blank") {
          sendSafe({ req_id: reqId, ok: false, error: "Blocked non-HTTP URL" });
          return;
        }
        const tab = await chrome.tabs.create({ url });
        sendSafe({ req_id: reqId, ok: true, tab_id: String(tab.id) });
      } else if (cmd === "close_tab") {
        await chrome.tabs.remove(Number(msg.tab_id));
        sendSafe({ req_id: reqId, ok: true });
      } else if (cmd === "navigate_tab") {
        const url = String(msg.url || "");
        if (!/^https?:\/\//i.test(url)) {
          sendSafe({ req_id: reqId, ok: false, error: "Blocked non-HTTP URL" });
          return;
        }
        await chrome.tabs.update(Number(msg.tab_id), { url, active: true });
        sendSafe({ req_id: reqId, ok: true });
      } else if (cmd === "control_media") {
        const tabId = Number(msg.tab_id);
        const action = msg.action === "pause" ? "pause" : "play";
        await chrome.scripting.executeScript({
          target: { tabId },
          func: (act) => {
            document.querySelectorAll("video,audio").forEach((m) => {
              if (act === "pause") m.pause();
              else m.play().catch(() => {});
            });
          },
          args: [action],
        });
        sendSafe({ req_id: reqId, ok: true });
      } else {
        sendSafe({ req_id: reqId, ok: false, error: "Unknown command" });
      }
    } catch (err) {
      sendSafe({ req_id: reqId, ok: false, error: String(err) });
    }
  });

  port.onDisconnect.addListener(() => {
    port = null;
    if (pushTimer) {
      clearInterval(pushTimer);
      pushTimer = null;
    }
  });

  pushTabs();
  if (!pushTimer) {
    pushTimer = setInterval(pushTabs, 3000);
  }
}

async function pushTabs() {
  if (!port) return;
  try {
    const tabs = await chrome.tabs.query({});
    sendSafe({
      type: "tabs_snapshot",
      tabs: tabs.map((t) => ({
        id: String(t.id),
        windowId: t.windowId,
        active: Boolean(t.active),
        title: String(t.title || ""),
        url: String(t.url || ""),
      })),
    });
  } catch (_) {}
}

function sendSafe(obj) {
  if (!port) return;
  try {
    port.postMessage(obj);
  } catch (_) {}
}

chrome.runtime.onInstalled.addListener(connectHost);
chrome.runtime.onStartup.addListener(connectHost);
chrome.tabs.onActivated.addListener(() => { connectHost(); pushTabs(); });
chrome.tabs.onUpdated.addListener((_id, info) => {
  if (info.status === "complete" || info.title) { connectHost(); pushTabs(); }
});
chrome.tabs.onRemoved.addListener(() => { connectHost(); pushTabs(); });
connectHost();
