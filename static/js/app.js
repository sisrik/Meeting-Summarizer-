(() => {
  const main = document.getElementById("main");
  const historyList = document.getElementById("history-list");
  const toastEl = document.getElementById("toast");
  const modal = document.getElementById("confirm-modal");
  const sidebar = document.getElementById("sidebar");
  const overlay = document.getElementById("sidebar-overlay");
  const maxUploadMb = window.MEETBRIEF?.maxUploadMb || 25;

  const STAGES = [
    ["preparing", "Preparing audio"],
    ["transcribing", "Transcribing meeting"],
    ["analyzing", "Analyzing discussion"],
    ["extracting_decisions", "Extracting decisions"],
    ["extracting_actions", "Identifying action items"],
    ["finalizing", "Finalizing meeting brief"],
  ];

  let meetings = [];
  let selectedFile = null;
  let pollTimer = null;
  let pendingDeleteId = null;
  let toastTimer = null;

  document.getElementById("new-meeting-btn").addEventListener("click", () => {
    closeSidebar();
    location.hash = "#/new";
  });
  document.getElementById("menu-btn").addEventListener("click", openSidebar);
  overlay.addEventListener("click", closeSidebar);
  document.getElementById("confirm-cancel").addEventListener("click", closeModal);
  document.getElementById("confirm-accept").addEventListener("click", confirmDelete);
  window.addEventListener("hashchange", render);
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeModal();
      closeSidebar();
    }
  });

  init();

  async function init() {
    await refreshMeetings();
    render();
  }

  function route() {
    const hash = location.hash || "#/";
    const meetingMatch = hash.match(/^#\/meetings\/([^/]+)/);
    if (meetingMatch) {
      return { name: "meeting", id: meetingMatch[1] };
    }
    if (hash === "#/new") {
      return { name: "new" };
    }
    return { name: "home" };
  }

  async function refreshMeetings() {
    try {
      const data = await api("/api/meetings");
      meetings = data.meetings || [];
      renderHistory();
    } catch (error) {
      showToast(error.message);
    }
  }

  function renderHistory() {
    historyList.innerHTML = "";
    if (!meetings.length) {
      historyList.innerHTML = '<p class="history-empty">No meetings yet.</p>';
      return;
    }
    const current = route();
    meetings.forEach((meeting) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "history-item" + (current.id === meeting.id ? " active" : "");
      button.innerHTML = `
        <div class="title">${escapeHtml(meeting.title || "Untitled meeting")}</div>
        <div class="meta">${escapeHtml(formatRelative(meeting.created_at))} · ${escapeHtml(meeting.status)}</div>
      `;
      button.addEventListener("click", () => {
        closeSidebar();
        location.hash = `#/meetings/${meeting.id}`;
      });
      historyList.appendChild(button);
    });
  }

  function render() {
    clearPoll();
    const current = route();
    renderHistory();
    if (current.name === "new" || current.name === "home") {
      renderUpload();
      return;
    }
    renderMeeting(current.id);
  }

  function renderUpload() {
    selectedFile = null;
    main.innerHTML = `
      <section class="hero">
        <h1>Turn conversations into decisions.</h1>
        <p class="lede">Upload a meeting recording and get a transcript, the decisions that were actually made, and the next steps that follow from them.</p>
      </section>
      <section class="panel" aria-labelledby="upload-title">
        <h2 id="upload-title">New meeting</h2>
        <label class="dropzone" id="dropzone" for="audio-input">
          <input id="audio-input" type="file" accept=".mp3,.wav,.m4a,.mp4,.webm,.mpeg,.mpga,.ogg,audio/*,video/mp4,video/webm">
          <p><strong>Drop a recording here</strong> or choose a file</p>
          <p class="muted">MP3, WAV, M4A, MP4, WEBM, OGG · up to ${maxUploadMb} MB</p>
        </label>
        <div class="file-row" id="file-row" hidden>
          <div>
            <p id="file-name"></p>
            <p class="file-meta" id="file-size"></p>
          </div>
          <button class="btn btn-ghost" id="remove-file" type="button">Remove</button>
        </div>
        <div class="file-row">
          <p class="muted">Processing starts only after you confirm.</p>
          <button class="btn btn-primary" id="process-btn" type="button" disabled>Process meeting</button>
        </div>
      </section>
    `;

    const input = document.getElementById("audio-input");
    const dropzone = document.getElementById("dropzone");
    input.addEventListener("change", () => {
      if (input.files[0]) setFile(input.files[0]);
    });
    ["dragenter", "dragover"].forEach((eventName) => {
      dropzone.addEventListener(eventName, (event) => {
        event.preventDefault();
        dropzone.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach((eventName) => {
      dropzone.addEventListener(eventName, (event) => {
        event.preventDefault();
        dropzone.classList.remove("dragover");
      });
    });
    dropzone.addEventListener("drop", (event) => {
      const file = event.dataTransfer.files[0];
      if (file) setFile(file);
    });
    document.getElementById("remove-file").addEventListener("click", clearFile);
    document.getElementById("process-btn").addEventListener("click", startUpload);
  }

  function setFile(file) {
    const error = validateFile(file);
    if (error) {
      showToast(error);
      clearFile();
      return;
    }
    selectedFile = file;
    document.getElementById("file-row").hidden = false;
    document.getElementById("file-name").textContent = file.name;
    document.getElementById("file-size").textContent = formatBytes(file.size);
    document.getElementById("process-btn").disabled = false;
  }

  function clearFile() {
    selectedFile = null;
    const input = document.getElementById("audio-input");
    if (input) input.value = "";
    const row = document.getElementById("file-row");
    if (row) row.hidden = true;
    const button = document.getElementById("process-btn");
    if (button) button.disabled = true;
  }

  function validateFile(file) {
    if (!file) return "Choose a meeting recording to upload.";
    if (!file.size) return "The selected file is empty.";
    if (file.size > maxUploadMb * 1024 * 1024) {
      return `That file is too large. Please stay under ${maxUploadMb} MB.`;
    }
    const allowed = [".mp3", ".wav", ".m4a", ".mp4", ".webm", ".mpeg", ".mpga", ".ogg"];
    const name = (file.name || "").toLowerCase();
    if (!allowed.some((ext) => name.endsWith(ext))) {
      return "Unsupported file type. Use MP3, WAV, M4A, MP4, WEBM, MPEG, or OGG.";
    }
    return null;
  }

  async function startUpload() {
    if (!selectedFile) return;
    const button = document.getElementById("process-btn");
    button.disabled = true;
    button.textContent = "Uploading…";
    const body = new FormData();
    body.append("audio", selectedFile);
    try {
      const data = await api("/api/meetings", { method: "POST", body });
      location.hash = `#/meetings/${data.meeting.id}`;
    } catch (error) {
      showToast(error.message);
      button.disabled = false;
      button.textContent = "Process meeting";
    }
  }

  async function renderMeeting(id) {
    main.innerHTML = `<p class="muted">Loading meeting…</p>`;
    try {
      const data = await api(`/api/meetings/${id}`);
      paintMeeting(data.meeting);
      if (data.meeting.status === "processing") {
        pollTimer = setInterval(() => pollMeeting(id), 900);
      }
    } catch (error) {
      main.innerHTML = `
        <section class="hero">
          <h1>Meeting not found</h1>
          <p class="lede">${escapeHtml(error.message)}</p>
          <p style="margin-top:16px"><button class="btn btn-primary" type="button" id="back-home">Back to workspace</button></p>
        </section>
      `;
      document.getElementById("back-home").addEventListener("click", () => {
        location.hash = "#/";
      });
    }
  }

  async function pollMeeting(id) {
    try {
      const data = await api(`/api/meetings/${id}`);
      paintMeeting(data.meeting);
      if (data.meeting.status !== "processing") {
        clearPoll();
        await refreshMeetings();
      }
    } catch (error) {
      clearPoll();
      showToast(error.message);
    }
  }

  function paintMeeting(meeting) {
    if (meeting.status === "processing") {
      main.innerHTML = processingMarkup(meeting);
      return;
    }
    if (meeting.status === "failed") {
      main.innerHTML = failedMarkup(meeting);
      bindMeetingActions(meeting);
      return;
    }
    main.innerHTML = resultsMarkup(meeting);
    bindMeetingActions(meeting);
    bindTranscriptSearch();
  }

  function processingMarkup(meeting) {
    const currentIndex = STAGES.findIndex(([key]) => key === meeting.stage);
    const items = STAGES.map(([key, label], index) => {
      let cls = "";
      if (index < currentIndex) cls = "done";
      if (key === meeting.stage) cls = "current";
      return `<li class="${cls}">${escapeHtml(label)}</li>`;
    }).join("");
    return `
      <section class="hero">
        <h1>${escapeHtml(meeting.title || "Processing meeting")}</h1>
        <p class="lede">MeetBrief is working through the recording. This page updates as each stage finishes.</p>
        <div class="status-row">
          <span class="badge processing">${escapeHtml(meeting.status)}</span>
          <span>${escapeHtml(meeting.original_filename || "")}</span>
        </div>
      </section>
      <section class="panel progress">
        <div class="progress-bar" aria-hidden="true"><span></span></div>
        <p class="muted" style="margin-top:12px">${escapeHtml(meeting.stage_label || "Working")}</p>
        <ol class="stage-list">${items}</ol>
      </section>
    `;
  }

  function failedMarkup(meeting) {
    return `
      <section class="hero">
        <div class="result-header">
          <div>
            <h1>${escapeHtml(meeting.title || "Meeting")}</h1>
            <div class="header-meta">
              <span class="badge failed">Failed</span>
              <span>${escapeHtml(formatDate(meeting.created_at))}</span>
              <span>${escapeHtml(meeting.original_filename || "")}</span>
            </div>
          </div>
          <button class="btn btn-ghost" data-delete="${meeting.id}" type="button">Delete</button>
        </div>
        <div class="error-banner">
          <strong>We couldn't finish this brief.</strong>
          <p>${escapeHtml(meeting.error_message || "Please try another recording.")}</p>
        </div>
      </section>
    `;
  }

  function resultsMarkup(meeting) {
    const analysis = meeting.analysis || {};
    return `
      <section class="hero">
        <div class="result-header">
          <div>
            <h1>${escapeHtml(meeting.title || "Meeting brief")}</h1>
            <div class="header-meta">
              <span class="badge completed">Ready</span>
              <span>${escapeHtml(formatDate(meeting.created_at))}</span>
              <span>${escapeHtml(meeting.original_filename || "")}</span>
            </div>
          </div>
          <div class="actions">
            <a class="btn btn-ghost" href="/api/meetings/${meeting.id}/export">Export brief</a>
            <button class="btn btn-ghost" data-delete="${meeting.id}" type="button">Delete</button>
          </div>
        </div>
      </section>

      <section class="section">
        <h2>Executive summary</h2>
        <p class="summary">${escapeHtml(analysis.executive_summary || "No summary available.")}</p>
        <div class="actions" style="margin-top:12px">
          <button class="btn btn-ghost" type="button" data-copy="summary">Copy summary</button>
        </div>
      </section>

      <section class="section">
        <h2>Key decisions</h2>
        ${listMarkup(analysis.decisions, "No explicit decisions were recorded in this transcript.")}
      </section>

      <section class="section">
        <h2>Action items</h2>
        ${actionMarkup(analysis.action_items || [])}
        <div class="actions" style="margin-top:12px">
          <button class="btn btn-ghost" type="button" data-copy="actions">Copy action items</button>
        </div>
      </section>

      <section class="section">
        <h2>Open questions</h2>
        ${listMarkup(analysis.open_questions, "No unresolved questions were identified.")}
      </section>

      <section class="section">
        <h2>Key discussion points</h2>
        ${listMarkup(analysis.key_points, "No additional discussion points were extracted.")}
      </section>

      <section class="section">
        <h2>Follow-up</h2>
        <p>${escapeHtml(analysis.follow_up || "No follow-up was specified.")}</p>
      </section>

      <section class="section">
        <h2>Transcript</h2>
        <div class="transcript">
          <div class="transcript-toolbar">
            <label class="muted" for="transcript-search">Search transcript</label>
            <input class="search-box" id="transcript-search" type="search" placeholder="Find a phrase">
            <button class="btn btn-ghost" type="button" data-copy="transcript">Copy transcript</button>
          </div>
          <div id="transcript-body">${transcriptMarkup(meeting)}</div>
        </div>
      </section>
    `;
  }

  function listMarkup(items, emptyText) {
    if (!items || !items.length) {
      return `<p class="empty-copy">${escapeHtml(emptyText)}</p>`;
    }
    return `<ul class="decision-list">${items.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>`;
  }

  function actionMarkup(items) {
    if (!items.length) {
      return `<p class="empty-copy">No concrete action items were identified.</p>`;
    }
    return `<div class="task-list">${items.map((item) => `
      <article class="task">
        <div>
          <strong>${escapeHtml(item.task)}</strong>
          ${item.evidence ? `<div><small>${escapeHtml(item.evidence)}</small></div>` : ""}
        </div>
        <div>${escapeHtml(item.owner || "Unassigned")}</div>
        <div>${escapeHtml(item.deadline || "Not specified")}</div>
        <div class="priority ${escapeHtml(item.priority || "medium")}">${escapeHtml(item.priority || "medium")}</div>
      </article>
    `).join("")}</div>`;
  }

  function transcriptMarkup(meeting) {
    const segments = meeting.transcript_segments || [];
    if (segments.length) {
      return segments.map((segment) => `
        <p class="segment">
          <span class="timestamp">${escapeHtml(formatTimestamp(segment.start))}</span>
          <span class="segment-text">${escapeHtml(segment.text || "")}</span>
        </p>
      `).join("");
    }
    return `<p class="segment-text">${escapeHtml(meeting.transcript || "")}</p>`;
  }

  function bindMeetingActions(meeting) {
    main.querySelectorAll("[data-delete]").forEach((button) => {
      button.addEventListener("click", () => askDelete(meeting.id));
    });
    main.querySelectorAll("[data-copy]").forEach((button) => {
      button.addEventListener("click", async () => {
        const kind = button.getAttribute("data-copy");
        const text = copyText(meeting, kind);
        try {
          await navigator.clipboard.writeText(text);
          showToast("Copied to clipboard");
        } catch (_error) {
          showToast("Could not copy automatically. Select the text instead.");
        }
      });
    });
  }

  function bindTranscriptSearch() {
    const input = document.getElementById("transcript-search");
    if (!input) return;
    input.addEventListener("input", () => {
      const query = input.value.trim();
      document.querySelectorAll(".segment-text").forEach((node) => {
        const original = node.dataset.original || node.textContent;
        node.dataset.original = original;
        node.innerHTML = highlight(original, query);
      });
    });
  }

  function highlight(text, query) {
    const safe = escapeHtml(text);
    if (!query) return safe;
    const pattern = new RegExp(escapeRegExp(query), "ig");
    return safe.replace(pattern, (match) => `<mark>${match}</mark>`);
  }

  function copyText(meeting, kind) {
    const analysis = meeting.analysis || {};
    if (kind === "summary") return analysis.executive_summary || "";
    if (kind === "transcript") return meeting.transcript || "";
    if (kind === "actions") {
      const items = analysis.action_items || [];
      if (!items.length) return "No action items.";
      return items.map((item) => (
        `${item.task} | Owner: ${item.owner} | Deadline: ${item.deadline} | Priority: ${item.priority}`
      )).join("\n");
    }
    return "";
  }

  function askDelete(id) {
    pendingDeleteId = id;
    modal.hidden = false;
    document.getElementById("confirm-accept").focus();
  }

  function closeModal() {
    pendingDeleteId = null;
    modal.hidden = true;
  }

  async function confirmDelete() {
    if (!pendingDeleteId) return;
    const id = pendingDeleteId;
    closeModal();
    try {
      await api(`/api/meetings/${id}`, { method: "DELETE" });
      meetings = meetings.filter((item) => item.id !== id);
      showToast("Meeting deleted");
      location.hash = "#/";
      renderHistory();
    } catch (error) {
      showToast(error.message);
    }
  }

  function openSidebar() {
    sidebar.classList.add("open");
    overlay.hidden = false;
  }

  function closeSidebar() {
    sidebar.classList.remove("open");
    overlay.hidden = true;
  }

  function clearPoll() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  async function api(url, options = {}) {
    const response = await fetch(url, options);
    const isJson = (response.headers.get("content-type") || "").includes("application/json");
    const payload = isJson ? await response.json() : await response.text();
    if (!response.ok) {
      const message = payload?.error?.message || "The request could not be completed.";
      throw new Error(message);
    }
    return payload;
  }

  function showToast(message) {
    toastEl.hidden = false;
    toastEl.textContent = message;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toastEl.hidden = true;
    }, 2800);
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function formatDate(value) {
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    });
  }

  function formatRelative(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    const delta = Date.now() - date.getTime();
    const minutes = Math.round(delta / 60000);
    if (minutes < 1) return "just now";
    if (minutes < 60) return `${minutes}m ago`;
    const hours = Math.round(minutes / 60);
    if (hours < 24) return `${hours}h ago`;
    const days = Math.round(hours / 24);
    return `${days}d ago`;
  }

  function formatTimestamp(seconds) {
    if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) return "";
    const total = Math.max(0, Math.floor(Number(seconds)));
    const mins = String(Math.floor(total / 60)).padStart(2, "0");
    const secs = String(total % 60).padStart(2, "0");
    return `${mins}:${secs}`;
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function escapeRegExp(value) {
    return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }
})();
