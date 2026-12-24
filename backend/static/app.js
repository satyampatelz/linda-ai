/* Linda chat UI — polls the backend for live task steps. No build step. */
(function () {
  "use strict";

  var messagesEl = document.getElementById("messages");
  var stepsEl = document.getElementById("steps");
  var stepsCol = document.getElementById("stepsCol");
  var stepsBtn = document.getElementById("stepsBtn");
  var stepsClose = document.getElementById("stepsClose");
  var browserLive = document.getElementById("browserLive");
  var browserLiveImg = document.getElementById("browserLiveImg");
  var browserLiveStatus = document.getElementById("browserLiveStatus");
  var browserLiveUrl = document.getElementById("browserLiveUrl");
  var browserControlBtn = document.getElementById("browserControlBtn");
  var browserOpenBtn = document.getElementById("browserOpenBtn");
  var browserStopBtn = document.getElementById("browserStopBtn");
  var browserOverlay = document.getElementById("browserOverlay");
  var browserOverlayImg = document.getElementById("browserOverlayImg");
  var browserViewport = document.getElementById("browserViewport");
  var browserTabsEl = document.getElementById("browserTabs");
  var browserNewTabBtn = document.getElementById("browserNewTab");
  var browserMinBtn = document.getElementById("browserMinBtn");
  var browserCloseBtn = document.getElementById("browserCloseBtn");
  var browserBackBtn = document.getElementById("browserBackBtn");
  var browserFwdBtn = document.getElementById("browserFwdBtn");
  var browserReloadBtn = document.getElementById("browserReloadBtn");
  var browserAddr = document.getElementById("browserAddr");
  var browserOverlayStatus = document.getElementById("browserOverlayStatus");
  var browserWatchHint = document.getElementById("browserWatchHint");
  var browserPill = document.getElementById("browserPill");
  var browserPillText = document.getElementById("browserPillText");
  var backdrop = document.getElementById("sheetBackdrop");
  var statusPill = document.getElementById("statusPill");
  var approvalCard = document.getElementById("approvalCard");
  var approvalToastShown = false;
  var approvalDetail = document.getElementById("approvalDetail");
  var inputEl = document.getElementById("input");
  var sendBtn = document.getElementById("sendBtn");
  var stopBtn = document.getElementById("stopBtn");
  var micBtn = document.getElementById("micBtn");
  var listenHint = document.getElementById("listenHint");
  var form = document.getElementById("composer");
  var offlineBanner = document.getElementById("offlineBanner");
  var editHint = document.getElementById("editHint");
  var editCancelBtn = document.getElementById("editCancelBtn");
  var attachBtn = document.getElementById("attachBtn");
  var fileInput = document.getElementById("fileInput");
  var splash = document.getElementById("splash");

  // Settings modal
  var settingsModal = document.getElementById("settingsModal");
  var settingsBtn = document.getElementById("settingsBtn");
  var settingsClose = document.getElementById("settingsClose");
  var settingsSave = document.getElementById("settingsSave");
  var settingsMsg = document.getElementById("settingsMsg");
  var setProvider = document.getElementById("setProvider");
  var setProviderKey = document.getElementById("setProviderKey");
  var viewKeyBtn = document.getElementById("viewKeyBtn");
  var removeKeyBtn = document.getElementById("removeKeyBtn");
  var removeKeyModal = document.getElementById("removeKeyModal");
  var removeKeyText = document.getElementById("removeKeyText");
  var removeKeyCancel = document.getElementById("removeKeyCancel");
  var removeKeyConfirm = document.getElementById("removeKeyConfirm");
  var providerKeyState = document.getElementById("providerKeyState");
  var providerKeyLabel = document.getElementById("providerKeyLabel");
  var providerKeyHint = document.getElementById("providerKeyHint");
  var testProviderBtn = document.getElementById("testProviderBtn");
  var testProviderMsg = document.getElementById("testProviderMsg");
  var setProviderModel = document.getElementById("setProviderModel");
  var providerModelLabel = document.getElementById("providerModelLabel");
  var setApproval = document.getElementById("setApproval");
  var setBrowser = document.getElementById("setBrowser");
  var setMaxSteps = document.getElementById("setMaxSteps");
  var setApiToken = document.getElementById("setApiToken");
  var setAutoSpeak = document.getElementById("setAutoSpeak");
  var setDarkMode = document.getElementById("setDarkMode");
  var setFontSize = document.getElementById("setFontSize");
  var setNotifyFinish = document.getElementById("setNotifyFinish");
  var installAppBtn = document.getElementById("installAppBtn");
  var backupExportBtn = document.getElementById("backupExportBtn");
  var backupRestoreBtn = document.getElementById("backupRestoreBtn");
  var backupFileInput = document.getElementById("backupFileInput");
  var backupMsgEl = document.getElementById("backupMsg");
  var tourBtn = document.getElementById("tourBtn");
  // No messaging fields here (v0.7): WhatsApp/Instagram auto-reply is
  // controlled by talking to Linda in chat; tokens live in .env only.

  // Health modal
  var healthModal = document.getElementById("healthModal");
  var healthBtn = document.getElementById("healthBtn");
  var healthClose = document.getElementById("healthClose");
  var healthRefresh = document.getElementById("healthRefresh");
  var healthList = document.getElementById("healthList");
  var healthMsg = document.getElementById("healthMsg");

  // Activity modal (past tasks, from the saved log)
  var activityBtn = document.getElementById("activityBtn");
  var activityModal = document.getElementById("activityModal");
  var activityClose = document.getElementById("activityClose");
  var activityRefresh = document.getElementById("activityRefresh");
  var activityList = document.getElementById("activityList");

  // Welcome tour modal
  var tourModal = document.getElementById("tourModal");
  var tourClose = document.getElementById("tourClose");
  var tourSkip = document.getElementById("tourSkip");
  var tourBack = document.getElementById("tourBack");
  var tourNext = document.getElementById("tourNext");
  var tourStepTitle = document.getElementById("tourStepTitle");
  var tourStepText = document.getElementById("tourStepText");
  var tourDots = document.getElementById("tourDots");


  var newChatBtn = document.getElementById("newChatBtn");
  var chatsModal = document.getElementById("chatsModal");
  var chatsClose = document.getElementById("chatsClose");
  var chatsList = document.getElementById("chatsList");
  var chatsSearch = document.getElementById("chatsSearch");
  var newChatBtn2 = document.getElementById("newChatBtn2");

  var toastEl = document.getElementById("toast");
  var replyAnnouncer = document.getElementById("replyAnnouncer");
  var toastTimer = null;

  // ---- Server API token (cloud servers only) ----
  // When the server has API_TOKEN set in .env, every API call needs the
  // Bearer token. It lives in this browser only (localStorage) and is
  // sent nowhere except this server. On a laptop server (no token set)
  // this does nothing at all — no prompt, no header.
  var TOKEN_KEY = "linda_api_token";
  var tokenAsked = false;
  var tokenPromptPromise = null; // shared by concurrent 401s (below)
  function getToken() { try { return localStorage.getItem(TOKEN_KEY) || ""; } catch (e) { return ""; } }
  function setToken(t) { try { localStorage.setItem(TOKEN_KEY, t || ""); } catch (e) {} }

  // The token is for THIS server only. A URL the server hands us
  // (e.g. a browser-step screenshot) could point anywhere, and the
  // Authorization header must never ride along cross-origin.
  function isSameOriginUrl(url) {
    try {
      return new URL(url, window.location.href).origin ===
        window.location.origin;
    } catch (e) { return false; }
  }

  function promptForToken() {
    if (tokenPromptPromise) return tokenPromptPromise; // join, don't re-ask
    if (tokenAsked) return Promise.resolve(""); // one prompt max per page load
    tokenAsked = true;
    var p = new Promise(function (resolve) {
      var t = window.prompt("This server needs an API token (set as API_TOKEN in the server's .env). Enter the token:");
      if (t && t.trim()) {
        setToken(t.trim());
        resolve(t.trim());
      } else {
        resolve("");
      }
    });
    tokenPromptPromise = p;
    // Clear once settled: a LATER 401 (wrong token) must neither
    // prompt again nor retry with the same token. Concurrent 401s
    // arriving after this still retry via the token-changed check
    // in apiFetch.
    p.then(function () {
      if (tokenPromptPromise === p) tokenPromptPromise = null;
    });
    return p;
  }

  function apiFetch(url, options, retried) {
    options = options || {};
    var headers = {};
    var k;
    for (k in options.headers) headers[k] = options.headers[k];
    var token = isSameOriginUrl(url) ? getToken() : "";
    if (token) headers["Authorization"] = "Bearer " + token;
    else delete headers["Authorization"]; // never leak it cross-origin
    options.headers = headers;
    return fetch(url, options).then(function (resp) {
      if (resp.status !== 401 || retried || !isSameOriginUrl(url)) {
        return resp;
      }
      // Another in-flight request may already have prompted and
      // stored a token while this one was out — retry once with it
      // instead of returning the 401 (or prompting a second time).
      var current = getToken();
      if (current && current !== token) return apiFetch(url, options, true);
      return promptForToken().then(function (t) {
        return t ? apiFetch(url, options, true) : resp; // retry once
      });
    });
  }

  var currentTaskId = null;
  // True from the moment a send starts until the server answers with
  // a task id. currentTaskId alone left a window where a second
  // Enter / retry / chat switch slipped through (the typed message
  // was cleared from the composer, then silently dropped).
  var sending = false;
  function taskBusy() { return !!(currentTaskId || sending); }
  var taskStartedAt = 0; // when the current task was sent (for the
  // "still working" line — a long first reply shows nothing new, and
  // a frozen spinner alone looks like the app died)
  var pollTimer = null;
  var renderedSteps = 0;
  var lastShotUrl = "";
  var liveShotObjectUrl = "";
  var agentBubble = null;
  var agentStepLine = null;
  var healthAutoShown = false;
  // True once a health check has settled with everything green. The
  // welcome tour waits for this (see the first-run block at the end
  // of init) so it never stacks over the Status warning.
  var healthSettledOk = false;
  var currentConversationId = null; // side chat currently open
  var chatHistoryGen = 0; // guards the history race (see loadChatHistory)
  var historyLoading = false; // open chat's history fetch in flight
  var historyLoadFailed = false; // ...or failed: send/edit blocked
  // until it loads (see loadChatHistory)
  var conversations = []; // all side chats, most recently active first
  var lastUserText = ""; // last message the user sent (for the retry button)
  var chatSearchQuery = ""; // chats-modal search text ("" = show all)
  var chatSearchTimer = null;
  var chatMsgCount = 0; // messages rendered in the open chat (user + agent)
  var editingMsg = null; // { keep: N } while the user edits message N
  var deferredInstallPrompt = null; // stashed beforeinstallprompt event
  var offlineRetryTimer = null; // auto-reconnect timer while offline
  var offlineRetryStep = 0; // index into OFFLINE_BACKOFF

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  // True while a whole history transcript is being rendered: per-bubble
  // scrolling then is wasted layout work, and the final jump must be
  // instant — with CSS smooth scrolling, opening a 200-message chat
  // crawled ~2s through the whole transcript before reaching the
  // latest message.
  var batchRendering = false;
  function scrollChat(instant) {
    if (batchRendering && !instant) return;
    if (instant) {
      var prev = messagesEl.style.scrollBehavior;
      messagesEl.style.scrollBehavior = "auto";
      messagesEl.scrollTop = messagesEl.scrollHeight;
      messagesEl.style.scrollBehavior = prev;
    } else {
      messagesEl.scrollTop = messagesEl.scrollHeight;
    }
  }

  function showToast(text, isError) {
    toastEl.textContent = text;
    toastEl.className = "toast" + (isError ? " toast-error" : "");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toastEl.classList.add("hidden");
    }, 3500);
  }

  // Screen-reader announcer for final replies: the agent bubble
  // updates in place, which assistive tech does not announce on
  // its own. Clear first, then set on a tick, so a reply identical
  // to the previous one is still announced.
  function announceReply(text) {
    if (!replyAnnouncer || !text) return;
    replyAnnouncer.textContent = "";
    setTimeout(function () {
      replyAnnouncer.textContent = "Linda: " + text;
    }, 50);
  }

  // ---- Dark mode (Settings toggle, browser-only, default light) ----
  // Persisted in localStorage as "linda-dark-mode" ("1"/"0"); applied
  // via [data-theme="dark"] on <html> — the dark palette lives in
  // style.css. An inline script in index.html applies it before first
  // paint so there is no light flash on reload.
  var DARK_MODE_KEY = "linda-dark-mode";
  function isDarkMode() {
    try { return localStorage.getItem(DARK_MODE_KEY) === "1"; } catch (e) { return false; }
  }
  function applyDarkMode(on) {
    document.documentElement.setAttribute("data-theme", on ? "dark" : "light");
    try { localStorage.setItem(DARK_MODE_KEY, on ? "1" : "0"); } catch (e) {}
    if (setDarkMode) setDarkMode.checked = !!on;
  }
  function loadDarkMode() { applyDarkMode(isDarkMode()); }
  if (setDarkMode) {
    setDarkMode.addEventListener("change", function () {
      applyDarkMode(setDarkMode.checked);
    });
  }

  // ---- Text size (Settings select, browser-only, default medium) ----
  // Persisted in localStorage as "linda-font-size" ("small"/"medium"/
  // "large"); applied via [data-font-size] on <html> — the sizes live
  // in style.css. An inline script in index.html applies it before
  // first paint, like dark mode, so there is no size flash on reload.
  var FONT_SIZE_KEY = "linda-font-size";
  function getFontSize() {
    try {
      var v = localStorage.getItem(FONT_SIZE_KEY);
      return (v === "small" || v === "large") ? v : "medium";
    } catch (e) { return "medium"; }
  }
  function applyFontSize(size) {
    size = (size === "small" || size === "large") ? size : "medium";
    if (size === "medium") {
      document.documentElement.removeAttribute("data-font-size");
    } else {
      document.documentElement.setAttribute("data-font-size", size);
    }
    try { localStorage.setItem(FONT_SIZE_KEY, size); } catch (e) {}
    if (setFontSize) setFontSize.value = size;
  }
  function loadFontSize() { applyFontSize(getFontSize()); }
  if (setFontSize) {
    setFontSize.addEventListener("change", function () {
      applyFontSize(setFontSize.value);
    });
  }

  // ---- Task-finish notifications (Settings toggle, browser-only) ----
  // Off by default. Turning it on asks the browser for permission
  // (once); a finished task then shows a system notification — but
  // only when this tab is in the background, since the chat already
  // shows the reply when you're looking at it.
  var NOTIFY_KEY = "linda-notify-finish";
  function notifyOnFinishEnabled() {
    try { return localStorage.getItem(NOTIFY_KEY) === "1"; } catch (e) { return false; }
  }
  function setNotifyOnFinishEnabled(on) {
    try { localStorage.setItem(NOTIFY_KEY, on ? "1" : "0"); } catch (e) {}
    if (setNotifyFinish) setNotifyFinish.checked = !!on;
  }
  function notifyTaskFinished(status, text) {
    if (!notifyOnFinishEnabled()) return;
    if (!("Notification" in window)) return;
    if (Notification.permission !== "granted") return;
    if (!document.hidden) return; // you're looking at the reply already
    var title = status === "done" ? "Linda — task finished"
      : status === "stopped" ? "Linda — task stopped"
      : "Linda — task failed";
    var body = String(text || "").replace(/\s+/g, " ").trim().slice(0, 120)
      || "Your task is done.";
    try {
      new Notification(title, { body: body, icon: "/icons/icon-192.png" });
    } catch (e) { /* notifications are a bonus, never a crash */ }
  }
  if (setNotifyFinish) {
    setNotifyFinish.addEventListener("change", function () {
      if (!setNotifyFinish.checked) {
        setNotifyOnFinishEnabled(false);
        return;
      }
      if (!("Notification" in window)) {
        showToast("This browser doesn't support notifications.", true);
        setNotifyFinish.checked = false;
        return;
      }
      if (Notification.permission === "granted") {
        setNotifyOnFinishEnabled(true);
        return;
      }
      if (Notification.permission === "denied") {
        showToast("Notifications are blocked for this site — allow them in your browser settings first.", true);
        setNotifyFinish.checked = false;
        return;
      }
      // The permission prompt is async: if the user turns the toggle
      // back off while it is up, a late "granted" must not switch
      // notifications on behind their back. Older Safari also takes
      // a callback and returns undefined instead of a Promise —
      // calling .then on that threw and left the toggle stuck on.
      var settled = false;
      var onPerm = function (perm) {
        if (settled) return;
        settled = true;
        if (!setNotifyFinish.checked) return; // user changed their mind
        if (perm === "granted") {
          setNotifyOnFinishEnabled(true);
          showToast("Notifications on — Linda will tell you when a task finishes.");
        } else {
          setNotifyFinish.checked = false;
          showToast("Notifications need permission — the toggle stays off.", true);
        }
      };
      try {
        var req = Notification.requestPermission(onPerm);
        if (req && typeof req.then === "function") {
          req.then(onPerm).catch(function () {
            if (setNotifyFinish.checked) setNotifyFinish.checked = false;
          });
        }
      } catch (e) {
        setNotifyFinish.checked = false;
      }
    });
  }

  function addBubble(role, html, isError, when) {
    var msg = document.createElement("div");
    msg.className = "msg " + role;
    // Message index inside the open chat (0-based, user + agent in
    // order) — the edit button needs it for the truncate call.
    if (role === "user" || role === "agent") {
      msg.dataset.msgIndex = chatMsgCount;
      chatMsgCount++;
    }
    var bubble = document.createElement("div");
    bubble.className = "bubble" + (isError ? " error" : "");
    bubble.innerHTML = html;
    msg.appendChild(bubble);
    // Agent messages get a speaker button (hidden until the reply is final).
    if (role === "agent") attachSpeakButton(msg, bubble);
    // Every message gets a copy button (agent's stays hidden until the
    // reply is final, like the speaker button).
    attachCopyButton(msg, bubble, role === "agent");
    // User messages get an edit button — it loads the text back into
    // the composer for editing (see startEditMessage).
    if (role === "user") attachEditButton(msg, bubble);
    // Agent messages also get a retry button — hidden unless the reply
    // is an error (unhidden at finish/history time for error replies).
    if (role === "agent") attachRetryButton(msg, bubble);
    // HH:MM under the bubble — the stored time for history messages,
    // render time for fresh ones.
    var timeEl = document.createElement("div");
    timeEl.className = "msg-time";
    timeEl.textContent = formatMsgTime(when);
    msg.appendChild(timeEl);
    messagesEl.appendChild(msg);
    scrollChat();
    return bubble;
  }

  // "14:05" from an ISO timestamp (history) or right now (fresh).
  function formatMsgTime(when) {
    var d = when ? new Date(when) : new Date();
    if (isNaN(d.getTime())) d = new Date();
    function pad(n) { return (n < 10 ? "0" : "") + n; }
    return pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  // ---- Voice: mic input + spoken replies (fully client-side, free) ----
  // Speech recognition + synthesis run in the browser itself — no API
  // key, no server cost, no backend change. Everything is wrapped in
  // feature checks: browsers without these APIs just don't get the
  // buttons (or get a clean hint), and the app works exactly as before.
  var SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  var ttsSupported = ("speechSynthesis" in window) && ("SpeechSynthesisUtterance" in window);
  var AUTO_SPEAK_KEY = "linda_auto_speak";
  var recognition = null;
  var listening = false;
  var recogRestarting = false;
  var recogLangTriedHi = false;
  var speakingBtn = null; // the .speak-btn currently reading aloud

  function autoSpeakEnabled() {
    try { return localStorage.getItem(AUTO_SPEAK_KEY) === "1"; } catch (e) { return false; }
  }
  function setAutoSpeakEnabled(on) {
    try { localStorage.setItem(AUTO_SPEAK_KEY, on ? "1" : "0"); } catch (e) {}
  }

  // --- Mic input (SpeechRecognition) ---
  function setListeningUI(on) {
    listening = on;
    micBtn.classList.toggle("listening", on);
    listenHint.classList.toggle("hidden", !on);
    inputEl.placeholder = on ? "Listening…" : "Tell Linda what to do…";
  }

  function startListening() {
    if (!SpeechRecognition) {
      showToast("Voice input needs Chrome", true);
      return;
    }
    if (listening) { stopListening(); return; }
    stopSpeaking(); // don't talk over the user
    try {
      recognition = new SpeechRecognition();
    } catch (e) {
      showToast("Couldn't start voice input.", true);
      return;
    }
    // en-IN first: it handles English + Hinglish well. If this device
    // has no en-IN recognizer, onerror retries once with hi-IN.
    recognition.lang = "en-IN";
    recognition.interimResults = true;
    recognition.continuous = false; // one utterance: stops when you pause
    recognition.maxAlternatives = 1;
    recogLangTriedHi = false;
    recogRestarting = false;
    var baseText = inputEl.value.trim();

    recognition.onresult = function (event) {
      var interim = "", finalText = "";
      for (var i = event.resultIndex; i < event.results.length; i++) {
        if (event.results[i].isFinal) finalText += event.results[i][0].transcript;
        else interim += event.results[i][0].transcript;
      }
      var text = (finalText || interim).trim();
      if (!text) return;
      // Live transcript lands in the composer for editing — never
      // auto-sent; the user presses send (just like Muse here).
      inputEl.value = baseText ? baseText + " " + text : text;
      inputEl.dispatchEvent(new Event("input"));
    };

    recognition.onerror = function (event) {
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        showToast("Mic permission denied — allow the mic for this site in your browser settings.", true);
      } else if (event.error === "language-not-supported" && !recogLangTriedHi) {
        recogLangTriedHi = true;
        // Do NOT start() here: the failed session is still active
        // until onend, so start() throws InvalidStateError and the
        // hi-IN fallback never ran (mic just died silently). Flag it
        // and restart from onend instead; keep the listening UI up.
        recogRestarting = true;
        recognition.lang = "hi-IN";
        return;
      } else if (event.error !== "no-speech" && event.error !== "aborted") {
        showToast("Voice input ran into a problem — try again.", true);
      }
      // no-speech: the user stayed silent; just stop quietly.
      setListeningUI(false);
    };

    recognition.onend = function () {
      if (recogRestarting) {
        recogRestarting = false;
        try { recognition.start(); return; } catch (e) {
          showToast("Couldn't start voice input.", true);
        }
      }
      setListeningUI(false);
      recognition = null;
      inputEl.focus();
    };

    try {
      recognition.start();
      setListeningUI(true);
    } catch (e) {
      showToast("Couldn't start voice input.", true);
    }
  }

  function stopListening() {
    recogRestarting = false; // a pending hi-IN restart must not revive it
    if (recognition) { try { recognition.stop(); } catch (e) {} }
    setListeningUI(false);
  }

  // --- Spoken replies (speechSynthesis) ---
  function pickVoice() {
    if (!ttsSupported) return null;
    var voices = [];
    try { voices = window.speechSynthesis.getVoices() || []; } catch (e) { return null; }
    if (!voices.length) return null; // voices load async; default voice is fine
    var i, v;
    for (i = 0; i < voices.length; i++) {
      v = voices[i];
      if (v.lang && v.lang.toLowerCase().indexOf("en-in") === 0) return v;
    }
    for (i = 0; i < voices.length; i++) {
      v = voices[i];
      if (v.lang && v.lang.toLowerCase().indexOf("en") === 0 && v.default) return v;
    }
    for (i = 0; i < voices.length; i++) {
      v = voices[i];
      if (v.lang && v.lang.toLowerCase().indexOf("en") === 0) return v;
    }
    return null;
  }

  function cleanForSpeech(text) {
    return String(text || "")
      .replace(/```[\s\S]*?```/g, " ")  // code blocks: skipped, not read aloud
      .replace(/`([^`]*)`/g, "$1")
      .replace(/[*_#>-]/g, " ")
      .replace(/https?:\/\/\S+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function clearSpeakingBtn() {
    if (speakingBtn) speakingBtn.classList.remove("speaking");
    speakingBtn = null;
  }

  function stopSpeaking() {
    if (!ttsSupported) return;
    try { window.speechSynthesis.cancel(); } catch (e) {}
    clearSpeakingBtn();
  }

  function speakText(text, btn) {
    if (!ttsSupported) return;
    stopSpeaking();
    var clean = cleanForSpeech(text);
    if (!clean) return;
    // Chunk into sentences so long replies don't hit the browser's
    // per-utterance limits and Stop works promptly.
    var chunks = clean.match(/[^.!?\n]+[.!?]+|[^.!?\n]+$/g) || [clean];
    var voice = pickVoice();
    var synth = window.speechSynthesis;
    speakingBtn = btn || null;
    if (speakingBtn) speakingBtn.classList.add("speaking");
    // The finish handler goes on the last chunk BY INDEX. Comparing
    // the trimmed chunk to the untrimmed last chunk (" Same here.")
    // never matched for multi-sentence replies, so no utterance ever
    // cleared the speaking state — the button stayed "speaking" and
    // the next tap stopped instead of replaying. The identity guard
    // stops a cancelled utterance's late onerror from clearing a
    // newer reply's button.
    var lastIdx = chunks.length - 1;
    while (lastIdx > 0 && !chunks[lastIdx].trim()) lastIdx--;
    chunks.forEach(function (chunk, idx) {
      chunk = chunk.trim();
      if (!chunk) return;
      var u = new SpeechSynthesisUtterance(chunk);
      if (voice) u.voice = voice;
      u.lang = (voice && voice.lang) || "en-IN";
      u.rate = 0.95;
      if (idx === lastIdx) {
        var done = function () {
          if (speakingBtn === (btn || null)) clearSpeakingBtn();
        };
        u.onend = done;
        u.onerror = done;
      }
      synth.speak(u);
    });
  }

  // Speaker glyph — custom hand-drawn icon (v0.5): a speaker cone with
  // equalizer bars, painted with the shared #voiceGrad gradient. Same
  // path as mobile_app/assets/icons/speaker.svg.
  var SPEAKER_SVG = '<svg class="voice-icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="url(#voiceGrad)" d="M3.2 10.1 a1.3 1.3 0 0 1 1.3-1.3 h1.9 l4.9-3.9 a1.1 1.1 0 0 1 1.7.9 v12.4 a1.1 1.1 0 0 1 -1.7.9 l-4.9-3.9 H4.5 a1.3 1.3 0 0 1 -1.3-1.3 z"/><rect x="15" y="9.8" width="1.9" height="4.4" rx=".95" fill="url(#voiceGrad)"/><rect x="17.9" y="7.6" width="1.9" height="8.8" rx=".95" fill="url(#voiceGrad)"/><rect x="20.8" y="9.8" width="1.9" height="4.4" rx=".95" fill="url(#voiceGrad)"/></svg>';

  // Stop button icon (custom rounded square, white on the red button).
  // The button's content is swapped to "…" while the stop request is
  // in flight, then restored — so the markup lives here, not in HTML.
  var STOP_ICON = '<svg class="voice-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><rect x="7.2" y="7.2" width="9.6" height="9.6" rx="2.6" fill="#fff"/></svg>';

  function attachSpeakButton(msgEl, bubbleEl) {
    if (!ttsSupported) return null;
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "speak-btn hidden";
    btn.innerHTML = SPEAKER_SVG;
    btn.title = "Listen";
    btn.setAttribute("aria-label", "Read aloud");
    btn.addEventListener("click", function () {
      if (btn.classList.contains("speaking")) { stopSpeaking(); return; }
      var text = bubbleEl.dataset.speakText || bubbleEl.innerText || "";
      speakText(text, btn);
    });
    msgEl.appendChild(btn);
    return btn;
  }

  // ---- Edit your own message ----
  // The pencil on a user bubble loads that message back into the
  // composer. On send, the client first truncates the conversation
  // (POST /conversations/{id}/truncate {"keep": N} keeps the first N
  // messages — i.e. everything before the edited one), then sends the
  // edited text as a fresh message. If truncate is unavailable, the
  // edited text stays in the composer and nothing is re-sent.
  function attachEditButton(msgEl, bubbleEl) {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "edit-btn";
    btn.innerHTML = PENCIL_ICON;
    btn.title = "Edit message";
    btn.setAttribute("aria-label", "Edit message");
    btn.addEventListener("click", function () { startEditMessage(msgEl, bubbleEl); });
    msgEl.appendChild(btn);
    return btn;
  }

  function startEditMessage(msgEl, bubbleEl) {
    if (taskBusy()) {
      showToast("Wait for the current task to finish, or stop it first.", true);
      return;
    }
    if (historyBlocked()) { warnHistoryBlocked(); return; }
    var idx = parseInt(msgEl.dataset.msgIndex, 10);
    if (isNaN(idx)) return;
    var text = bubbleEl.dataset.copyText || bubbleEl.innerText || "";
    // A pending draft-save must not fire with the edited text in the
    // composer — it would overwrite the chat's real draft, and
    // cancelling the edit would "restore" the edited text.
    if (draftTimer) { clearTimeout(draftTimer); draftTimer = null; }
    editingMsg = { keep: idx };
    inputEl.value = text.trim();
    autosizeComposer();
    editHint.classList.remove("hidden");
    inputEl.focus();
  }

  function cancelEdit() {
    if (!editingMsg) return;
    editingMsg = null;
    editHint.classList.add("hidden");
    inputEl.value = readDraft();
    inputEl.style.removeProperty("height");
    autosizeComposer();
  }

  function submitEdit(text) {
    if (sending) return; // double-submit: one truncate + resend only
    if (historyBlocked()) { warnHistoryBlocked(); return; }
    var keep = editingMsg.keep;
    var convId = currentConversationId;
    if (!convId) {
      showToast("Couldn't edit that message — try again.", true);
      return;
    }
    sending = true; // blocks chat switches until the resend starts
    apiFetch("/conversations/" + convId + "/truncate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ keep: keep }),
    })
      .then(function (r) { if (!r.ok) throw new Error("truncate"); return r.json(); })
      .then(function () {
        // Truncated on the server — drop the stale bubbles, reload the
        // kept history, then send the edited text as a new message.
        editingMsg = null;
        editHint.classList.add("hidden");
        inputEl.value = "";
        inputEl.style.removeProperty("height");
        clearDraft();
        clearChatBubbles();
        return loadChatHistory(convId);
      })
      .then(function () {
        sending = false;
        if (!sendMessage(text)) {
          // The history reload failed after the truncate — put the
          // edited text back in the composer so it isn't lost.
          // Retry loading history above, then send it normally.
          inputEl.value = text;
          autosizeComposer();
        }
      })
      .catch(function () {
        // Truncate failed (endpoint missing or server down) — do NOT
        // re-send; the edited text stays in the composer.
        sending = false;
        showToast("Couldn't edit that message — try again.", true);
      });
  }

  if (editCancelBtn) editCancelBtn.addEventListener("click", cancelEdit);

  // ---- Copy button on every message ----
  // Copies the message text (the plain text, not the HTML). Uses the
  // Clipboard API where available (secure contexts: localhost/https),
  // with a textarea fallback for plain-http phone access. The icon
  // flips to a check for a moment so the tap clearly registered.
  var COPY_SVG = '<svg class="voice-icon" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><rect x="9" y="9" width="10.5" height="10.5" rx="2.6" fill="none" stroke="url(#voiceGrad)" stroke-width="1.8"/><path d="M5.5 15 H5.3 a1.8 1.8 0 0 1 -1.8 -1.8 V5.3 a1.8 1.8 0 0 1 1.8 -1.8 h7.9 a1.8 1.8 0 0 1 1.8 1.8 V5.5" fill="none" stroke="url(#voiceGrad)" stroke-width="1.8" stroke-linecap="round"/></svg>';
  var COPIED_SVG = '<svg class="voice-icon" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M5 12.6 l4.4 4.4 L19 7.4" fill="none" stroke="url(#voiceGrad)" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  function copyTextFallback(text) {
    // Clipboard API needs a secure context; on plain-http LAN access
    // (phone on same Wi-Fi) it may be missing — textarea + execCommand
    // still works there.
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove();
    return ok;
  }

  function copyBubbleText(bubbleEl, btn) {
    var text = bubbleEl.dataset.copyText || bubbleEl.innerText || "";
    text = text.trim();
    if (!text) return;
    function done(ok) {
      if (ok) {
        btn.innerHTML = COPIED_SVG;
        setTimeout(function () { btn.innerHTML = COPY_SVG; }, 1200);
        showToast("Copied");
      } else {
        showToast("Couldn't copy — long-press the message to copy it.", true);
      }
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text)
        .then(function () { done(true); })
        .catch(function () { done(copyTextFallback(text)); });
    } else {
      done(copyTextFallback(text));
    }
  }

  function attachCopyButton(msgEl, bubbleEl, startHidden) {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "copy-btn" + (startHidden ? " hidden" : "");
    btn.innerHTML = COPY_SVG;
    btn.title = "Copy";
    btn.setAttribute("aria-label", "Copy message");
    btn.addEventListener("click", function () { copyBubbleText(bubbleEl, btn); });
    msgEl.appendChild(btn);
    return btn;
  }

  // ---- Code blocks in replies ----
  // Replies are plain text, but fenced ``` blocks become real
  // <pre><code> blocks with a Copy button (Clipboard API + the same
  // textarea fallback as message copy; the button flips to "Copied"
  // for a moment). One delegated listener covers every bubble,
  // including history restored later.
  function renderMessageHtml(text) {
    var parts = String(text || "").split(/```/);
    var html = "";
    for (var i = 0; i < parts.length; i++) {
      if (i % 2 === 1) {
        // Inside a fence: an optional language tag, but only when
        // it was on the fence line itself (```python). If the fence
        // line was bare, the part starts with "\n" and the first
        // line is code — a single-word first line ("hello") used
        // to be eaten and shown as the language tag.
        var langOnFenceLine = parts[i].charAt(0) !== "\n";
        var code = parts[i].replace(/^\n/, "");
        var nl = code.indexOf("\n");
        var lang = "";
        if (nl !== -1 && langOnFenceLine) {
          var first = code.slice(0, nl).trim();
          if (/^[A-Za-z0-9_+-]{1,20}$/.test(first)) {
            lang = first;
            code = code.slice(nl + 1);
          }
        }
        code = code.replace(/\n$/, "");
        html += '<pre class="code-block"><button type="button" class="code-copy-btn" title="Copy code">Copy</button>' +
          (lang ? '<span class="code-lang">' + escapeHtml(lang) + "</span>" : "") +
          "<code>" + escapeHtml(code) + "</code></pre>";
      } else if (parts[i]) {
        html += "<p>" + escapeHtml(parts[i]).replace(/\n/g, "<br>") + "</p>";
      }
    }
    return html || "<p></p>";
  }

  messagesEl.addEventListener("click", function (e) {
    var btn = e.target && e.target.closest
      ? e.target.closest(".code-copy-btn") : null;
    if (!btn) return;
    var pre = btn.parentElement;
    var codeEl = pre ? pre.querySelector("code") : null;
    if (!codeEl) return;
    var codeText = codeEl.textContent || "";
    if (!codeText) return;
    function done(ok) {
      if (ok) {
        btn.textContent = "Copied";
        btn.classList.add("copied");
        setTimeout(function () {
          btn.textContent = "Copy";
          btn.classList.remove("copied");
        }, 1200);
      } else {
        showToast("Couldn't copy the code.", true);
      }
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(codeText)
        .then(function () { done(true); })
        .catch(function () { done(copyTextFallback(codeText)); });
    } else {
      done(copyTextFallback(codeText));
    }
  });

  // ---- Retry button on failed/error agent replies ----
  // Re-sends the last user message. Attached (hidden) to every agent
  // bubble; unhidden only when the reply is an error — at task finish,
  // on a send failure, or when restoring an error reply from history.
  var RETRY_SVG = '<svg class="voice-icon" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M19.5 12 a7.5 7.5 0 1 1 -2.2 -5.3" fill="none" stroke="url(#voiceGrad)" stroke-width="1.9" stroke-linecap="round"/><path d="M17.6 3.6 v3.6 h-3.6" fill="none" stroke="url(#voiceGrad)" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  function attachRetryButton(msgEl, bubbleEl) {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "retry-btn hidden";
    btn.innerHTML = RETRY_SVG;
    btn.title = "Retry";
    btn.setAttribute("aria-label", "Retry last message");
    btn.addEventListener("click", function () {
      if (taskBusy()) {
        showToast("Wait for the current task to finish, or stop it first.", true);
        return;
      }
      // Re-send the message THIS bubble answered, not whatever was
      // sent last — retrying an old error after newer messages used
      // to duplicate the newest message instead.
      var retryText = bubbleEl.dataset.retryText || lastUserText;
      if (!retryText) return;
      sendMessage(retryText);
    });
    msgEl.appendChild(btn);
    return btn;
  }

  // Premium header: green "Ready" pill + "<Brain> • Online" under the
  // name while the server answers AND a brain key is set; amber "No
  // key" when the server is up but chat can't work yet (first run with
  // no key — "Ready" there was a lie the Status panel contradicted);
  // grey "Offline" when the server does not answer at all.
  var brandSub = document.getElementById("brandSub");
  var brainLabel = "Gemini"; // last provider label from /health
  var brainKeySet = false; // last key_set from /health (false until told)
  function setStatus(online) {
    if (online && !brainKeySet) {
      statusPill.textContent = "● No key";
      statusPill.className = "pill pill-warn";
      if (brandSub) brandSub.textContent = brainLabel + " • No key";
      return;
    }
    statusPill.textContent = online ? "● Ready" : "● Offline";
    statusPill.className = "pill " + (online ? "pill-on" : "pill-off");
    if (brandSub) brandSub.textContent = online ? (brainLabel + " • Online") : "Offline";
  }

  // ---- Offline indicator + auto-reconnect ----
  // When a /health or /chat call fails with a network error, the
  // banner ("Offline — reconnecting…") shows and /health is retried
  // with backoff: 2s, 5s, 10s, then every 15s. The first success
  // hides the banner and restores the Ready state.
  var OFFLINE_BACKOFF = [2000, 5000, 10000, 15000];
  function showOfflineBanner() {
    if (offlineBanner) offlineBanner.classList.remove("hidden");
  }
  function hideOfflineBanner() {
    if (offlineBanner) offlineBanner.classList.add("hidden");
  }
  function isOfflineShown() {
    return offlineBanner && !offlineBanner.classList.contains("hidden");
  }
  function markOnline() {
    var wasOffline = isOfflineShown();
    setStatus(true);
    hideOfflineBanner();
    offlineRetryStep = 0;
    if (offlineRetryTimer) { clearTimeout(offlineRetryTimer); offlineRetryTimer = null; }
    if (wasOffline) showToast("Back online");
  }
  function markOffline() {
    setStatus(false);
    showOfflineBanner();
    scheduleOfflineRetry();
  }
  // The browser knows the moment connectivity drops/returns — show
  // the banner then, not at the next 30s health poll.
  window.addEventListener("offline", markOffline);
  window.addEventListener("online", function () { refreshHealth(); });
  // Pause polling while the tab is hidden: the browser-state poll
  // (1/s) and the health poll (30s) exist so the panel appears
  // promptly when Linda opens a page — but a tab left open in the
  // background burned ~3,600 state polls an hour for nothing. While
  // hidden, stop both (plus the frame poll and the offline retry
  // loop); on return, refresh immediately so nothing is stale.
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) {
      stopBrowserPolling();
      stopHealthPolling();
      return;
    }
    startBrowserPolling();
    startHealthPolling();
    if (isOfflineShown()) scheduleOfflineRetry();
  });
  function scheduleOfflineRetry() {
    if (offlineRetryTimer) return;
    if (document.hidden) return; // resume on visibilitychange instead
    var delay = OFFLINE_BACKOFF[Math.min(offlineRetryStep, OFFLINE_BACKOFF.length - 1)];
    offlineRetryTimer = setTimeout(function () {
      offlineRetryTimer = null;
      apiFetch("/health")
        .then(function (r) { if (!r.ok) throw new Error("health"); return r.json(); })
        .then(function () { markOnline(); })
        .catch(function () {
          offlineRetryStep++;
          scheduleOfflineRetry();
        });
    }, delay);
  }

  // ---- Health / status line ----
  // The 30s /health poll (paused while the tab is hidden — see the
  // visibilitychange handler below).
  var healthTimer = null;
  var healthInFlight = false;
  function refreshHealth() {
    // Same out-of-order guard as browser-state polling: a slow
    // failure resolving after a success re-showed the offline banner.
    if (healthInFlight) return;
    healthInFlight = true;
    apiFetch("/health")
      .then(function (r) {
        // A 401 (wrong server token) is not "online" — the pill
        // used to say Ready while every API call was rejected.
        if (!r.ok) throw new Error("health " + r.status);
        return r.json();
      })
      .then(function (h) {
        if (h && h.provider_label) brainLabel = h.provider_label;
        if (h && typeof h.key_set === "boolean") brainKeySet = h.key_set;
        markOnline();
      })
      .catch(function () {
        markOffline();
      })
      .then(function () { healthInFlight = false; });
  }

  function startHealthPolling() {
    if (healthTimer) return;
    refreshHealth();
    healthTimer = setInterval(refreshHealth, 30000);
  }

  function stopHealthPolling() {
    if (healthTimer) clearInterval(healthTimer);
    healthTimer = null;
  }

  // ---- Modals ----
  // Focus moves into the dialog on open and back to the opener on
  // close, so keyboard/screen-reader users are never stranded.
  var modalReturnFocus = null;
  function openModal(modal) {
    modalReturnFocus = document.activeElement;
    modal.classList.remove("hidden");
    var target = modal.querySelector(
      "input:not([type=file]), select, textarea, button");
    if (target) target.focus();
  }
  function closeModal(modal) {
    // A revealed API key never outlives the Settings sheet, however
    // it was closed (X, backdrop, Escape, save, connect flow).
    if (modal === settingsModal && typeof resetKeyField === "function") {
      resetKeyField();
    }
    var wasOpen = !modal.classList.contains("hidden");
    modal.classList.add("hidden");
    if (wasOpen && modalReturnFocus && modalReturnFocus.focus) {
      modalReturnFocus.focus();
      modalReturnFocus = null;
    }
  }
  function closeAllModals() {
    if (removeKeyModal) closeModal(removeKeyModal);
    closeModal(settingsModal);
    closeModal(healthModal);
    closeModal(chatsModal);
    closeModal(activityModal);
    if (tourModal && !tourModal.classList.contains("hidden")) closeTour();
  }
  [settingsModal, healthModal, chatsModal, activityModal, removeKeyModal]
    .filter(Boolean).forEach(function (modal) {
    modal.addEventListener("click", function (e) {
      if (e.target === modal) closeModal(modal);
    });
  });
  if (tourModal) {
    tourModal.addEventListener("click", function (e) {
      if (e.target === tourModal) closeTour();
    });
  }
  // Focus trap: while a modal is open, Tab / Shift+Tab cycles within
  // it. Without this, Tab walked out of the dialog into the page
  // behind it (openModal moves focus in, but nothing kept it there).
  var TRAPPABLE_MODALS = [removeKeyModal, browserOverlay, settingsModal,
    healthModal, chatsModal, activityModal, tourModal];
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Tab") return;
    // In browser control mode Tab belongs to the page (the overlay
    // handler forwards it) — the trap must not also move UI focus.
    if (e.defaultPrevented) return;
    if (browserOverlay && !browserOverlay.classList.contains("hidden") &&
        typeof browserControlled !== "undefined" && browserControlled) return;
    var open = null;
    for (var i = 0; i < TRAPPABLE_MODALS.length; i++) {
      var m = TRAPPABLE_MODALS[i];
      if (m && !m.classList.contains("hidden")) { open = m; break; }
    }
    if (!open) return;
    var focusables = open.querySelectorAll(
      "button:not([disabled]), input:not([type=file]):not([disabled]), " +
      "select:not([disabled]), textarea:not([disabled]), " +
      "a[href], [tabindex]:not([tabindex='-1'])");
    if (!focusables.length) return;
    var first = focusables[0];
    var last = focusables[focusables.length - 1];
    if (!open.contains(document.activeElement)) {
      // Focus somehow left the dialog (e.g. the opener was removed):
      // pull it back instead of letting Tab wander the page behind.
      e.preventDefault();
      first.focus();
      return;
    }
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  });
  document.addEventListener("keydown", function (e) {
    var overlayOpen = browserOverlay &&
      !browserOverlay.classList.contains("hidden");
    if (e.key === "Escape" && overlayOpen) {
      // In control mode Escape goes to the page (overlay handler);
      // in watch mode it minimizes back to chat.
      if (!browserControlled && !e.defaultPrevented) minimizeBrowser();
      return;
    }
    if (e.key === "Escape") {
      // Close only the topmost dialog: Escape on the remove-key
      // confirm used to close Settings underneath it too, throwing
      // away the user's place (and any unsaved edits).
      var stack = [removeKeyModal, tourModal, settingsModal,
        healthModal, chatsModal, activityModal];
      var top = null;
      for (var i = 0; i < stack.length; i++) {
        if (stack[i] && !stack[i].classList.contains("hidden")) {
          top = stack[i]; break;
        }
      }
      if (top === tourModal) closeTour();
      else if (top) closeModal(top);
      else {
        closeSheet(); // Esc also closes the phone steps sheet, if open
        if (editingMsg) cancelEdit(); // Esc cancels an in-progress edit
      }
    }
    // Ctrl+K (Cmd+K on Mac) = new chat, from anywhere in the app —
    // except inside the browser overlay, where keys belong to the
    // page, and except under an open modal (it used to swap the
    // chat behind Settings without the user seeing it happen).
    var anyModalOpen = [removeKeyModal, tourModal, settingsModal,
      healthModal, chatsModal, activityModal].some(function (m) {
        return m && !m.classList.contains("hidden");
      });
    if (!overlayOpen && !anyModalOpen && (e.ctrlKey || e.metaKey) &&
        (e.key === "k" || e.key === "K")) {
      e.preventDefault();
      newConversation();
    }
  });

  // ---- Settings ----
  // One entry per brain provider: label, where the key comes from,
  // the default model, and the hint under the key field. "Free" /
  // "Paid" is honest, not a price promise: Gemini, Groq and
  // OpenRouter have free tiers / free models; Claude and ChatGPT
  // need paid credits. Keys are never shown in full — only masked.
  var PROVIDER_META = {
    gemini: { label: "Gemini", model: "gemini-2.5-flash",
      hint: "Free key: aistudio.google.com → Get API key (no card needed)." },
    groq: { label: "Groq", model: "llama-3.3-70b-versatile",
      hint: "Free key: console.groq.com → API Keys (free tier)." },
    openrouter: { label: "OpenRouter", model: "meta-llama/llama-3.3-70b-instruct:free",
      hint: "Free key: openrouter.ai → Keys. Free models work without credits; paid models need credits." },
    anthropic: { label: "Anthropic Claude", model: "claude-sonnet-4-5",
      hint: "Paid: console.anthropic.com → API Keys — Claude needs paid credits." },
    openai: { label: "OpenAI ChatGPT", model: "gpt-4o-mini",
      hint: "Paid: platform.openai.com → API Keys — ChatGPT needs paid credits." },
  };
  // API-key field state. A saved key shows as masked dots with
  // View / Remove; View fetches the real key once (POST
  // /settings/view-key) and puts it in the field — it is never
  // stored client-side or logged, and Hide / provider switch /
  // closing Settings wipe it from the DOM. Typing in the field
  // switches to "edit": Save then sends the typed value. An EMPTY
  // edited field sends nothing — a saved key stays saved until the
  // user pastes another key or removes it via Remove + Confirm.
  // "masked"/"revealed" likewise never send anything.
  var KEY_MASK = "••••••••••••";
  var keyFieldMode = "none"; // none | masked | revealed | edit
  function providerKeySet(p) {
    return !!(lastSettings && lastSettings[p + "_key_set"]);
  }
  function resetKeyField() {
    var p = (setProvider && setProvider.value) || "gemini";
    if (providerKeySet(p)) {
      keyFieldMode = "masked";
      setProviderKey.value = KEY_MASK;
      setProviderKey.type = "password";
      setProviderKey.readOnly = true;
      setProviderKey.placeholder = "";
    } else {
      keyFieldMode = "none";
      setProviderKey.value = "";
      setProviderKey.type = "password";
      setProviderKey.readOnly = false;
      setProviderKey.placeholder = "Paste your API key";
    }
    syncKeyButtons();
  }
  function syncKeyButtons() {
    var p = (setProvider && setProvider.value) || "gemini";
    var saved = providerKeySet(p);
    if (viewKeyBtn) {
      viewKeyBtn.classList.toggle("hidden", !saved || keyFieldMode === "edit");
      viewKeyBtn.textContent = keyFieldMode === "revealed" ? "Hide" : "View";
    }
    if (removeKeyBtn) {
      removeKeyBtn.classList.toggle("hidden", !saved);
    }
    if (providerKeyState) {
      providerKeyState.textContent =
        keyFieldMode === "masked" ? "A key is saved. View shows it; to replace it, View then clear the field and paste the new key, then Save settings."
        : keyFieldMode === "revealed" ? "This is your saved key. Hide masks it again. Clear the field and paste a new key to replace it, then Save settings."
        : keyFieldMode === "edit" ? (setProviderKey.value.trim()
            ? "New key typed — Save settings to apply it."
            : "Field cleared — your saved key stays saved. Paste a new key to replace it, or use Remove to delete it.")
        : "No key saved for this provider yet — paste one and Save settings.";
    }
  }
  // Key prefixes that identify a provider reliably — used only to
  // pre-fill the dropdown when a key is pasted. A bare "sk-..." key
  // is ambiguous (OpenAI and Groq both use it) and never auto-picks.
  var KEY_PREFIX_HINTS = [
    ["AIza", "gemini"], ["gsk_", "groq"], ["sk-or-", "openrouter"],
    ["sk-ant-", "anthropic"], ["sk-proj-", "openai"],
  ];
  function detectProviderHint(key) {
    for (var i = 0; i < KEY_PREFIX_HINTS.length; i++) {
      if (key.indexOf(KEY_PREFIX_HINTS[i][0]) === 0) return KEY_PREFIX_HINTS[i][1];
    }
    return null;
  }
  var lastSettings = null; // last GET /settings payload, for provider switching

  function updateProviderFields(preserveEdit) {
    var p = (setProvider && setProvider.value) || "gemini";
    var meta = PROVIDER_META[p] || PROVIDER_META.gemini;
    if (providerKeyLabel) providerKeyLabel.textContent = meta.label + " API key";
    if (providerKeyHint) providerKeyHint.textContent = meta.hint;
    if (providerModelLabel) providerModelLabel.textContent = meta.label + " model name";
    if (setProviderModel) setProviderModel.placeholder = meta.model;
    if (lastSettings) {
      var modelVal = lastSettings[p + "_model"];
      if (setProviderModel) setProviderModel.value = modelVal || meta.model;
    }
    // Switching provider resets the key field to that provider's
    // masked/none state (wiping any revealed key). The one exception
    // is paste-detect: the user just pasted a key and the dropdown
    // followed it — keep what they typed.
    if (!(preserveEdit && keyFieldMode === "edit")) resetKeyField();
    else syncKeyButtons();
    if (testProviderMsg) testProviderMsg.classList.add("hidden");
  }

  // The Settings form loads its values from GET /settings — but that
  // fetch is async, and it must never clobber an edit the user already
  // made while it was in flight (open Settings, flip the provider
  // dropdown fast, Save — and the late fetch would silently put the
  // OLD provider back, so the save wrote the wrong brain).
  var settingsDirty = false;
  // Generation counter for the same race in the other direction: a
  // Save response must not rewrite fields the user edited while the
  // save was in flight (see saveSettings). Bumped on every user edit
  // in the modal — programmatic .value sets fire no events, so they
  // never bump it.
  var settingsEditGen = 0;
  // Save/Test stay disabled until a loadSettings fetch has
  // SUCCEEDED: before that the form holds HTML defaults (or stale
  // values from a previous open), and saving/testing against them
  // could overwrite the real server settings or test the wrong
  // provider. A failed load keeps them disabled — close and reopen
  // Settings to retry (the API-token field still saves on change,
  // so a wrong token can be fixed from here).
  var settingsReady = false;
  var settingsLoadGen = 0; // a superseded load must not re-enable
  var settingsSaving = false;
  var providerTesting = false;
  function syncSettingsButtons() {
    settingsSave.disabled = !settingsReady || settingsSaving;
    testProviderBtn.disabled = !settingsReady || providerTesting;
  }

  function loadSettings() {
    var gen = ++settingsLoadGen;
    settingsReady = false;
    syncSettingsButtons();
    settingsMsg.classList.add("hidden");
    resetKeyField();
    setApiToken.value = getToken();
    setAutoSpeak.checked = autoSpeakEnabled(); // browser-only preference
    if (setFontSize) setFontSize.value = getFontSize();
    if (setNotifyFinish) setNotifyFinish.checked = notifyOnFinishEnabled();
    apiFetch("/settings")
      .then(function (r) {
        // An HTTP error body is not settings: treating a 401/500 as
        // settings filled the form with defaults, and Save then
        // wrote those defaults over the real server settings.
        if (!r.ok) throw new Error("settings " + r.status);
        return r.json();
      })
      .then(function (s) {
        if (gen !== settingsLoadGen) return; // reopened meanwhile
        lastSettings = s;
        settingsReady = true;
        syncSettingsButtons();
        if (settingsDirty) return; // user already edited — keep their values
        if (setProvider) setProvider.value = s.provider || "gemini";
        updateProviderFields();
        setApproval.value = s.approval_mode || "auto";
        setBrowser.value = s.browser_headless ? "headless" : "visible";
        setMaxSteps.value = s.max_agent_steps || 15;
      })
      .catch(function () {
        if (gen !== settingsLoadGen) return; // reopened meanwhile
        // Save/Test stay disabled (settingsReady is false): the
        // form still holds defaults, and saving them could
        // overwrite the real settings. Reopen Settings to retry.
        settingsMsg.textContent = "Couldn't load Settings — is the server running? Close and reopen Settings to try again.";
        settingsMsg.className = "form-msg error";
      });
  }

  // ---- Connections (Settings > Connections) ----
  // A settings row expands into a sub-view listing Instagram,
  // WhatsApp and Gmail (GET /connections); tapping one opens its
  // detail panel — status, what is missing, and the connect action.
  // WhatsApp/Instagram "Connect" opens the existing in-chat secure
  // box for that platform; Gmail shows the one-time terminal auth
  // steps (Gmail has no in-app OAuth button). No connection UI
  // lives anywhere else.
  var connectionsList = document.getElementById("connectionsList");
  var connectionsRow = document.getElementById("connectionsRow");
  var connectionsView = document.getElementById("connectionsView");
  var connectionsSummary = document.getElementById("connectionsSummary");
  var memoryList = document.getElementById("memoryList");
  var memoryKeyEl = document.getElementById("memoryKey");
  var memoryValueEl = document.getElementById("memoryValue");
  var memoryAddBtn = document.getElementById("memoryAddBtn");
  var memoryMsgEl = document.getElementById("memoryMsg");
  var CONN_STATUS = {
    connected: { label: "Connected", cls: "conn-ok" },
    incomplete: { label: "Setup incomplete", cls: "conn-fail" },
    not_connected: { label: "Not connected", cls: "conn-skip" },
  };
  var CONN_FIELDS = ["token", "target_id", "verify_token", "app_secret"];
  // Hand-drawn glyphs, same gradient family as the rest of the UI.
  var CONN_ICONS = {
    instagram: '<svg class="btn-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><rect x="3.6" y="3.6" width="16.8" height="16.8" rx="5" fill="none" stroke="url(#voiceGrad)" stroke-width="1.8"/><circle cx="12" cy="12" r="3.8" fill="none" stroke="url(#voiceGrad)" stroke-width="1.8"/><circle cx="17.1" cy="6.9" r="1.3" fill="url(#voiceGrad)"/></svg>',
    whatsapp: '<svg class="btn-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M12 3.8 a8.2 8.2 0 0 0 -7 12.4 L3.8 20.4 l4.3 -1.1 A8.2 8.2 0 1 0 12 3.8 Z" fill="none" stroke="url(#voiceGrad)" stroke-width="1.8" stroke-linejoin="round"/><path d="M9.2 8.6 c.2 2.8 3.4 6 6.2 6.2 l.8 -1.6 -2.4 -1 -1 .8 a7.6 7.6 0 0 1 -2 -2 l.8 -1 -1 -2.4 Z" fill="url(#voiceGrad)"/></svg>',
    gmail: '<svg class="btn-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><rect x="3.4" y="5.6" width="17.2" height="12.8" rx="2.8" fill="none" stroke="url(#voiceGrad)" stroke-width="1.8"/><path d="M4.6 7.6 L12 13 L19.4 7.6" fill="none" stroke="url(#voiceGrad)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  };
  var connData = [];        // last GET /connections payload
  var connDetailId = null;  // null = list view, else the open detail

  function connSummaryText() {
    if (!connData.length) return "Instagram, WhatsApp and Gmail";
    var n = connData.filter(function (c) { return c.status === "connected"; }).length;
    return n + " of " + connData.length + " connected — Instagram, WhatsApp, Gmail";
  }

  function renderConnections() {
    if (!connectionsList) return;
    if (connectionsSummary) connectionsSummary.textContent = connSummaryText();
    connectionsList.innerHTML = "";
    if (!connData.length) {
      connectionsList.innerHTML = '<p class="steps-empty">Couldn\'t load connections — is the server running?</p>';
      return;
    }
    if (connDetailId) { renderConnectionDetail(); return; }
    connData.forEach(function (c) {
      var meta = CONN_STATUS[c.status] || CONN_STATUS.not_connected;
      var row = document.createElement("button");
      row.type = "button";
      row.className = "conn-row conn-row-btn";
      row.setAttribute("aria-label", c.name + " — " + meta.label + ". Open details");
      var icon = document.createElement("span");
      icon.className = "conn-icon";
      icon.innerHTML = CONN_ICONS[c.id] || CONN_ICONS.gmail;
      var main = document.createElement("span");
      main.className = "conn-main";
      var name = document.createElement("span");
      name.className = "conn-name";
      name.textContent = c.name;
      var sub = document.createElement("span");
      sub.className = "conn-sub";
      sub.textContent = c.detail || meta.label;
      main.appendChild(name);
      main.appendChild(sub);
      var pill = document.createElement("span");
      pill.className = "conn-pill " + meta.cls;
      pill.textContent = meta.label;
      var chev = document.createElement("span");
      chev.className = "conn-chevron";
      chev.innerHTML = '<svg class="btn-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M9.5 5.5 L16 12 L9.5 18.5" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/></svg>';
      row.appendChild(icon);
      row.appendChild(main);
      row.appendChild(pill);
      row.appendChild(chev);
      row.addEventListener("click", function () {
        connDetailId = c.id;
        renderConnections();
      });
      connectionsList.appendChild(row);
    });
  }

  function renderConnectionDetail() {
    var c = null;
    connData.forEach(function (x) { if (x.id === connDetailId) c = x; });
    if (!c) { connDetailId = null; renderConnections(); return; }
    var meta = CONN_STATUS[c.status] || CONN_STATUS.not_connected;
    var back = document.createElement("button");
    back.type = "button";
    back.className = "conn-back";
    back.innerHTML = '<svg class="btn-icon" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M14.5 5.5 L8 12 L14.5 18.5" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/></svg><span>All connections</span>';
    back.addEventListener("click", function () {
      connDetailId = null;
      renderConnections();
    });
    connectionsList.appendChild(back);

    var card = document.createElement("div");
    card.className = "conn-row conn-detail-card";
    var head = document.createElement("div");
    head.className = "conn-head";
    var title = document.createElement("span");
    title.className = "conn-detail-title";
    var icon = document.createElement("span");
    icon.className = "conn-icon";
    icon.innerHTML = CONN_ICONS[c.id] || CONN_ICONS.gmail;
    var name = document.createElement("span");
    name.className = "conn-name";
    name.textContent = c.name;
    title.appendChild(icon);
    title.appendChild(name);
    var pill = document.createElement("span");
    pill.className = "conn-pill " + meta.cls;
    pill.textContent = meta.label;
    head.appendChild(title);
    head.appendChild(pill);
    card.appendChild(head);
    if (c.detail) {
      var detail = document.createElement("p");
      detail.className = "conn-detail";
      detail.textContent = c.detail;
      card.appendChild(detail);
    }
    if (c.hint) {
      var hint = document.createElement("p");
      hint.className = "conn-hint";
      hint.textContent = c.hint;
      card.appendChild(hint);
    }
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-conn";
    btn.textContent = c.status === "connected" ? "Manage" : "Connect";
    btn.addEventListener("click", function () {
      if (c.id === "gmail") {
        var existing = card.querySelector(".conn-steps");
        if (existing) { existing.classList.toggle("hidden"); return; }
        var steps = document.createElement("p");
        steps.className = "conn-hint conn-steps";
        steps.textContent = "One-time setup: in the project folder (venv active) run: python -m backend.app.gmail.auth — Google's consent screen opens, click Allow once. Full steps are in GMAIL_SETUP.md.";
        card.appendChild(steps);
        return;
      }
      // WhatsApp / Instagram: the credential form is the existing
      // in-chat secure box (masked fields, never plain chat text).
      resetKeyField();
      closeModal(settingsModal);
      var key = secureCardKey(c.id, CONN_FIELDS);
      if (!shownSecureCards[key]) {
        // An explicit Connect tap always brings the box back, even
        // if it was dismissed earlier this session — before, it
        // claimed the box was "already open" when it was gone.
        delete dismissedSecureCards[key];
        renderSecureCard(c.id, CONN_FIELDS, key);
      } else {
        showToast("The secure box for " + c.name + " is already open in the chat.");
      }
    });
    card.appendChild(btn);
    connectionsList.appendChild(card);
  }

  function loadConnections() {
    if (!connectionsList) return;
    apiFetch("/connections")
      .then(function (r) {
        if (!r.ok) throw new Error("connections " + r.status);
        return r.json();
      })
      .then(function (d) {
        connData = (d && d.connections) || [];
        renderConnections();
      })
      .catch(function () {
        connData = [];
        renderConnections();
      });
  }

  if (connectionsRow && connectionsView) {
    connectionsRow.addEventListener("click", function () {
      var opening = connectionsView.classList.contains("hidden");
      connectionsView.classList.toggle("hidden", !opening);
      connectionsRow.setAttribute("aria-expanded", opening ? "true" : "false");
      connectionsRow.classList.toggle("open", opening);
      if (opening) {
        connDetailId = null; // always land on the list
        loadConnections();
        renderConnections();
      }
    });
  }

  // ---- What Linda remembers about you (Settings) ----
  // The same saved-facts store the agent reads at the top of every
  // task. The user can see every fact, add one, and delete one —
  // nothing is remembered invisibly.
  function memoryMsg(text, isError) {
    if (!memoryMsgEl) return;
    memoryMsgEl.textContent = text || "";
    memoryMsgEl.className = "form-msg" + (isError ? " error" : "") +
      (text ? "" : " hidden");
  }

  function renderMemories(list) {
    if (!memoryList) return;
    if (!list || list.length === 0) {
      memoryList.innerHTML =
        '<p class="steps-empty">Nothing saved yet — tell Linda ' +
        '"mera naam … hai, yaad rakh lo" in chat, or add a fact below.</p>';
      return;
    }
    memoryList.innerHTML = "";
    list.forEach(function (fact) {
      var row = document.createElement("div");
      row.className = "memory-row";
      var text = document.createElement("div");
      text.className = "memory-text";
      var keyEl = document.createElement("span");
      keyEl.className = "memory-key";
      keyEl.textContent = fact.key;
      var valEl = document.createElement("span");
      valEl.className = "memory-value";
      valEl.textContent = fact.value;
      text.appendChild(keyEl);
      text.appendChild(document.createTextNode(": "));
      text.appendChild(valEl);
      // Tap a fact to edit it: it loads into the fields below and
      // Remember saves over the same name (the server updates).
      text.title = "Tap to edit";
      text.addEventListener("click", function () {
        if (memoryKeyEl) memoryKeyEl.value = fact.key;
        if (memoryValueEl) {
          memoryValueEl.value = fact.value;
          memoryValueEl.focus();
          memoryValueEl.select();
        }
      });
      row.appendChild(text);
      var del = document.createElement("button");
      del.type = "button";
      del.className = "btn btn-memory-delete";
      del.textContent = "Delete";
      del.setAttribute("aria-label", 'Delete memory "' + fact.key + '"');
      del.addEventListener("click", function () { deleteMemory(fact.key); });
      row.appendChild(del);
      memoryList.appendChild(row);
    });
  }

  function loadMemories() {
    if (!memoryList) return;
    memoryList.innerHTML = '<p class="steps-empty">Loading…</p>';
    apiFetch("/memory")
      .then(function (r) {
        if (!r.ok) throw new Error("memory " + r.status);
        return r.json();
      })
      .then(function (d) { renderMemories((d && d.memories) || []); })
      .catch(function () {
        memoryList.innerHTML =
          '<p class="steps-empty">Couldn\'t load saved facts — is the server running?</p>';
      });
  }

  function deleteMemory(key) {
    apiFetch("/memory/" + encodeURIComponent(key), { method: "DELETE" })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok) throw new Error((res.d && res.d.detail) || "Couldn't delete that fact.");
        renderMemories(res.d.memories || []);
        memoryMsg("Forgotten: " + key + ".", false);
      })
      .catch(function (err) { memoryMsg(err.message, true); });
  }

  if (memoryAddBtn) {
    memoryAddBtn.addEventListener("click", function () {
      var key = (memoryKeyEl.value || "").trim();
      var value = (memoryValueEl.value || "").trim();
      if (!key || !value) {
        memoryMsg("Give the fact a name and the fact itself.", true);
        return;
      }
      memoryAddBtn.disabled = true;
      apiFetch("/memory", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key: key, value: value }),
      })
        .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (res) {
          if (!res.ok) throw new Error((res.d && res.d.detail) || "Couldn't save that fact.");
          renderMemories(res.d.memories || []);
          memoryKeyEl.value = "";
          memoryValueEl.value = "";
          memoryMsg("Saved — Linda will remember it in every chat.", false);
        })
        .catch(function (err) { memoryMsg(err.message, true); })
        .then(function () { memoryAddBtn.disabled = false; });
    });
    // Enter in either field saves, like every other form here.
    [memoryKeyEl, memoryValueEl].forEach(function (el) {
      if (!el) return;
      el.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && !e.isComposing) {
          e.preventDefault();
          memoryAddBtn.click();
        }
      });
    });
  }

  function saveSettings() {
    if (!settingsReady || settingsSaving) return; // see loadSettings
    // Server API token lives in this browser only — never sent to /settings.
    setToken(setApiToken.value.trim());
    var provider = (setProvider && setProvider.value) || "gemini";
    var payload = {
      provider: provider,
      approval_mode: setApproval.value,
      browser_headless: setBrowser.value === "headless",
      // Clamp to the labelled 1-50 range: an empty field sent null
      // and 999 sent 999 (no form, so min/max never enforced).
      max_agent_steps: Math.max(1, Math.min(50,
        parseInt(setMaxSteps.value, 10) || 15)),
    };
    // The model field always belongs to the selected provider.
    payload[provider + "_model"] = setProviderModel.value.trim();
    // Only a non-empty edited field sends a key: the typed value
    // replaces the stored one. An emptied field, a masked field and
    // a revealed field all send nothing, so the saved key stays
    // saved until another key is given (or Remove + Confirm).
    if (keyFieldMode === "edit" && setProviderKey.value.trim()) {
      payload[provider + "_api_key"] = setProviderKey.value.trim();
    }
    // A save response must not clobber edits made while it was in
    // flight (switch provider, type a model/key, and the late reply
    // used to wipe both with the just-saved values). The generation
    // check below skips the field rewrite when the form changed
    // after the save started — the user's newer edits stay, and
    // they Save again to apply them.
    var genAtSave = settingsEditGen;

    settingsSaving = true;
    syncSettingsButtons();
    settingsSave.textContent = "Saving…";
    apiFetch("/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok) throw new Error((res.d && res.d.detail) || "Couldn't save.");
        settingsMsg.textContent = res.d.message || "Settings saved.";
        settingsMsg.className = "form-msg ok";
        if (settingsEditGen === genAtSave) {
          if (res.d.settings) {
            lastSettings = res.d.settings;
            updateProviderFields();
          }
        } else if (res.d.settings) {
          lastSettings = res.d.settings;
        }
        refreshHealth();
        showToast("Settings saved — applied without a restart.");
        // Only auto-close when nothing changed during the save —
        // closing resets the key field, which would wipe a key the
        // user typed while the save was in flight.
        if (settingsEditGen === genAtSave) {
          setTimeout(function () {
            // Re-check at fire time: an edit made in the 900ms
            // window must not be closed over (closing resets the
            // key field and would wipe what was just typed).
            if (settingsEditGen === genAtSave) closeModal(settingsModal);
          }, 900);
        }
      })
      .catch(function (err) {
        settingsMsg.textContent = err.message || "Couldn't save Settings.";
        settingsMsg.className = "form-msg error";
      })
      .finally(function () {
        settingsSaving = false;
        syncSettingsButtons();
        settingsSave.textContent = "Save settings";
      });
  }

  settingsBtn.addEventListener("click", function () {
    settingsDirty = false; // fresh open — the fetch may fill the form
    connDetailId = null;
    if (connectionsView) connectionsView.classList.add("hidden");
    if (connectionsRow) {
      connectionsRow.setAttribute("aria-expanded", "false");
      connectionsRow.classList.remove("open");
    }
    loadSettings();
    loadConnections();
    loadMemories();
    openModal(settingsModal);
  });
  // Any edit marks the form dirty, so the in-flight /settings fetch
  // (see loadSettings) can no longer overwrite what the user typed.
  if (settingsModal) {
    settingsModal.addEventListener("input", function () {
      settingsDirty = true;
      settingsEditGen++;
    });
    settingsModal.addEventListener("change", function () {
      settingsDirty = true;
      settingsEditGen++;
    });
  }
  settingsClose.addEventListener("click", function () {
    resetKeyField(); // never leave a revealed key sitting in the DOM
    closeModal(settingsModal);
  });
  settingsSave.addEventListener("click", saveSettings);
  // The API token lives in this browser only, so it saves as soon
  // as the field changes — even while Save is disabled because
  // Settings failed to load (a wrong token is the likeliest cause,
  // and this is how it gets fixed).
  if (setApiToken) setApiToken.addEventListener("change", function () {
    setToken(setApiToken.value.trim());
  });

  // "Test key": one tiny call with the SAVED key of the selected
  // provider (server-side), so the user knows the key works before
  // starting a task. The result shows inline under the button —
  // green when the provider accepts the key.
  function testProviderKey() {
    if (!settingsReady || providerTesting) return; // see loadSettings
    var provider = (setProvider && setProvider.value) || "gemini";
    providerTesting = true;
    syncSettingsButtons();
    testProviderBtn.textContent = "Testing…";
    testProviderMsg.classList.add("hidden");
    apiFetch("/settings/test-provider", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider: provider }),
    })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        // The user may have switched provider while the test ran —
        // a Gemini result shown under the Groq fields is a stale
        // answer to a question nobody asked. Drop it.
        if ((setProvider && setProvider.value) !== provider) return;
        testProviderMsg.textContent = (d && d.message) || "Test finished.";
        testProviderMsg.className = "field-hint test-key-msg " + (d && d.ok ? "ok" : "error");
      })
      .catch(function () {
        if ((setProvider && setProvider.value) !== provider) return;
        testProviderMsg.textContent = "Couldn't run the test — is the server running?";
        testProviderMsg.className = "field-hint test-key-msg error";
      })
      .finally(function () {
        providerTesting = false;
        syncSettingsButtons();
        testProviderBtn.textContent = "Test key";
      });
  }
  testProviderBtn.addEventListener("click", testProviderKey);
  // Switching provider re-labels the key/model fields for that
  // provider; pasting a key pre-fills the dropdown from its prefix
  // (a bare "sk-..." key is ambiguous and never auto-picks).
  if (setProvider) setProvider.addEventListener("change", function () {
    updateProviderFields(false);
  });
  if (setProviderKey) setProviderKey.addEventListener("input", function () {
    // Any typing (including clearing a revealed key to paste a new
    // one) makes this an edit; Save applies it.
    if (keyFieldMode !== "edit") {
      keyFieldMode = "edit";
      setProviderKey.type = "password";
      setProviderKey.readOnly = false;
    }
    syncKeyButtons();
    var hint = detectProviderHint(setProviderKey.value.trim());
    if (hint && setProvider.value !== hint) {
      setProvider.value = hint;
      updateProviderFields(true);
    }
  });
  // View / Hide: View asks the server for the saved key (explicit
  // click only) and shows it in the field; Hide re-masks and clears
  // the real key out of the DOM. Nothing is persisted client-side.
  if (viewKeyBtn) viewKeyBtn.addEventListener("click", function () {
    var provider = (setProvider && setProvider.value) || "gemini";
    if (keyFieldMode === "revealed") { resetKeyField(); return; }
    viewKeyBtn.disabled = true;
    viewKeyBtn.textContent = "…";
    apiFetch("/settings/view-key", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider: provider }),
    })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok || !res.d || !res.d.key) {
          throw new Error((res.d && res.d.detail) || "Couldn't show the key.");
        }
        // Provider switched while the fetch ran — don't show one
        // provider's key under another provider's label.
        if (((setProvider && setProvider.value) || "gemini") !== provider) return;
        keyFieldMode = "revealed";
        setProviderKey.type = "text";
        setProviderKey.readOnly = false;
        setProviderKey.value = res.d.key;
        syncKeyButtons();
        setProviderKey.focus();
        setProviderKey.select();
      })
      .catch(function (err) {
        showToast(err.message || "Couldn't show the key.", true);
        syncKeyButtons();
      })
      .then(function () { viewKeyBtn.disabled = false; });
  });
  // Remove: first asks in an in-app confirm dialog (Confirm remove /
  // Cancel) — the saved key is touched only after Confirm. Cancel
  // (or backdrop / Escape) keeps the key exactly as it was.
  var pendingRemoveProvider = null;
  if (removeKeyBtn) removeKeyBtn.addEventListener("click", function () {
    var provider = (setProvider && setProvider.value) || "gemini";
    var meta = PROVIDER_META[provider] || PROVIDER_META.gemini;
    pendingRemoveProvider = provider;
    if (removeKeyText) {
      removeKeyText.textContent = "Remove the saved " + meta.label +
        " API key? Linda won't be able to chat with " + meta.label +
        " until a new key is saved.";
    }
    if (removeKeyModal) openModal(removeKeyModal);
    if (removeKeyCancel) removeKeyCancel.focus();
  });
  if (removeKeyCancel) removeKeyCancel.addEventListener("click", function () {
    pendingRemoveProvider = null;
    if (removeKeyModal) closeModal(removeKeyModal);
  });
  if (removeKeyConfirm) removeKeyConfirm.addEventListener("click", function () {
    var provider = pendingRemoveProvider ||
      ((setProvider && setProvider.value) || "gemini");
    var meta = PROVIDER_META[provider] || PROVIDER_META.gemini;
    pendingRemoveProvider = null;
    if (removeKeyModal) closeModal(removeKeyModal);
    removeKeyBtn.disabled = true;
    var payload = {};
    payload[provider + "_api_key"] = "";
    apiFetch("/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok) throw new Error((res.d && res.d.detail) || "Couldn't remove the key.");
        if (res.d.settings) lastSettings = res.d.settings;
        else if (lastSettings) lastSettings[provider + "_key_set"] = false;
        resetKeyField();
        refreshHealth();
        showToast(meta.label + " key removed.");
      })
      .catch(function (err) {
        showToast(err.message || "Couldn't remove the key.", true);
      })
      .then(function () { removeKeyBtn.disabled = false; });
  });
  // Auto-speak is a browser-only preference (like the API token) — it
  // saves to localStorage immediately, not via the server Save button.
  setAutoSpeak.addEventListener("change", function () {
    setAutoSpeakEnabled(setAutoSpeak.checked);
    if (!setAutoSpeak.checked) stopSpeaking();
  });

  // Mic button: tap to talk, tap again (or pause) to stop.
  micBtn.addEventListener("click", startListening);

  // ---- File upload (attach button) ----
  // The file goes to POST /chat/upload as multipart field "file"
  // (200 {"name","size","path":"uploads/<name>"}; 400 on a disallowed
  // type or oversize file). On success the client sends a chat
  // message pointing Linda at the file, so it can open it with its
  // file tools. If the endpoint is not there yet, the user gets a
  // toast and nothing else happens.
  function uploadFile(file) {
    // Client-side precheck, same rules/wording as the server
    // (main.py ALLOWED_UPLOAD_EXTENSIONS / MAX_UPLOAD_BYTES), so a
    // disallowed or oversize file is refused instantly instead of
    // being uploaded in full only for the server to reject it.
    // Extension = suffix after the last dot, case-insensitive; a
    // name with no extension (or a leading-dot name like ".txt",
    // whose suffix the server also sees as empty) is rejected.
    var uploadName = file.name || "";
    var dot = uploadName.lastIndexOf(".");
    var ext = dot > 0 ? uploadName.slice(dot).toLowerCase() : "";
    var allowedExts = [".txt", ".md", ".py", ".js", ".ts", ".json",
      ".csv", ".log", ".html", ".css", ".xml", ".yaml", ".yml"];
    if (allowedExts.indexOf(ext) === -1) {
      showToast("That file type isn't allowed — text and code files " +
        "only (.txt, .md, .py, .js, .ts, .json, .csv, .log, " +
        ".html, .css, .xml, .yaml, .yml).", true);
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      showToast("That file is too big — the limit is 2 MB.", true);
      return;
    }
    var formData = new FormData();
    formData.append("file", file);
    showToast("Uploading " + file.name + "…");
    apiFetch("/chat/upload", { method: "POST", body: formData })
      .then(function (r) {
        return r.json().then(function (d) { return { ok: r.ok, status: r.status, d: d }; });
      })
      .then(function (res) {
        if (!res.ok) {
          if (res.status === 404) throw new Error("File upload isn't available on this server yet.");
          throw new Error((res.d && res.d.detail) || "Upload failed.");
        }
        var name = (res.d && res.d.name) || file.name;
        var path = (res.d && res.d.path) || ("uploads/" + name);
        if (!sendMessage("I attached " + name + " — please read it: " + path)) {
          // A task started while the file uploaded — say so instead
          // of silently dropping the attachment message.
          showToast("Uploaded " + name + ", but it couldn't be sent " +
            "yet — send a message about it when the chat is ready.", true);
        }
      })
      .catch(function (err) {
        showToast(err.message || "Couldn't upload the file.", true);
      });
  }

  if (attachBtn && fileInput) {
    attachBtn.addEventListener("click", function () {
      if (taskBusy()) {
        showToast("Wait for the current task to finish, or stop it first.", true);
        return;
      }
      fileInput.click();
    });
    fileInput.addEventListener("change", function () {
      var file = fileInput.files && fileInput.files[0];
      fileInput.value = ""; // allow picking the same file again
      if (!file) return;
      uploadFile(file);
    });
  }

  // ---- Status / health panel ----
  // One clean panel with sections: uptime, model in use, token/config
  // status, connections summary, then the individual checks. Uptime
  // comes from GET /health/detailed ("uptime_seconds", "started_at")
  // — if those fields are absent the row is omitted, never guessed.
  // Connections come from GET /connections (same data as Settings).
  function formatUptime(seconds) {
    seconds = Math.max(0, Math.floor(seconds || 0));
    var d = Math.floor(seconds / 86400);
    var h = Math.floor((seconds % 86400) / 3600);
    var m = Math.floor((seconds % 3600) / 60);
    var parts = [];
    if (d) parts.push(d + "d");
    if (h || d) parts.push(h + "h");
    parts.push(m + "m");
    return parts.join(" ");
  }

  function renderHealth(data, connData) {
    if (!data || !data.checks) {
      healthList.innerHTML = '<p class="steps-empty">Status check failed.</p>';
      return;
    }
    healthSettledOk = !!data.all_ok;
    var html = "";
    // Health icons are small custom SVGs (v0.5) — filled circle + white
    // glyph: green check, red cross, grey dash. Same paths as the
    // check/error/skip icons in mobile_app/assets/icons/.
    var HEALTH_ICONS = {
      ok: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><circle cx="12" cy="12" r="9.2" fill="#16A34A"/><path d="M7.9 12.4 l2.7 2.7 L16.5 9.1" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
      fail: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><circle cx="12" cy="12" r="9.2" fill="#DC2626"/><path d="M8.4 8.4 L15.6 15.6 M15.6 8.4 L8.4 15.6" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/></svg>',
      skip: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><circle cx="12" cy="12" r="9.2" fill="#94A3C8"/><path d="M8 12 h8" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/></svg>'
    };
    // Server section: uptime only when the server actually reports it.
    if (data.uptime_seconds !== undefined && data.uptime_seconds !== null) {
      html += "<div class='health-section'>Server</div>" +
        "<div class='health-row ok'>" +
        "<div class='health-head'><span class='health-icon'>" +
        HEALTH_ICONS.ok + "</span>Uptime: " +
        escapeHtml(formatUptime(data.uptime_seconds)) + "</div>";
      if (data.started_at) {
        html += "<div class='health-detail'>Started: " +
          escapeHtml(String(data.started_at)) + "</div>";
      }
      html += "</div>";
    }
    // Model section: which brain is answering + whether the key is set.
    if (data.provider) {
      var brainLabel = data.provider_label
        || (PROVIDER_META[data.provider] || {}).label || data.provider;
      var brainLine = "Active brain: " + brainLabel +
        (data.model ? " (" + data.model + ")" : "");
      var keySet = (data.provider_key_set !== undefined)
        ? data.provider_key_set : data.gemini_key_set;
      var keyLine = brainLabel + " key: " + (keySet ? "set" : "not set");
      // A missing key is a failure, not an "ok" — the row used to show
      // a green check next to "key: not set", contradicting the failed
      // key check directly below it.
      var modelCls = keySet ? "ok" : "fail";
      html += "<div class='health-section'>Model</div>" +
        "<div class='health-row " + modelCls + "'>" +
        "<div class='health-head'><span class='health-icon'>" +
        HEALTH_ICONS[modelCls] + "</span>" + escapeHtml(brainLine) + "</div>" +
        "<div class='health-detail'>" + escapeHtml(keyLine) + "</div></div>";
    }
    // Connections summary (WhatsApp / Instagram / Gmail).
    var conns = (connData && connData.connections) || [];
    if (conns.length) {
      var CONN_LABEL = {
        connected: "Connected",
        incomplete: "Setup incomplete",
        not_connected: "Not connected",
      };
      html += "<div class='health-section'>Connections</div>";
      conns.forEach(function (c) {
        var status = CONN_LABEL[c.status] || c.status || "";
        var cls = c.status === "connected" ? "ok"
          : (c.status === "incomplete" ? "fail" : "skip");
        html += "<div class='health-row " + cls + "'>" +
          "<div class='health-head'><span class='health-icon'>" +
          (HEALTH_ICONS[cls] || HEALTH_ICONS.skip) + "</span>" +
          escapeHtml(c.name) + ": " + escapeHtml(status) + "</div>";
        if (c.detail) {
          html += "<div class='health-detail'>" + escapeHtml(c.detail) + "</div>";
        }
        html += "</div>";
      });
    }
    // Individual checks.
    html += "<div class='health-section'>Checks</div>";
    data.checks.forEach(function (c) {
      var icon = HEALTH_ICONS[c.status] || HEALTH_ICONS.skip;
      html += "<div class='health-row " + c.status + "'>" +
        "<div class='health-head'><span class='health-icon'>" + icon + "</span>" +
        escapeHtml(c.label) + "</div>";
      if (c.detail) html += "<div class='health-detail'>" + escapeHtml(c.detail) + "</div>";
      if (c.status === "fail" && c.hint) {
        html += "<div class='health-hint'>Fix: " + escapeHtml(c.hint) + "</div>";
      }
      html += "</div>";
    });
    healthList.innerHTML = html;
    healthMsg.textContent = data.all_ok
      ? "Everything looks good — Linda is ready."
      : "Some checks failed — each one shows its fix below.";
    healthMsg.className = "form-msg " + (data.all_ok ? "ok" : "error");
    // The Status button keeps its icon + "Status" label; only the warn
    // class changes (amber border + amber pulse icon via CSS).
    healthBtn.classList.toggle("warn", !data.all_ok);
  }

  function loadHealth(autoShow) {
    healthList.innerHTML = '<p class="steps-empty">Checking…</p>';
    healthMsg.classList.add("hidden");
    var detailed = apiFetch("/health/detailed")
      .then(function (r) { return r.json(); });
    var conns = apiFetch("/connections")
      .then(function (r) {
        if (!r.ok) throw new Error("connections " + r.status);
        return r.json();
      })
      .catch(function () { return null; }); // connections are a bonus
    Promise.all([detailed, conns])
      .then(function (results) {
        renderHealth(results[0], results[1]);
        // First run: if the brain key is broken, show the panel on its
        // own so the user sees what to fix instead of a silent failure.
        // ONLY the key blocks chatting — other failures (git identity,
        // Gmail not set up, ...) must never hijack the chat on every
        // load; those already tint the Status button amber.
        if (autoShow && !healthAutoShown) {
          var checks = results[0].checks || [];
          var keyBad = checks.some(function (c) {
            return /_key$/.test(c.id) && c.status === "fail";
          });
          // Once per browser session, not on every reload: a user
          // who dismissed it (the No-key pill + amber Status button
          // still say what's wrong) must not be hijacked each load.
          // And never stack it under the full-screen browser.
          var shownThisSession = false;
          try {
            shownThisSession =
              sessionStorage.getItem("linda-health-autoshown") === "1";
          } catch (e) {}
          if (keyBad && !shownThisSession &&
              !(browserOverlay &&
                !browserOverlay.classList.contains("hidden"))) {
            healthAutoShown = true;
            try {
              sessionStorage.setItem("linda-health-autoshown", "1");
            } catch (e) {}
            openModal(healthModal);
          }
        }
      })
      .catch(function () {
        healthList.innerHTML = '<p class="steps-empty">Status check failed — is the server running?</p>';
        markOffline();
      });
  }

  healthBtn.addEventListener("click", function () {
    loadHealth(false);
    openModal(healthModal);
  });
  healthClose.addEventListener("click", function () { closeModal(healthModal); });
  healthRefresh.addEventListener("click", function () { loadHealth(false); });

  // ---- Browser: full-screen overlay + mini preview + reopen pill ----
  // The browser runs headless in the background. When it opens, the
  // full-screen overlay shows it like a real browser: tab bar,
  // address bar, live page, Take control / Give back at the bottom.
  // Watch mode: Linda drives, controls are read-only. Control mode
  // (after "Take control"): clicks/taps, typing, keys, wheel and
  // paste on the live page are forwarded into it and the agent
  // waits (paused backend-side). Minimize collapses back to chat
  // while the browser keeps running (reopen pill in chat + mini
  // preview in Live steps); close also releases control. Neither
  // kills the agent's task — that is Stop task's job.
  // Frames are fetched with the API token (an <img> tag can't send
  // headers) and shown as blobs. Coordinates map onto the browser's
  // 1280x800 viewport, accounting for letterboxing (object-fit).
  var BROWSER_VIEWPORT_W = 1280;
  var BROWSER_VIEWPORT_H = 800;
  var browserControlled = false;
  var browserOpen = false;
  var browserOverlayOpen = false;
  var browserDismissed = false; // user minimized/closed: don't auto-repop
  var browserUrl = "";
  var browserTabsSig = "";
  var browserStateTimer = null;
  var browserFrameTimer = null;
  var browserFrameTick = 0;
  var scrollAccum = 0;
  var scrollTimer = null;

  function browserStateOf(d) {
    // Endpoints answer either the state itself or {state: {...}}.
    if (!d) return null;
    if (typeof d.open === "boolean") return d;
    if (d.state && typeof d.state.open === "boolean") return d.state;
    return null;
  }

  function showBrowserFrame(blob) {
    if (liveShotObjectUrl) URL.revokeObjectURL(liveShotObjectUrl);
    liveShotObjectUrl = URL.createObjectURL(blob);
    browserLiveImg.src = liveShotObjectUrl;
    if (browserOverlayImg) browserOverlayImg.src = liveShotObjectUrl;
    if (browserOpen) browserLive.classList.remove("hidden");
    startBrowserFramePolling();
  }

  // One frame fetch at a time: on a slow connection a frame can
  // take longer than the poll, and overlapping fetches resolve out
  // of order — flashing an older frame over a newer one.
  var browserFrameInFlight = false;
  function fetchBrowserFrame(url) {
    if (browserFrameInFlight) return;
    // Screenshot URLs come from task steps — only ever fetch them
    // from this server. A cross-origin URL could point anywhere
    // (and must never carry the API token; apiFetch guards too).
    if (!isSameOriginUrl(url)) return;
    browserFrameInFlight = true;
    apiFetch(url)
      .then(function (r) { if (!r.ok) throw new Error("shot"); return r.blob(); })
      .then(showBrowserFrame)
      .catch(function () { /* live view is best-effort */ })
      .then(function () { browserFrameInFlight = false; });
  }

  function refreshBrowserFrame() {
    fetchBrowserFrame("/browser/shot?t=" + Date.now());
  }

  // Browser steps carry a screenshot URL; show the newest one.
  function updateBrowserLive(url) {
    if (!url || url === lastShotUrl) return;
    lastShotUrl = url;
    fetchBrowserFrame(url);
    pollBrowserState(); // a fresh shot means the browser just moved
  }

  function startBrowserFramePolling() {
    if (browserFrameTimer) return;
    browserFrameTimer = setInterval(function () {
      if (!browserOpen) return;
      browserFrameTick++;
      if (browserOverlayOpen) { refreshBrowserFrame(); return; }
      // Minimized: no frame polling for the pill; the mini preview
      // (desktop steps panel) refreshes at a third of the rate.
      if (browserFrameTick % 3 === 0 &&
          !browserLive.classList.contains("hidden") &&
          window.innerWidth >= 900) {
        refreshBrowserFrame();
      }
    }, 600);
  }

  function stopBrowserFramePolling() {
    if (browserFrameTimer) clearInterval(browserFrameTimer);
    browserFrameTimer = null;
  }

  function browserHostLabel(url) {
    try { return new URL(url).hostname || url; } catch (e) { return url || ""; }
  }

  function renderBrowserTabs(state) {
    if (!browserTabsEl) return;
    var tabs = (state && state.tabs && state.tabs.length)
      ? state.tabs
      : [{ id: state.active_tab || "main", url: state.url || "",
           title: state.title || "", active: true }];
    var sig = JSON.stringify(tabs) + "|" + (state.active_tab || "") +
      "|" + (browserControlled ? "1" : "0");
    if (sig === browserTabsSig) return; // keep DOM (and clicks) stable
    browserTabsSig = sig;
    browserTabsEl.innerHTML = "";
    tabs.forEach(function (t) {
      var isActive = t.active || (state.active_tab != null &&
        String(t.id) === String(state.active_tab));
      var tab = document.createElement("div");
      tab.className = "browser-tab" + (isActive ? " active" : "");
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-selected", isActive ? "true" : "false");
      var label = document.createElement("button");
      label.type = "button";
      label.className = "browser-tab-label";
      label.textContent = t.title || browserHostLabel(t.url) || "New tab";
      label.title = t.url || label.textContent;
      label.disabled = !browserControlled;
      label.addEventListener("click", function () {
        if (!isActive) sendBrowserInputAfterType({ type: "switch_tab", tab_id: t.id });
      });
      var close = document.createElement("button");
      close.type = "button";
      close.className = "browser-tab-close";
      close.title = "Close tab";
      close.setAttribute("aria-label", "Close tab");
      close.disabled = !browserControlled;
      close.innerHTML = '<svg class="btn-icon" viewBox="0 0 24 24" width="11" height="11" aria-hidden="true"><path d="M6.8 6.8 L17.2 17.2 M17.2 6.8 L6.8 17.2" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>';
      close.addEventListener("click", function (e) {
        e.stopPropagation();
        sendBrowserInputAfterType({ type: "close_tab", tab_id: t.id });
      });
      tab.appendChild(label);
      tab.appendChild(close);
      browserTabsEl.appendChild(tab);
    });
  }

  function syncBrowserChrome() {
    var status = browserControlled
      ? "You have control" : "Linda is browsing…";
    if (browserLiveStatus) browserLiveStatus.textContent = status;
    if (browserOverlayStatus) browserOverlayStatus.textContent = status;
    browserControlBtn.textContent = browserControlled
      ? "Give back to Linda" : "Take control";
    browserControlBtn.classList.toggle("controlled", browserControlled);
    if (browserOverlay) {
      browserOverlay.classList.toggle("controlled", browserControlled);
    }
    browserLive.classList.toggle("controlled", browserControlled);
    if (browserAddr) {
      browserAddr.readOnly = !browserControlled;
      browserAddr.title = browserControlled
        ? "Type an address and press Enter"
        : "Take control to type an address";
      // Never fight the user while they are editing the address.
      if (document.activeElement !== browserAddr) {
        browserAddr.value = browserUrl;
      }
    }
    [browserBackBtn, browserFwdBtn, browserReloadBtn, browserNewTabBtn]
      .forEach(function (b) { if (b) b.disabled = !browserControlled; });
    if (browserWatchHint) {
      browserWatchHint.classList.toggle("hidden", browserControlled);
    }
    if (browserPill) {
      var showPill = browserOpen && !browserOverlayOpen;
      browserPill.classList.toggle("hidden", !showPill);
      if (browserPillText) {
        browserPillText.textContent = "Browser" +
          (browserHostLabel(browserUrl) ? " — " + browserHostLabel(browserUrl) : "") +
          (browserControlled ? " · you have control" : "");
      }
    }
    if (browserViewport) {
      browserViewport.style.cursor = browserControlled ? "pointer" : "default";
    }
  }

  function applyBrowserState(state) {
    state = browserStateOf(state);
    if (!state || !state.open) {
      var wasOpen = browserOpen;
      var wasControlled = browserControlled;
      var wasOverlayOpen = browserOverlayOpen;
      browserOpen = false;
      browserControlled = false;
      browserUrl = "";
      browserTabsSig = "";
      if (wasOpen) browserDismissed = false; // next open may pop again
      browserLive.classList.add("hidden");
      if (browserOverlayOpen) hideBrowserOverlay();
      syncBrowserChrome();
      stopBrowserFramePolling();
      if (wasOpen && (wasControlled || wasOverlayOpen)) {
        // The page died under the user (dead site, crash): the
        // overlay used to vanish silently and the server kept
        // user_controlled set, pausing the agent forever with no
        // UI left to give control back. Say what happened and
        // release control so the next task can drive again.
        showToast("The browser page closed — control handed back to Linda.", true);
        if (wasControlled) {
          apiFetch("/browser/control", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "release" }),
          }).catch(function () { /* next state poll resyncs */ });
        }
      }
      return;
    }
    var justOpened = !browserOpen;
    browserOpen = true;
    browserControlled = !!state.user_controlled;
    browserUrl = state.url || browserUrl;
    browserLive.classList.remove("hidden");
    browserLiveUrl.textContent = browserUrl;
    browserLiveUrl.title = browserUrl;
    renderBrowserTabs(state);
    syncBrowserChrome();
    startBrowserFramePolling();
    var modalOpen = Array.prototype.some.call(
      document.querySelectorAll(".modal"),
      function (m) { return !m.classList.contains("hidden"); });
    if (justOpened && !browserDismissed && !browserOverlayOpen &&
        !modalOpen) {
      // Never auto-pop over an open dialog (Settings/Status): the
      // modal was trapped underneath, unreachable. The pill and
      // mini preview still offer the way in.
      openBrowserOverlay();
    } else if (browserOverlayOpen && !liveShotObjectUrl) {
      refreshBrowserFrame();
    }
  }

  var browserStateInFlight = false;
  function pollBrowserState() {
    // One in flight at a time: overlapping polls on a slow server
    // resolved out of order, and a stale "closed" response could
    // close the overlay / release control the user just took.
    if (browserStateInFlight) return;
    browserStateInFlight = true;
    apiFetch("/browser/state")
      .then(function (r) { if (!r.ok) throw new Error("state"); return r.json(); })
      .then(applyBrowserState)
      .catch(function () { /* panel state is best-effort */ })
      .then(function () { browserStateInFlight = false; });
  }

  function restartBrowserStateTimer() {
    if (browserStateTimer) clearInterval(browserStateTimer);
    // Fast while the overlay is up, relaxed while minimized/in chat
    // (the pill only needs its status kept honest).
    browserStateTimer = setInterval(
      pollBrowserState, browserOverlayOpen ? 800 : 2000);
  }

  function startBrowserPolling() {
    if (browserStateTimer) return;
    pollBrowserState();
    restartBrowserStateTimer();
  }

  function stopBrowserPolling() {
    if (browserStateTimer) clearInterval(browserStateTimer);
    browserStateTimer = null;
    stopBrowserFramePolling();
  }

  function openBrowserOverlay() {
    if (!browserOverlay) return;
    browserOverlayOpen = true;
    browserDismissed = false;
    browserOverlay.classList.remove("hidden");
    document.body.classList.add("browser-overlay-open");
    syncBrowserChrome();
    restartBrowserStateTimer();
    refreshBrowserFrame();
    pollBrowserState();
    // Focus the overlay itself, not a button: a stray Space while
    // the user was typing in chat must not hit Minimize.
    if (browserOverlay) browserOverlay.focus();
  }

  function hideBrowserOverlay() {
    browserOverlayOpen = false;
    if (browserOverlay) browserOverlay.classList.add("hidden");
    document.body.classList.remove("browser-overlay-open");
    syncBrowserChrome();
    restartBrowserStateTimer();
  }

  // Minimize: back to chat, browser (and control, if held) keep
  // running; the reopen pill + mini preview stay behind.
  function minimizeBrowser() {
    flushBrowserType(); // queued keystrokes still belong to the page
    browserDismissed = true;
    hideBrowserOverlay();
    inputEl.focus();
  }

  // Close: back to chat and hand control back to Linda if held.
  // The agent's task is NOT stopped.
  function closeBrowserView() {
    browserDismissed = true;
    hideBrowserOverlay();
    if (browserControlled) setBrowserControl(false);
    inputEl.focus();
  }

  function sendBrowserInput(payload) {
    return apiFetch("/browser/input", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    })
      .then(function (r) {
        return r.json().catch(function () { return {}; })
          .then(function (d) { return { ok: r.ok, status: r.status, d: d }; });
      })
      .then(function (res) {
        if (res.status === 409) {
          showToast("Take control first — Linda is driving right now.", true);
          pollBrowserState();
          return;
        }
        if (!res.ok) {
          // e.g. navigating to a dead site: show the server's
          // reason instead of failing silently.
          showToast((res.d && res.d.detail) ||
            "That browser action didn't work.", true);
          pollBrowserState();
          return;
        }
        var state = browserStateOf(res.d);
        if (state) applyBrowserState(state);
        else pollBrowserState();
        refreshBrowserFrame();
      })
      .catch(function () { /* input is best-effort; next poll resyncs */ });
  }

  var browserControlInFlight = false;
  function setBrowserControl(take) {
    // A rapid double-tap used to send the same action twice (both
    // taps read the pre-response state).
    if (browserControlInFlight) return Promise.resolve();
    browserControlInFlight = true;
    browserControlBtn.disabled = true;
    // Queued keystrokes go out BEFORE giving control back, or they
    // land after the release and bounce with a "take control" toast.
    var flushed = take ? Promise.resolve() : flushBrowserType();
    return flushed.then(function () {
      return apiFetch("/browser/control", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: take ? "take" : "release" })
      });
    })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var state = browserStateOf(d);
        if (state) applyBrowserState(state);
        else pollBrowserState();
        refreshBrowserFrame();
        if (take && browserOverlay) browserOverlay.focus();
      })
      .catch(function () { showToast("Could not switch browser control.", true); })
      .then(function () {
        browserControlInFlight = false;
        browserControlBtn.disabled = false;
      });
  }

  browserControlBtn.addEventListener("click", function () {
    setBrowserControl(!browserControlled);
  });
  if (browserMinBtn) browserMinBtn.addEventListener("click", minimizeBrowser);
  if (browserCloseBtn) browserCloseBtn.addEventListener("click", closeBrowserView);
  if (browserPill) browserPill.addEventListener("click", openBrowserOverlay);

  // "Open browser" (mini preview + image): the full-screen view.
  browserOpenBtn.addEventListener("click", openBrowserOverlay);
  browserLiveImg.addEventListener("click", openBrowserOverlay);
  browserLiveImg.addEventListener("keydown", function (e) {
    if (e.key !== "Enter" && e.key !== " ") return;
    e.preventDefault();
    openBrowserOverlay();
  });

  // Tab bar / nav row (control mode only — buttons disable otherwise).
  if (browserNewTabBtn) browserNewTabBtn.addEventListener("click", function () {
    sendBrowserInputAfterType({ type: "new_tab" });
  });
  if (browserBackBtn) browserBackBtn.addEventListener("click", function () {
    sendBrowserInputAfterType({ type: "back" });
  });
  if (browserFwdBtn) browserFwdBtn.addEventListener("click", function () {
    sendBrowserInputAfterType({ type: "forward" });
  });
  if (browserReloadBtn) browserReloadBtn.addEventListener("click", function () {
    sendBrowserInputAfterType({ type: "reload" });
  });
  if (browserAddr) {
    browserAddr.addEventListener("keydown", function (e) {
      e.stopPropagation(); // address typing never reaches the page
      if (e.key === "Enter") {
        e.preventDefault();
        var url = browserAddr.value.trim();
        if (url && browserControlled) {
          sendBrowserInputAfterType({ type: "navigate", text: url });
          browserAddr.blur();
        }
      } else if (e.key === "Escape") {
        browserAddr.value = browserUrl;
        browserAddr.blur();
      }
    });
    browserAddr.addEventListener("focus", function () {
      if (browserControlled) browserAddr.select();
    });
    browserAddr.addEventListener("blur", function () {
      browserAddr.value = browserUrl;
    });
  }

  // "Stop task": stops the running task from the browser bar (the
  // bar doesn't know the task id — the server stops whatever is
  // running). Enabled only while a task is running.
  function syncBrowserStopBtn() {
    browserStopBtn.disabled = !currentTaskId;
  }
  browserStopBtn.addEventListener("click", function () {
    stopSpeaking(); // a running reply stops talking too
    if (!currentTaskId) return;
    browserStopBtn.disabled = true;
    browserStopBtn.textContent = "…";
    apiFetch("/browser/stop", { method: "POST" })
      .then(function (r) {
        return r.json().then(function (d) { return { ok: r.ok, d: d }; });
      })
      .then(function (res) {
        browserStopBtn.textContent = "Stop task";
        if (res.d && res.d.message) showToast(res.d.message, !res.d.ok);
        if (!res.ok || !res.d || !res.d.ok) {
          // The stop failed (HTTP error, or ok:false — e.g. the
          // server has no running task): re-sync so the button
          // isn't left dead while a task is still running here.
          syncBrowserStopBtn();
        }
        // On success the task ends as "stopped" and finishTaskUI
        // re-syncs state.
      })
      .catch(function () {
        browserStopBtn.textContent = "Stop task";
        syncBrowserStopBtn();
        showToast("The stop request didn't reach the server — try again.", true);
      });
  });
  syncBrowserStopBtn();

  // Control mode: click/tap on the live page clicks in the page.
  // The image is letterboxed (object-fit: contain), so map through
  // the actually-drawn content box, not the element box.
  function browserPageCoords(e) {
    var rect = browserOverlayImg.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    var scale = Math.min(rect.width / BROWSER_VIEWPORT_W,
      rect.height / BROWSER_VIEWPORT_H);
    var w = BROWSER_VIEWPORT_W * scale;
    var h = BROWSER_VIEWPORT_H * scale;
    var x = e.clientX - rect.left - (rect.width - w) / 2;
    var y = e.clientY - rect.top - (rect.height - h) / 2;
    if (x < 0 || y < 0 || x > w || y > h) return null; // letterbox
    return {
      x: Math.max(0, Math.min(BROWSER_VIEWPORT_W, x / scale)),
      y: Math.max(0, Math.min(BROWSER_VIEWPORT_H, y / scale)),
    };
  }
  if (browserViewport) {
    var suppressClickUntil = 0;
    browserViewport.addEventListener("click", function (e) {
      if (!browserControlled) return;
      // A touch-drag scroll ends with a synthetic click on touchend;
      // without this, lifting the finger after scrolling also clicks
      // whatever link/button is underneath.
      if (Date.now() < suppressClickUntil) return;
      var pt = browserPageCoords(e);
      if (pt) sendBrowserInputAfterType({ type: "click", x: pt.x, y: pt.y });
    });
    // Wheel over the page scrolls it (debounced).
    browserViewport.addEventListener("wheel", function (e) {
      if (!browserControlled) return;
      e.preventDefault();
      scrollAccum += e.deltaY;
      if (scrollTimer) return;
      scrollTimer = setTimeout(function () {
        var dy = scrollAccum;
        scrollAccum = 0;
        scrollTimer = null;
        if (dy) sendBrowserInput({ type: "scroll", dy: dy });
      }, 120);
    }, { passive: false });
    // Touch drag scrolls the page; a plain tap falls through to click.
    var touchY = null;
    var touchStartY = null;
    browserViewport.addEventListener("touchstart", function (e) {
      if (e.touches.length === 1) {
        touchY = e.touches[0].clientY;
        touchStartY = touchY;
      }
    }, { passive: true });
    browserViewport.addEventListener("touchmove", function (e) {
      if (!browserControlled || touchY === null ||
          e.touches.length !== 1) return;
      // Total displacement decides tap-vs-drag (slow drags in small
      // increments are still drags, not taps).
      if (Math.abs(touchStartY - e.touches[0].clientY) > 10) {
        suppressClickUntil = Date.now() + 400;
      }
      var dy = touchY - e.touches[0].clientY;
      if (Math.abs(dy) < 24) return;
      touchY = e.touches[0].clientY;
      sendBrowserInput({ type: "scroll", dy: dy * 2 });
    }, { passive: true });
    browserViewport.addEventListener("touchend", function () {
      touchY = null;
      touchStartY = null;
    }, { passive: true });
  }

  // Control mode: the keyboard types straight into the page. Keys
  // are captured on the overlay except in the address bar and on
  // chrome buttons (Space/Enter there keep their native meaning).
  var BROWSER_NAMED_KEYS = {
    Enter: "Enter", Backspace: "Backspace", Tab: "Tab",
    Escape: "Escape", Delete: "Delete", Home: "Home", End: "End",
    PageUp: "PageUp", PageDown: "PageDown",
    ArrowUp: "ArrowUp", ArrowDown: "ArrowDown",
    ArrowLeft: "ArrowLeft", ArrowRight: "ArrowRight",
  };
  // Batch typed characters briefly: one POST per keystroke (each
  // with a fresh screenshot) lags behind fast typing / OTP entry.
  var browserTypeQueue = "";
  var browserTypeTimer = null;
  function flushBrowserType() {
    if (browserTypeTimer) { clearTimeout(browserTypeTimer); browserTypeTimer = null; }
    if (!browserTypeQueue) return Promise.resolve();
    var text = browserTypeQueue;
    browserTypeQueue = "";
    return sendBrowserInput({ type: "type", text: text });
  }
  // Clicks/nav/tab actions must not overtake queued keystrokes:
  // typing then quickly clicking another field used to deliver the
  // click first and the text into the wrong field.
  function sendBrowserInputAfterType(payload) {
    return flushBrowserType().then(function () {
      return sendBrowserInput(payload);
    });
  }
  function queueBrowserType(ch) {
    browserTypeQueue += ch;
    if (browserTypeTimer) clearTimeout(browserTypeTimer);
    browserTypeTimer = setTimeout(flushBrowserType, 120);
  }
  if (browserOverlay) {
    browserOverlay.setAttribute("tabindex", "-1");
    browserOverlay.addEventListener("keydown", function (e) {
      if (!browserControlled || !browserOverlayOpen) return;
      var t = e.target;
      if (t === browserAddr) return; // address bar handles its own keys
      var tag = t && t.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (tag === "BUTTON" && (e.key === " " || e.key === "Enter")) return;
      if ((e.ctrlKey || e.metaKey) && e.key && e.key.length === 1) {
        // Ctrl/Cmd+V must NOT be forwarded as a chord: preventDefault
        // here kills the paste event the handler below depends on,
        // so keyboard paste into the page never worked. Let the
        // paste event fire and carry the clipboard text instead.
        if (e.key.toLowerCase() === "v") return;
        e.preventDefault();
        sendBrowserInputAfterType(
          { type: "key", key: "Control+" + e.key.toUpperCase() });
        return;
      }
      if (e.altKey) return;
      if (BROWSER_NAMED_KEYS[e.key]) {
        e.preventDefault();
        // Named keys must not overtake queued typing either: Enter
        // submitting before the typed text lands breaks OTP/login
        // fields. Same ordering clicks already had.
        sendBrowserInputAfterType(
          { type: "key", key: BROWSER_NAMED_KEYS[e.key] });
        return;
      }
      if (e.key && e.key.length === 1) {
        e.preventDefault();
        queueBrowserType(e.key);
      }
    });
    browserOverlay.addEventListener("paste", function (e) {
      if (!browserControlled || e.target === browserAddr) return;
      var text = e.clipboardData && e.clipboardData.getData("text");
      if (text) {
        e.preventDefault();
        sendBrowserInputAfterType({ type: "type", text: text });
      }
    });
  }

  startBrowserPolling();

  // ---- Steps rendering ----
  function renderSteps(steps) {
    if (!steps || steps.length === 0) return;
    if (renderedSteps === 0) stepsEl.innerHTML = "";
    for (var i = renderedSteps; i < steps.length; i++) {
      var s = steps[i];
      var div = document.createElement("div");
      div.className = "step";
      var head = "<div class='step-head'><span class='n'>#" + escapeHtml(s.n) +
        "</span>" + escapeHtml(s.action) + "</div>";
      var thought = s.thought
        ? "<div class='step-thought'>" + escapeHtml(s.thought) + "</div>" : "";
      var result = s.result
        ? "<div class='step-result'>" + escapeHtml(s.result) + "</div>" : "";
      div.innerHTML = head + thought + result;
      stepsEl.appendChild(div);
    }
    renderedSteps = steps.length;
    stepsEl.scrollTop = stepsEl.scrollHeight;

    // Keep the browser live view on the newest browser screenshot.
    for (var j = steps.length - 1; j >= 0; j--) {
      if (steps[j].shot) { updateBrowserLive(steps[j].shot); break; }
    }

    // Latest step also shows inline in the agent bubble (handy on phones).
    if (agentStepLine && steps.length > 0) {
      var last = steps[steps.length - 1];
      agentStepLine.textContent = "Step " + last.n + ": " + last.action;
    }
  }

  // ---- Task polling ----
  function finishTaskUI(task) {
    stopPolling();
    if (agentBubble) {
      var text;
      if (task.status === "done") {
        text = task.result || "Done.";
      } else if (task.status === "stopped") {
        text = task.result || "Task stopped.";
      } else {
        text = "Error: " + (task.error || "something went wrong.");
      }
      agentBubble.innerHTML = renderMessageHtml(text);
      if (task.status === "error") agentBubble.classList.add("error");
      // Final reply: enable its speaker button, and read it aloud if
      // auto-speak is on (done replies only — not errors).
      agentBubble.dataset.speakText = text;
      agentBubble.dataset.copyText = text;
      var speakBtn = agentBubble.parentElement.querySelector(".speak-btn");
      if (speakBtn) speakBtn.classList.remove("hidden");
      var copyBtn = agentBubble.parentElement.querySelector(".copy-btn");
      if (copyBtn) copyBtn.classList.remove("hidden");
      // A failed reply gets a retry button (re-sends the last message).
      if (task.status === "error") {
        var retryBtn = agentBubble.parentElement.querySelector(".retry-btn");
        if (retryBtn) retryBtn.classList.remove("hidden");
      }
      if (task.status === "done" && autoSpeakEnabled()) speakText(text, speakBtn);
      announceReply(text); // polite live region for screen readers
      // Finished while the tab was in the background? Tell the user.
      notifyTaskFinished(task.status, text);
    }
    agentBubble = null;
    agentStepLine = null;
    currentTaskId = null; // Free the composer for the next message.
    sendBtn.disabled = false;
    stopBtn.classList.add("hidden");
    stopBtn.disabled = false;
    stopBtn.innerHTML = STOP_ICON;
    browserStopBtn.textContent = "Stop task";
    syncBrowserStopBtn();
    // Refocus the composer only when the user is actually in the
    // chat — a task finishing while they type in Settings or the
    // browser address bar used to yank focus (and their typing)
    // into the composer behind the modal/overlay.
    var modalOpen = Array.prototype.some.call(
      document.querySelectorAll(".modal"),
      function (m) { return !m.classList.contains("hidden"); });
    var ae = document.activeElement;
    var inField = ae && ae !== inputEl &&
      (ae.tagName === "INPUT" || ae.tagName === "TEXTAREA" ||
       ae.tagName === "SELECT");
    if (!modalOpen && !browserOverlayOpen && !inField) inputEl.focus();
    // If this task asked for messaging credentials, show the secure box.
    checkMessagingPending();
    // The chat's title/order may have changed — refresh the list.
    loadConversations();
  }

  // ---- Streaming reply rendering ----
  // While the model is still writing, the task carries `partial`:
  // the user-visible slice of the reply so far. An "answer" partial
  // fills the agent bubble as it is generated (with a blinking
  // cursor); a "thought" partial shows the plan line under the
  // spinner. The final reply replaces both when the task finishes.
  function renderPartial(task) {
    if (!agentBubble || !task.partial) return;
    if (task.partial.kind === "answer" && task.partial.text) {
      agentBubble.innerHTML =
        renderMessageHtml(task.partial.text) +
        '<span class="stream-cursor"></span>';
      scrollChat();
    } else if (task.partial.kind === "thought" && agentStepLine) {
      agentStepLine.textContent = task.partial.text;
    }
  }

  function pollTask() {
    if (!currentTaskId) return;
    var taskId = currentTaskId;
    apiFetch("/tasks/" + taskId)
      .then(function (r) {
        return r.json().then(function (d) { return { ok: r.ok, d: d }; });
      })
      .then(function (res) {
        if (currentTaskId !== taskId) return; // stale poll, new task
        var task = res.d;
        if (!res.ok || !task || !task.status) {
          // Task gone (server restarted) — finish with an error
          // instead of polling a 404 forever.
          finishTaskUI({ status: "error",
            error: "the task was lost (the server may have restarted). "
                   + "Send the message again." });
          return;
        }
        renderSteps(task.steps);
        renderPartial(task);

        if (task.pending_approval) {
          approvalDetail.textContent =
            task.pending_approval.action + " — " + task.pending_approval.detail;
          approvalCard.classList.remove("hidden");
          // The approval card lives in chat, behind the full-screen
          // browser overlay — without a signal the task stalls until
          // the user happens to minimize. Toast once per approval.
          if (browserOverlayOpen && !approvalToastShown) {
            approvalToastShown = true;
            showToast("Linda needs your approval — minimize the " +
                      "browser to Approve or Reject.", true);
          }
        } else {
          approvalCard.classList.add("hidden");
          approvalToastShown = false;
        }

        if (task.status === "done" || task.status === "error" || task.status === "stopped") {
          finishTaskUI(task);
        } else {
          // A long first reply shows no steps and no streamed text yet
          // — after 20s of that, say so instead of leaving a frozen
          // spinner (a stalled stream can sit like that for minutes
          // before the server gives up and errors).
          if (agentStepLine && task.steps.length === 0 && !task.partial
              && Date.now() - taskStartedAt > 20000) {
            agentStepLine.textContent =
              "Still working — the reply is taking a while…";
          }
          // Poll faster while a reply is streaming in, so the text
          // grows smoothly; back to the calm pace otherwise.
          schedulePoll(task.partial ? 350 : 900);
        }
      })
      .catch(function () {
        // Transient network hiccup — keep polling, and show the
        // offline banner (the retry loop re-checks /health).
        markOffline();
        schedulePoll(900);
      });
  }

  function schedulePoll(delay) {
    stopPolling();
    pollTimer = setTimeout(pollTask, delay);
  }

  function startPolling() {
    stopPolling();
    pollTask();
  }

  function stopPolling() {
    if (pollTimer) {
      clearTimeout(pollTimer);
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  // ---- Stop a running task ----
  stopBtn.addEventListener("click", function () {
    stopSpeaking(); // a running reply stops talking too
    if (!currentTaskId) {
      if (sending) showToast("Starting the task — one moment…");
      return;
    }
    stopBtn.disabled = true;
    stopBtn.innerHTML = "…";
    apiFetch("/tasks/" + currentTaskId + "/stop", { method: "POST" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (d && d.message) showToast(d.message);
      })
      .catch(function () {
        stopBtn.disabled = false;
        stopBtn.innerHTML = STOP_ICON;
        showToast("The stop request didn't reach the server — try again.", true);
      });
  });

  // ---- Send a message ----
  // A failed send shows the error in the agent bubble. Only a
  // NETWORK failure means "offline" — an HTTP error from a server
  // that answered (400, 401, 500) is not offline, and saying so
  // hides the real reason: a wrong API token used to show the
  // Offline banner even though the server was up and the bubble
  // already said the token was wrong.
  function failSend(errText, offline) {
    stopPolling();
    sending = false;
    currentTaskId = null;
    syncBrowserStopBtn();
    if (offline) markOffline(); // the /chat call never reached the server
    if (agentBubble) {
      agentBubble.innerHTML = renderMessageHtml(errText);
      agentBubble.classList.add("error");
      agentBubble.dataset.speakText = errText;
      agentBubble.dataset.copyText = errText;
      var errSpeakBtn = agentBubble.parentElement.querySelector(".speak-btn");
      if (errSpeakBtn) errSpeakBtn.classList.remove("hidden");
      var errCopyBtn = agentBubble.parentElement.querySelector(".copy-btn");
      if (errCopyBtn) errCopyBtn.classList.remove("hidden");
      var errRetryBtn = agentBubble.parentElement.querySelector(".retry-btn");
      if (errRetryBtn) errRetryBtn.classList.remove("hidden");
    }
    agentBubble = null;
    sendBtn.disabled = false;
    stopBtn.classList.add("hidden");
    announceReply(errText);
  }

  function sendMessage(text) {
    text = (text || "").trim();
    if (!text || taskBusy()) return false;
    if (historyBlocked()) { warnHistoryBlocked(); return false; }
    sending = true; // until the server answers with a task id
    lastUserText = text; // the retry button re-sends this
    taskStartedAt = Date.now();
    stopSpeaking(); // a new message silences the previous reply

    var userBubble = addBubble("user", renderMessageHtml(text));
    userBubble.dataset.copyText = text;
    agentBubble = addBubble(
      "agent",
      '<span class="spinner"></span>Working…<div class="step-line"></div>'
    );
    agentBubble.dataset.retryText = text;
    agentStepLine = agentBubble.querySelector(".step-line");
    renderedSteps = 0;
    stepsEl.innerHTML = "";
    sendBtn.disabled = true;
    stopBtn.classList.remove("hidden");
    browserStopBtn.textContent = "Stop task";
    syncBrowserStopBtn();

    apiFetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: text,
        conversation_id: currentConversationId,
        // Fresh new chat (first open / New chat): the server creates
        // it on this first message instead of using the last old chat.
        new_conversation: currentConversationId === null,
      }),
    })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok || !res.d.task_id) {
          // The server answered — show its reason, don't cry offline.
          failSend("Error: " + ((res.d && res.d.detail) || "Couldn't start the task."), false);
          return;
        }
        if (res.d.conversation_id) currentConversationId = res.d.conversation_id;
        loadConversations(); // a fresh chat now exists in history
        currentTaskId = res.d.task_id;
        sending = false;
        syncBrowserStopBtn();
        startPolling();
      })
      .catch(function (err) {
        // fetch itself failed (or the reply wasn't JSON): the server
        // was not reached, so offline is the honest diagnosis. Say
        // it plainly — the raw "Failed to fetch" meant nothing.
        failSend("Error: couldn't reach the server — check it's " +
          "running and you're online, then tap Retry.", true);
      });
    return true;
  }

  // ---- Side chats (conversations) ----
  // Each chat has its own transcript on the server. Opening the app
  // starts a fresh new chat; the Chats list switches between the
  // saved conversations. The static welcome
  // bubble stays on top; restored messages render below it, oldest
  // first. Agent replies get a working speaker button, just like
  // fresh ones. Error replies keep their red bubble (the server saves
  // them as "Error: ..."). Switching is blocked while a task runs —
  // the reply always lands in the chat it was sent from.
  var TRASH_ICON = '<svg class="btn-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M5.2 6.4 H18.8 M9.2 6.4 V4.6 a1.4 1.4 0 0 1 1.4 -1.4 h2.8 a1.4 1.4 0 0 1 1.4 1.4 V6.4 M6.6 6.4 L7.4 19.2 a1.6 1.6 0 0 0 1.6 1.4 h6 a1.6 1.6 0 0 0 1.6 -1.4 L17.4 6.4 M10 10.2 V16.6 M14 10.2 V16.6" fill="none" stroke="url(#voiceGrad)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  var PENCIL_ICON = '<svg class="btn-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M16.8 4.2 a1.9 1.9 0 0 1 2.7 0 l.3.3 a1.9 1.9 0 0 1 0 2.7 L8.6 18.4 L3.6 19.6 L4.8 14.6 Z M14.9 6.1 L17.9 9.1" fill="none" stroke="url(#voiceGrad)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  function clearChatBubbles() {
    // Keep the static welcome bubble (first child); drop the rest.
    while (messagesEl.children.length > 1) {
      messagesEl.removeChild(messagesEl.lastChild);
    }
    shownSecureCards = {};
    agentBubble = null;
    agentStepLine = null;
    chatMsgCount = 0;
  }

  function renderHistoryMessages(messages) {
    var prevUserText = "";
    batchRendering = true;
    messages.forEach(function (m) {
      if (m.role !== "user" && m.role !== "agent") return;
      var text = m.text || "";
      // So a restored error reply's retry button still knows what to
      // re-send after a page reload.
      if (m.role === "user") { lastUserText = text; prevUserText = text; }
      var isError = m.role === "agent" && text.indexOf("Error: ") === 0;
      var bubble = addBubble(
        m.role,
        renderMessageHtml(text),
        isError,
        m.created_at
      );
      bubble.dataset.copyText = text;
      if (m.role === "agent") {
        bubble.dataset.retryText = prevUserText;
        bubble.dataset.speakText = text;
        var speakBtn = bubble.parentElement.querySelector(".speak-btn");
        if (speakBtn) speakBtn.classList.remove("hidden");
        var copyBtn = bubble.parentElement.querySelector(".copy-btn");
        if (copyBtn) copyBtn.classList.remove("hidden");
        // A restored error reply keeps its retry button.
        if (isError) {
          var retryBtn = bubble.parentElement.querySelector(".retry-btn");
          if (retryBtn) retryBtn.classList.remove("hidden");
        }
      }
    });
    batchRendering = false;
    scrollChat(true); // land on the latest message, no smooth crawl
  }

  // A slow /chat/history response for a chat the user already left
  // used to render into the new chat (switching chats fast mixed
  // both transcripts — and the retry button then re-sent the WRONG
  // chat's last message). The generation check drops any response
  // that is no longer for the open chat.
  // While the open chat's history is loading — or after it failed
  // to load — sending/editing is blocked: the transcript on screen
  // is empty, so a send would append blind to a chat the user
  // can't see, and edit indices would point at the wrong messages.
  function historyBlocked() {
    return historyLoading || historyLoadFailed;
  }
  function warnHistoryBlocked() {
    showToast(historyLoading
      ? "This chat's history is still loading — one moment…"
      : "This chat's history didn't load — tap Retry above first.", true);
  }
  function removeHistoryRetry() {
    var old = messagesEl.querySelector(".history-retry");
    if (old) old.remove();
  }
  function showHistoryRetry(conversationId) {
    removeHistoryRetry();
    var wrap = document.createElement("div");
    wrap.className = "history-retry";
    wrap.setAttribute("role", "alert");
    var text = document.createElement("span");
    text.textContent = "Couldn't load this chat's history. " +
      "Sending is paused until it loads.";
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn";
    btn.textContent = "Retry";
    btn.setAttribute("aria-label", "Retry loading chat history");
    btn.addEventListener("click", function () {
      btn.disabled = true;
      loadChatHistory(conversationId);
    });
    wrap.appendChild(text);
    wrap.appendChild(btn);
    messagesEl.appendChild(wrap);
    scrollChat();
  }

  function loadChatHistory(conversationId) {
    var gen = ++chatHistoryGen;
    historyLoading = true;
    historyLoadFailed = false;
    removeHistoryRetry();
    var url = "/chat/history" +
      (conversationId ? "?conversation_id=" + conversationId : "");
    return apiFetch(url)
      .then(function (r) {
        // An HTTP error body is not history: rendering it as an
        // empty chat hid the failure (and unblocked sending).
        if (!r.ok) throw new Error("history " + r.status);
        return r.json();
      })
      .then(function (d) {
        if (gen !== chatHistoryGen) return; // user switched chats meanwhile
        historyLoading = false;
        if (d && d.conversation_id) currentConversationId = d.conversation_id;
        renderHistoryMessages((d && d.messages) || []);
        restoreDraft(); // the open chat's unsent draft comes back
      })
      .catch(function () {
        if (gen !== chatHistoryGen) return; // user switched chats meanwhile
        // Server down or history unavailable: keep the welcome
        // bubble, restore the draft, and block send/edit (with a
        // Retry) until the history actually loads.
        historyLoading = false;
        historyLoadFailed = true;
        restoreDraft();
        showHistoryRetry(conversationId);
      });
  }

  function exportFileStamp(d) {
    function pad(n) { return (n < 10 ? "0" : "") + n; }
    return d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) +
      "-" + pad(d.getHours()) + pad(d.getMinutes());
  }

  function formatChatDate(iso) {
    try {
      var d = new Date(iso);
      return d.toLocaleDateString(undefined, { day: "numeric", month: "short" }) +
        ", " + d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
    } catch (e) { return ""; }
  }

  function renderChatsList() {
    chatsList.innerHTML = "";
    if (!conversations.length) {
      chatsList.innerHTML = '<p class="steps-empty">' +
        (chatSearchQuery
          ? "No chats match your search."
          : "No chats yet — start a new one.") + "</p>";
      return;
    }
    // Most recently active first, exactly as the server returns them.
    conversations.forEach(function (c) {
      var row = document.createElement("div");
      row.className = "chat-item" + (c.id === currentConversationId ? " active" : "");
      var main = document.createElement("button");
      main.type = "button";
      main.className = "chat-item-main";
      main.innerHTML =
        '<span class="chat-item-title">' + escapeHtml(c.title || "New chat") + "</span>" +
        '<span class="chat-item-meta">' + escapeHtml(formatChatDate(c.updated_at)) +
        (c.message_count ? " · " + c.message_count + " messages" : "") + "</span>";
      main.addEventListener("click", function () { openConversation(c.id); });
      var ren = document.createElement("button");
      ren.type = "button";
      ren.className = "chat-rename-btn";
      ren.title = "Rename chat";
      ren.setAttribute("aria-label",
        'Rename chat "' + (c.title || "New chat") + '"');
      ren.innerHTML = PENCIL_ICON;
      ren.addEventListener("click", function (ev) {
        ev.stopPropagation();
        startInlineRename(row, c);
      });
      var del = document.createElement("button");
      del.type = "button";
      del.className = "chat-del-btn";
      del.title = "Delete chat";
      del.setAttribute("aria-label",
        'Delete chat "' + (c.title || "New chat") + '"');
      del.innerHTML = TRASH_ICON;
      del.addEventListener("click", function (ev) {
        ev.stopPropagation();
        deleteConversation(c.id, c.title);
      });
      row.appendChild(main);
      row.appendChild(ren);
      row.appendChild(del);
      chatsList.appendChild(row);
    });
  }

  // Generation guard: a slow search response must not overwrite a
  // newer list (clearing the search box used to end with the stale
  // filtered result — often "No chats yet" over a full history).
  var chatsListGen = 0;
  function loadConversations() {
    // A refresh must not clobber an active search: rename/delete/
    // task-finish refreshes used to replace the filtered list with
    // the full one while the search box still showed the query.
    if (chatSearchQuery) return searchChats(chatSearchQuery);
    var gen = ++chatsListGen;
    return apiFetch("/conversations")
      .then(function (r) {
        if (!r.ok) throw new Error("conversations " + r.status);
        return r.json();
      })
      .then(function (d) {
        if (gen !== chatsListGen) return conversations;
        conversations = (d && d.conversations) || [];
        renderChatsList();
        return conversations;
      })
      .catch(function () { return conversations; });
  }

  // Chats search: the server matches title + message text; an empty
  // box goes back to the full list. Debounced so typing doesn't spam.
  function searchChats(q) {
    chatSearchQuery = (q || "").trim();
    if (!chatSearchQuery) return loadConversations();
    var gen = ++chatsListGen;
    return apiFetch("/conversations/search?q=" + encodeURIComponent(chatSearchQuery))
      .then(function (r) {
        if (!r.ok) throw new Error("search " + r.status);
        return r.json();
      })
      .then(function (d) {
        if (gen !== chatsListGen) return conversations; // newer search/list won
        conversations = (d && d.conversations) || [];
        renderChatsList();
        return conversations;
      })
      .catch(function () { return conversations; }); // keep list on a hiccup
  }
  if (chatsSearch) {
    chatsSearch.addEventListener("input", function () {
      if (chatSearchTimer) clearTimeout(chatSearchTimer);
      chatSearchTimer = setTimeout(function () {
        searchChats(chatsSearch.value);
      }, 250);
    });
  }

  function openConversation(id) {
    if (taskBusy()) {
      showToast("Wait for the current task to finish, or stop it first.", true);
      return;
    }
    saveDraftNow(); // keep the old chat's draft under its own id
    if (draftTimer) { clearTimeout(draftTimer); draftTimer = null; }
    if (editingMsg) { editingMsg = null; editHint.classList.add("hidden"); }
    currentConversationId = id;
    // Clear the composer now: the old chat's unsent text used to
    // stay (and get saved as this chat's draft) when this chat had
    // no draft of its own. loadChatHistory restores this chat's.
    inputEl.value = "";
    inputEl.style.removeProperty("height");
    clearChatBubbles();
    closeModal(chatsModal);
    renderChatsList();
    loadChatHistory(id);
    inputEl.focus();
  }

  // Open a fresh, empty new chat. Nothing is created on the server
  // yet — the chat is created by its first message (sendMessage sets
  // new_conversation), so opening the app or tapping New chat never
  // litters history with empty chats. Old chats stay in history.
  function openFreshChat() {
    saveDraftNow(); // keep the old chat's draft under its own id
    if (draftTimer) { clearTimeout(draftTimer); draftTimer = null; }
    if (editingMsg) { editingMsg = null; editHint.classList.add("hidden"); }
    currentConversationId = null;
    chatHistoryGen++; // drop any in-flight history load
    historyLoading = false;
    historyLoadFailed = false;
    clearChatBubbles();
    inputEl.value = readDraft(); // draft typed in a fresh chat
    autosizeComposer();
    renderChatsList();
    inputEl.focus();
  }

  function newConversation() {
    if (taskBusy()) {
      showToast("Wait for the current task to finish, or stop it first.", true);
      return;
    }
    closeModal(chatsModal);
    openFreshChat();
  }

  // Rename inline in the list: the row turns into a text field with
  // Save / Cancel (Enter saves, Escape cancels) — no browser prompt.
  function startInlineRename(row, c) {
    if (row.querySelector(".chat-rename-form")) return;
    var form = document.createElement("div");
    form.className = "chat-rename-form";
    var input = document.createElement("input");
    input.type = "text";
    input.className = "chat-rename-input";
    input.value = c.title || "New chat";
    input.maxLength = 120;
    input.setAttribute("aria-label", "New chat title");
    var save = document.createElement("button");
    save.type = "button";
    save.className = "btn chat-rename-save";
    save.textContent = "Save";
    var cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "btn chat-rename-cancel";
    cancel.textContent = "Cancel";
    form.appendChild(input);
    form.appendChild(save);
    form.appendChild(cancel);
    Array.prototype.forEach.call(row.children, function (el) {
      el.classList.add("hidden");
    });
    row.appendChild(form);
    input.focus();
    input.select();
    function done() { renderChatsList(); }
    function commit() {
      if (save.disabled) return; // Enter + click double-commit
      var next = input.value.trim();
      if (!next || next === (c.title || "New chat")) { done(); return; }
      save.disabled = true;
      apiFetch("/conversations/" + c.id, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: next }),
      })
        .then(function (r) { if (!r.ok) throw new Error("rename"); return r.json(); })
        .then(function () { return loadConversations(); })
        .catch(function () {
          showToast("Couldn't rename the chat — try again.", true);
          done();
        });
    }
    save.addEventListener("click", commit);
    cancel.addEventListener("click", done);
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); commit(); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(); }
    });
  }

  function deleteConversation(id, title) {
    if (taskBusy() && id === currentConversationId) {
      showToast("Wait for the current task to finish, or stop it first.", true);
      return;
    }
    if (!window.confirm('Delete chat "' + (title || "New chat") + '"? Its messages will be gone.')) return;
    apiFetch("/conversations/" + id, { method: "DELETE" })
      .then(function (r) { if (!r.ok) throw new Error("delete"); return r.json(); })
      .then(function () { return loadConversations(); })
      .then(function () {
        if (id === currentConversationId) {
          // Deleted the open chat — land on a fresh new chat, not
          // on some old one.
          openFreshChat();
        } else {
          renderChatsList();
        }
      })
      .catch(function () {
        showToast("Couldn't delete the chat — try again.", true);
      });
  }

  function initConversations() {
    // First open always starts a fresh new chat — the last old chat
    // is NOT reopened. Old chats stay untouched in history; the
    // fresh chat is created server-side by its first message.
    currentConversationId = null;
    loadConversations();
    restoreDraft();
  }

  chatsBtn.addEventListener("click", function () {
    // Fresh open = full list (clear any leftover search text).
    chatSearchQuery = "";
    if (chatsSearch) chatsSearch.value = "";
    loadConversations();
    openModal(chatsModal);
  });
  chatsClose.addEventListener("click", function () { closeModal(chatsModal); });
  newChatBtn.addEventListener("click", newConversation);
  newChatBtn2.addEventListener("click", newConversation);

  // ---- Draft auto-save (per open chat) ----
  // The composer text is saved to localStorage as the user types
  // (debounced 300ms), under a key that includes the conversation id,
  // restored when that chat is reopened, and cleared on send.
  var DRAFT_PREFIX = "linda-draft-";
  var draftTimer = null;
  function draftKey() { return DRAFT_PREFIX + (currentConversationId || "new"); }
  function readDraft() {
    try { return localStorage.getItem(draftKey()) || ""; } catch (e) { return ""; }
  }
  function saveDraftNow() {
    try { localStorage.setItem(draftKey(), inputEl.value); } catch (e) {}
  }
  function scheduleDraftSave() {
    // While editing a sent message the composer holds the edited
    // text, not a draft — saving it would clobber the real draft.
    if (editingMsg) return;
    if (draftTimer) clearTimeout(draftTimer);
    draftTimer = setTimeout(saveDraftNow, 300);
  }
  function clearDraft() {
    try { localStorage.removeItem(draftKey()); } catch (e) {}
  }
  function restoreDraft() {
    // Always set (even to ""): leaving the previous chat's text in
    // place when this chat has no draft leaked it across chats.
    // Unless the user already started typing while history loaded.
    if (inputEl.value && inputEl.value !== readDraft()) return;
    inputEl.value = readDraft();
    inputEl.style.removeProperty("height");
    autosizeComposer();
  }

  // Composer grows as you type (up to 120px). The grow logic lives in
  // one place so typing and sending can never disagree about height.
  function autosizeComposer() {
    inputEl.style.height = "auto";
    inputEl.style.height = Math.min(inputEl.scrollHeight, 120) + "px";
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var text = inputEl.value;
    if (!text.trim()) return;
    if (taskBusy()) {
      // Keep the typed text: it used to be cleared here and then
      // silently dropped by sendMessage's busy guard.
      showToast("Wait for the current task to finish, or stop it first.", true);
      return;
    }
    if (historyBlocked()) {
      // Same: keep the typed text until history loads.
      warnHistoryBlocked();
      return;
    }
    if (editingMsg) {
      // Edit mode: truncate first (submitEdit clears the composer
      // only once the truncate succeeded — on failure the edited
      // text stays put and nothing is re-sent).
      submitEdit(text);
      return;
    }
    inputEl.value = "";
    // Snap back to a single line IMMEDIATELY on send: drop the inline
    // height entirely (back to the rows="1" default) instead of leaving
    // a stale two-line height behind after the programmatic clear.
    inputEl.style.removeProperty("height");
    clearDraft();
    sendMessage(text);
  });

  // Enter sends, Shift+Enter makes a new line. Textarea grows as you type.
  inputEl.addEventListener("keydown", function (e) {
    // IME composition (transliteration keyboards): Enter confirms
    // the composed word — it must not send the message.
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      form.requestSubmit();
    }
  });
  inputEl.addEventListener("input", autosizeComposer);
  inputEl.addEventListener("input", scheduleDraftSave);

  // ---- Approval buttons (ask mode only) ----
  function decide(approve) {
    if (!currentTaskId) return;
    apiFetch("/tasks/" + currentTaskId + "/approve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ approve: approve }),
    }).catch(function () { /* polling will surface any problem */ });
    approvalCard.classList.add("hidden");
  }
  document.getElementById("approveYes").addEventListener("click", function () { decide(true); });
  document.getElementById("approveNo").addEventListener("click", function () { decide(false); });

  // ---- Secure credential box (v0.7) ----
  // When the user enables WhatsApp/Instagram auto-reply in chat and a
  // token/ID is missing, the server records a pending request and this
  // renders a masked input card in the chat flow. The token is pasted
  // here once — never as a plain chat message — saved to .env, and
  // auto-reply starts. Values are never logged or shown back.
  var SECURE_FIELD_META = {
    whatsapp: {
      token: { label: "WhatsApp access token", hint: "Meta dashboard → WhatsApp → API Setup → permanent token (create it via a System User). Steps: MESSAGING_SETUP.md Part A." },
      target_id: { label: "WhatsApp phone number ID", hint: "Find it in Meta dashboard → WhatsApp → API Setup." },
      verify_token: { label: "Verify token", hint: "Make up any secret string (e.g. linda-verify-12345) — enter the same string when verifying the webhook in the Meta dashboard." },
      app_secret: { label: "App secret (optional)", hint: "Meta app → Settings → Basic → App Secret. Used to check webhook signatures — optional, it works without it.", optional: true }
    },
    instagram: {
      token: { label: "Instagram access token (Page token)", hint: "Access token of the linked Facebook Page. Steps: MESSAGING_SETUP.md Part B." },
      target_id: { label: "Facebook Page ID", hint: "ID of the Facebook Page linked to Instagram." },
      verify_token: { label: "Verify token", hint: "Make up any secret string — enter the same string when verifying the webhook in the Meta dashboard." },
      app_secret: { label: "App secret (optional)", hint: "Meta app → Settings → Basic → App Secret. Used to check webhook signatures.", optional: true }
    }
  };
  var SECURE_FIELD_ORDER = ["token", "target_id", "verify_token", "app_secret"];
  var shownSecureCards = {}; // key -> card element (one card per request)
  var dismissedSecureCards = {}; // key -> true (hidden for this session)

  var LOCK_ICON = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M7.5 10.5 V7.8 a4.5 4.5 0 0 1 9 0 v2.7" fill="none" stroke="url(#voiceGrad)" stroke-width="1.8" stroke-linecap="round"/><rect x="5" y="10.5" width="14" height="9.5" rx="3" fill="url(#voiceGrad)"/><circle cx="12" cy="14.6" r="1.4" fill="#fff"/></svg>';
  var CLOSE_ICON = '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M6.8 6.8 L17.2 17.2 M17.2 6.8 L6.8 17.2" fill="none" stroke="url(#voiceGrad)" stroke-width="2.1" stroke-linecap="round"/></svg>';

  function secureCardKey(platform, fields) {
    return platform + ":" + fields.slice().sort().join(",");
  }

  function checkMessagingPending() {
    apiFetch("/messaging/pending")
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var pending = (d && d.pending) || [];
        pending.forEach(function (req) {
          var key = secureCardKey(req.platform, req.fields);
          if (shownSecureCards[key] || dismissedSecureCards[key]) return;
          renderSecureCard(req.platform, req.fields, key);
        });
      })
      .catch(function () { /* server down — try again after the next task */ });
  }

  function renderSecureCard(platform, fields, key) {
    var meta = SECURE_FIELD_META[platform] || {};
    var name = platform === "whatsapp" ? "WhatsApp" : "Instagram";
    var ordered = SECURE_FIELD_ORDER.filter(function (f) { return fields.indexOf(f) !== -1; });
    if (ordered.length === 0) return;

    var card = document.createElement("div");
    card.className = "secure-card";
    var head = document.createElement("div");
    head.className = "secure-card-head";
    head.innerHTML = LOCK_ICON + '<span class="secure-card-title">' + escapeHtml(name) + ' setup — secure box</span>';
    var closeBtn = document.createElement("button");
    closeBtn.className = "secure-card-close";
    closeBtn.setAttribute("aria-label", "Close");
    closeBtn.innerHTML = CLOSE_ICON;
    closeBtn.addEventListener("click", function () {
      dismissedSecureCards[key] = true;
      delete shownSecureCards[key];
      card.remove();
    });
    head.appendChild(closeBtn);
    card.appendChild(head);

    var note = document.createElement("p");
    note.className = "secure-card-note";
    note.textContent = "Paste the token here — this is not a chat message, and the token will never be shown (it stays masked). Auto-reply starts as soon as you save.";
    card.appendChild(note);

    var inputs = {};
    ordered.forEach(function (field) {
      var m = meta[field] || { label: field };
      var wrap = document.createElement("label");
      wrap.className = "field";
      var lab = document.createElement("span");
      lab.className = "field-label";
      lab.textContent = m.label;
      var input = document.createElement("input");
      input.type = (field === "target_id") ? "text" : "password";
      input.autocomplete = "off";
      input.placeholder = m.optional ? "Optional — you can leave it blank" : "";
      var hint = document.createElement("span");
      hint.className = "field-hint";
      hint.textContent = m.hint || "";
      wrap.appendChild(lab);
      wrap.appendChild(input);
      wrap.appendChild(hint);
      card.appendChild(wrap);
      inputs[field] = input;
    });

    var msg = document.createElement("div");
    msg.className = "form-msg hidden secure-card-msg";
    card.appendChild(msg);

    var saveBtn = document.createElement("button");
    saveBtn.className = "btn btn-yes";
    saveBtn.style.width = "100%";
    saveBtn.textContent = "Save — turn on auto-reply";
    saveBtn.addEventListener("click", function () {
      var values = {};
      ordered.forEach(function (field) {
        var v = inputs[field].value.trim();
        if (v) values[field] = v;
      });
      if (Object.keys(values).length === 0) {
        msg.textContent = "Enter something first — all fields are empty.";
        msg.className = "form-msg error secure-card-msg";
        return;
      }
      saveBtn.disabled = true;
      saveBtn.textContent = "Saving…";
      msg.classList.add("hidden");
      apiFetch("/messaging/credentials", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ platform: platform, values: values })
      })
        .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (res) {
          if (!res.ok) throw new Error((res.d && res.d.detail) || "Couldn't save.");
          // Clear the inputs (values must not linger in the DOM) and
          // show the server's message in place of the form.
          ordered.forEach(function (field) { inputs[field].value = ""; });
          delete shownSecureCards[key];
          card.innerHTML = "";
          var done = document.createElement("p");
          done.className = "secure-card-done";
          done.textContent = (res.d && res.d.message) || "Saved.";
          card.appendChild(done);
          showToast("Credentials saved.");
          // Anything still missing gets a fresh card.
          setTimeout(checkMessagingPending, 600);
        })
        .catch(function (err) {
          msg.textContent = err.message || "Couldn't save.";
          msg.className = "form-msg error secure-card-msg";
          saveBtn.disabled = false;
          saveBtn.textContent = "Save — turn on auto-reply";
        });
    });
    card.appendChild(saveBtn);

    messagesEl.appendChild(card);
    shownSecureCards[key] = card;
    scrollChat();
  }

  // (v0.5: the demo suggestion chips were removed — the composer sits
  // clean at the bottom. The demo prompts still live in DEMO_GUIDE.md.)

  // ---- Steps bottom sheet (phones) ----
  function openSheet() {
    stepsCol.classList.add("open");
    backdrop.classList.remove("hidden");
    stepsBtn.setAttribute("aria-expanded", "true");
  }
  function closeSheet() {
    stepsCol.classList.remove("open");
    backdrop.classList.add("hidden");
    stepsBtn.setAttribute("aria-expanded", "false");
  }
  stepsBtn.addEventListener("click", openSheet);
  stepsClose.addEventListener("click", closeSheet);
  backdrop.addEventListener("click", closeSheet);

  // ---- Activity (past tasks, from the saved log) ----
  // GET /tasks/history is the durable SQLite log — it survives a
  // server restart, unlike the in-memory /tasks list. Each row shows
  // what was asked, when, and how it ended (done / error / stopped).
  function renderActivity(tasks) {
    if (!tasks || !tasks.length) {
      activityList.innerHTML = '<p class="steps-empty">No finished tasks yet — send Linda a message and it will show up here.</p>';
      return;
    }
    activityList.innerHTML = "";
    tasks.forEach(function (t) {
      var row = document.createElement("div");
      row.className = "activity-row";
      var status = t.status || "done";
      var pill = document.createElement("span");
      pill.className = "act-pill act-" + status;
      pill.textContent = status === "done" ? "Done"
        : status === "error" ? "Failed" : "Stopped";
      var head = document.createElement("div");
      head.className = "activity-head";
      head.appendChild(pill);
      var when = document.createElement("span");
      when.className = "activity-when";
      when.textContent = t.created_at ? formatChatDate(t.created_at) : "";
      head.appendChild(when);
      row.appendChild(head);
      var task = document.createElement("div");
      task.className = "activity-task";
      task.textContent = (t.task || "").slice(0, 200);
      row.appendChild(task);
      if (t.result) {
        var res = document.createElement("div");
        res.className = "activity-result";
        res.textContent = String(t.result).slice(0, 200);
        row.appendChild(res);
      }
      activityList.appendChild(row);
    });
  }

  function loadActivity() {
    activityList.innerHTML = '<p class="steps-empty">Loading activity…</p>';
    apiFetch("/tasks/history?limit=50")
      .then(function (r) {
        if (!r.ok) throw new Error("activity " + r.status);
        return r.json();
      })
      .then(function (d) { renderActivity((d && d.tasks) || []); })
      .catch(function () {
        activityList.innerHTML = '<p class="steps-empty">Couldn\'t load activity — is the server running?</p>';
      });
  }

  if (activityBtn) activityBtn.addEventListener("click", function () {
    loadActivity();
    openModal(activityModal);
  });
  if (activityClose) activityClose.addEventListener("click", function () { closeModal(activityModal); });
  if (activityRefresh) activityRefresh.addEventListener("click", loadActivity);

  // ---- Welcome tour (first run + Settings → Help) ----
  // Four short steps in a modal — no element spotlighting, so it
  // works the same on phone and desktop. Shown once automatically
  // (localStorage flag); reopen anytime from Settings → Help.
  var TOUR_KEY = "linda-tour-done";
  var TOUR_STEPS = [
    {
      title: "1. Chat with Linda",
      text: "Type what you need in the composer at the bottom. Linda plans the work and does it — you watch each step live in the Live steps panel (tap Steps on your phone)."
    },
    {
      title: "2. Browser — live",
      text: "When Linda opens a website, the browser fills the screen with tabs and an address bar, just like a real browser. Take control lets you click and type in the page yourself; minimize (top corner) returns to chat while it keeps running, and Stop task stops the work."
    },
    {
      title: "3. Connections",
      text: "Settings → Connections shows WhatsApp, Instagram and Gmail — what is connected right now, and how to connect the rest. Tokens are never shown here."
    },
    {
      title: "4. Settings & backup",
      text: "Settings holds the brain provider + key, model, dark mode, text size and notifications. Backup & restore downloads one file with all your chats — restoring adds them back, or replaces everything, but only with your say-so."
    }
  ];
  var tourStep = 0;

  function renderTourStep() {
    var step = TOUR_STEPS[tourStep];
    tourStepTitle.textContent = step.title;
    tourStepText.textContent = step.text;
    tourDots.innerHTML = "";
    TOUR_STEPS.forEach(function (_, i) {
      var dot = document.createElement("span");
      dot.className = "tour-dot" + (i === tourStep ? " active" : "");
      tourDots.appendChild(dot);
    });
    tourBack.disabled = tourStep === 0;
    tourNext.textContent = tourStep === TOUR_STEPS.length - 1 ? "Done" : "Next";
  }

  function markTourDone() {
    try { localStorage.setItem(TOUR_KEY, "1"); } catch (e) {}
  }

  function openTour() {
    tourStep = 0;
    renderTourStep();
    openModal(tourModal);
  }

  function closeTour() {
    markTourDone();
    closeModal(tourModal);
  }

  if (tourNext) tourNext.addEventListener("click", function () {
    if (tourStep === TOUR_STEPS.length - 1) { closeTour(); return; }
    tourStep++;
    renderTourStep();
  });
  if (tourBack) tourBack.addEventListener("click", function () {
    if (tourStep > 0) { tourStep--; renderTourStep(); }
  });
  if (tourSkip) tourSkip.addEventListener("click", closeTour);
  if (tourClose) tourClose.addEventListener("click", closeTour);
  if (tourBtn) tourBtn.addEventListener("click", function () {
    closeModal(settingsModal);
    openTour();
  });

  // ---- Backup & restore (Settings) ----
  // Export: GET /backup/export -> a linda-backup-YYYYMMDD-HHMM.json
  // download (all chats + facts + task history; no secrets ever).
  // Restore: pick a .json file -> merge (adds the backup's chats
  // alongside the current ones) or, only if the user confirms twice,
  // replace (wipes everything first). The file is validated on the
  // server before anything is written.
  function backupMsg(text, isError) {
    if (!backupMsgEl) return;
    backupMsgEl.textContent = text;
    backupMsgEl.className = "form-msg " + (isError ? "error" : "ok");
  }

  function exportBackup() {
    if (!backupExportBtn) return;
    backupExportBtn.disabled = true;
    apiFetch("/backup/export")
      .then(function (r) {
        if (!r.ok) throw new Error("export");
        return r.json();
      })
      .then(function (data) {
        var blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
        var a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = "linda-backup-" + exportFileStamp(new Date()) + ".json";
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
        backupMsg("Backup downloaded — keep the file somewhere safe.");
        showToast("Backup downloaded");
      })
      .catch(function () {
        backupMsg("Couldn't download the backup — is the server running?", true);
      })
      .then(function () { backupExportBtn.disabled = false; });
  }

  function restoreBackupFile(file) {
    if (taskBusy()) {
      // Restoring mid-task cleared the chat bubbles and the running
      // task's reply was lost when it finished.
      backupMsg("Wait for the current task to finish, then restore.", true);
      return;
    }
    var reader = new FileReader();
    reader.onload = function () {
      var backup;
      try {
        backup = JSON.parse(reader.result);
      } catch (e) {
        backupMsg("That file isn't a valid backup — pick the .json file Linda downloaded.", true);
        return;
      }
      if (!backup || backup.app !== "linda") {
        backupMsg("That file isn't a Linda backup.", true);
        return;
      }
      // The confirm names the chat count, so it must be a real count:
      // a string counted its characters ("4 chat(s)") and a number
      // showed "undefined chat(s)" before the server rejected the
      // file anyway. Reject non-array chats here, before any confirm.
      if (!Array.isArray(backup.conversations)) {
        backupMsg("That file isn't a valid backup — it has no chats in it.", true);
        return;
      }
      var count = backup.conversations.length;
      if (!window.confirm("Add this backup's " + count + " chat(s) alongside your current ones?\n\nOK = merge (nothing current is deleted).\nCancel = do nothing.")) {
        if (!window.confirm("Replace EVERYTHING with this backup instead?\n\nThis wipes all current chats, tasks and saved facts first. Only continue if you really mean it.")) {
          return;
        }
        sendRestore(backup, "replace", true);
        return;
      }
      sendRestore(backup, "merge", false);
    };
    reader.onerror = function () {
      backupMsg("Couldn't read that file — try again.", true);
    };
    reader.readAsText(file);
  }

  function sendRestore(backup, mode, confirmReplace) {
    backupMsg("Restoring…");
    apiFetch("/backup/restore", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ backup: backup, mode: mode, confirm_replace: confirmReplace }),
    })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok) throw new Error((res.d && res.d.detail) || "Restore failed.");
        var c = (res.d && res.d.restored) || {};
        backupMsg((res.d.message || "Backup restored.") +
          " (" + (c.conversations || 0) + " chats, " + (c.messages || 0) + " messages.)");
        showToast("Backup restored");
        if (editingMsg) { editingMsg = null; editHint.classList.add("hidden"); }
        loadConversations();
        clearChatBubbles();
        if (currentConversationId) loadChatHistory(currentConversationId);
      })
      .catch(function (err) {
        backupMsg(err.message || "Couldn't restore the backup.", true);
      });
  }

  if (backupExportBtn) backupExportBtn.addEventListener("click", exportBackup);
  if (backupRestoreBtn && backupFileInput) {
    backupRestoreBtn.addEventListener("click", function () { backupFileInput.click(); });
    backupFileInput.addEventListener("change", function () {
      var file = backupFileInput.files && backupFileInput.files[0];
      backupFileInput.value = "";
      if (!file) return;
      restoreBackupFile(file);
    });
  }

  // ---- PWA: install prompt + splash screen ----
  // beforeinstallprompt is stashed; the "Install app" button in
  // Settings appears only when the browser offers installation, and
  // tapping it calls prompt(). The splash overlay (index.html) fades
  // out once the app is ready; the fallback timer covers the case
  // where the load event already fired or never fires.
  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    deferredInstallPrompt = e;
    if (installAppBtn) installAppBtn.classList.remove("hidden");
  });
  if (installAppBtn) {
    installAppBtn.addEventListener("click", function () {
      if (!deferredInstallPrompt) return;
      deferredInstallPrompt.prompt();
      deferredInstallPrompt.userChoice.then(function (choice) {
        if (choice && choice.outcome === "accepted") {
          showToast("Linda is installing — look for it on your home screen.");
        }
        deferredInstallPrompt = null;
        installAppBtn.classList.add("hidden");
      }).catch(function () {
        deferredInstallPrompt = null;
      });
    });
  }

  var splashHidden = false;
  function hideSplash() {
    if (splashHidden || !splash) return;
    splashHidden = true;
    splash.classList.add("splash-hide");
    setTimeout(function () { if (splash.parentNode) splash.parentNode.removeChild(splash); }, 600);
  }
  window.addEventListener("load", function () { setTimeout(hideSplash, 250); });
  setTimeout(hideSplash, 2500);

  // ---- PWA: register the service worker ----
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {
        /* Offline caching is a bonus; the app works without it. */
      });
    });
  }

  loadDarkMode(); // apply the saved theme before first paint settles
  loadFontSize(); // apply the saved text size (same, no flash)
  startHealthPolling();
  loadHealth(true); // Auto-show the Status panel on first run if broken.
  initConversations(); // first open: fresh new chat, old ones in history.
  checkMessagingPending(); // Show the secure box if a setup is waiting.
  // First run ever: show the welcome tour once the app has settled
  // (the splash is gone by then); never again unless asked from Help.
  // It waits for the health check to settle GREEN and for no other
  // modal to be open — on a broken first run the Status panel
  // auto-pops instead, and the tour must never stack over it. If
  // health never goes green, the tour stays for Settings → Help.
  // The flag is only set when the tour is closed, so a skipped
  // auto-show is not lost: it shows on a later clean first run.
  try {
    if (!localStorage.getItem(TOUR_KEY)) {
      var tourTries = 0;
      var tourTimer = setInterval(function () {
        tourTries++;
        // The tour may already be done (user finished it, or opened it
        // from Help and closed it) — stop polling instead of popping
        // it up again over whatever they are doing.
        try {
          if (localStorage.getItem(TOUR_KEY)) {
            clearInterval(tourTimer);
            return;
          }
        } catch (e) {}
        var anyModalOpen = Array.prototype.some.call(
          document.querySelectorAll(".modal"),
          function (m) { return !m.classList.contains("hidden"); });
        if (healthSettledOk && !anyModalOpen) {
          clearInterval(tourTimer);
          openTour();
        } else if (tourTries >= 10) {
          clearInterval(tourTimer);
        }
      }, 1000);
    }
  } catch (e) {}
  // The static welcome bubble gets its speaker + copy buttons too.
  (function () {
    var welcome = messagesEl.querySelector(".msg.agent .bubble");
    if (welcome) {
      welcome.dataset.speakText = welcome.innerText || "";
      welcome.dataset.copyText = welcome.innerText || "";
      var btn = attachSpeakButton(welcome.parentElement, welcome);
      if (btn) btn.classList.remove("hidden");
      var copyBtn = attachCopyButton(welcome.parentElement, welcome, false);
      if (copyBtn) copyBtn.classList.remove("hidden");
      var welcomeTime = document.createElement("div");
      welcomeTime.className = "msg-time";
      welcomeTime.textContent = formatMsgTime(null);
      welcome.parentElement.appendChild(welcomeTime);
    }
  })();
  inputEl.focus();
})();

