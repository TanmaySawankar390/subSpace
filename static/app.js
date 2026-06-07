(() => {
  "use strict";

  const SEND_MODE_KEY = "sendMode";
  const MODE_HINTS = {
    preview: "Review and edit emails, then send selected contacts.",
    direct: "Send to all resolved contacts automatically after pipeline completes.",
  };

  const state = {
    drafts: [],
    senderEmail: "",
    eventSource: null,
    sendCompleted: false,
    sendMode: localStorage.getItem(SEND_MODE_KEY) || "preview",
    findings: { companies: [], contacts: [], resolved: [], unresolved: [] },
  };

  const el = (id) => document.getElementById(id);

  function escapeHtml(value) {
    const node = document.createElement("div");
    node.textContent = value || "";
    return node.innerHTML;
  }

  function escapeAttr(value) {
    return (value || "")
      .replace(/&/g, "&amp;")
      .replace(/"/g, "&quot;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function normalizeLinkedin(url) {
    return (url || "").replace(/\/$/, "").toLowerCase();
  }

  function emailByLinkedin() {
    const map = {};
    state.findings.resolved.forEach((contact) => {
      const key = normalizeLinkedin(contact.linkedin_url);
      if (key && contact.email) map[key] = contact.email;
    });
    return map;
  }

  function showError(message) {
    const box = el("global-error");
    if (!message) {
      box.textContent = "";
      box.classList.remove("visible");
      return;
    }
    box.textContent = message;
    box.classList.add("visible");
  }

  function setSendMode(mode) {
    if (mode !== "preview" && mode !== "direct") mode = "preview";
    state.sendMode = mode;
    localStorage.setItem(SEND_MODE_KEY, mode);

    document.querySelectorAll(".mode-btn[data-mode]").forEach((btn) => {
      const active = btn.dataset.mode === mode;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });

    el("mode-hint").textContent = MODE_HINTS[mode];
    updateSendUi();
  }

  function updateSendUi() {
    const confirm = el("confirm-section");
    const sendBtn = el("send-btn");
    const direct = state.sendMode === "direct";

    confirm.classList.toggle("visible", !direct && state.drafts.length > 0 && !state.sendCompleted);
    document.querySelectorAll(".email-card").forEach((card) => {
      card.classList.toggle("direct-mode", direct);
    });

    if (!direct) {
      sendBtn.textContent = state.sendCompleted ? "Sent" : "Send Selected Emails";
    }
  }

  function syncDraft(index) {
    const draft = state.drafts[index];
    if (!draft) return;

    const subject = el(`subject-${index}`);
    const body = el(`preview-${index}`);
    if (subject) draft.subject = subject.value.trim();
    if (body) {
      draft.body_html = body.innerHTML.trim();
      draft.body_text = body.innerText.trim();
    }
  }

  function syncAllDrafts() {
    state.drafts.forEach((_, index) => syncDraft(index));
  }

  function updateConfirmCount() {
    const checked = document.querySelectorAll(".email-checkbox:checked").length;
    el("confirm-count").textContent = String(checked);
    el("preview-count").textContent = String(state.drafts.length);
  }

  function renderSummary() {
    const { companies, contacts, resolved, unresolved } = state.findings;
    el("findings-summary").innerHTML = `
      <div class="summary-chip"><strong>${companies.length}</strong> companies</div>
      <div class="summary-chip"><strong>${contacts.length}</strong> contacts found</div>
      <div class="summary-chip"><strong>${resolved.length}</strong> emails resolved</div>
      <div class="summary-chip"><strong>${unresolved.length}</strong> no email</div>
      <div class="summary-chip"><strong>${state.drafts.length}</strong> drafts ready</div>
    `;
  }

  function renderCompanies() {
    el("companies-count").textContent = String(state.findings.companies.length);
    const container = el("companies-list");

    if (!state.findings.companies.length) {
      container.innerHTML = '<p class="empty-note">No companies yet.</p>';
      return;
    }

    container.innerHTML = `
      <table class="findings-table">
        <thead><tr>
          <th>Company</th><th>Domain</th><th>Industry</th><th>Size</th><th>Type</th>
        </tr></thead>
        <tbody>
          ${state.findings.companies.map((company) => `
            <tr>
              <td>${escapeHtml(company.name || "-")}</td>
              <td class="mono">${escapeHtml(company.domain)}</td>
              <td>${escapeHtml(company.industry || "-")}</td>
              <td>${escapeHtml(company.employee_count || "-")}</td>
              <td>${company.is_seed
                ? '<span class="tag tag-seed">Searched</span>'
                : '<span class="tag tag-lookalike">Lookalike</span>'}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;
  }

  function renderContacts() {
    el("contacts-count").textContent = String(state.findings.contacts.length);
    const container = el("contacts-list");
    const resolvedEmails = emailByLinkedin();

    if (!state.findings.contacts.length) {
      container.innerHTML = '<p class="empty-note">No contacts yet.</p>';
      return;
    }

    container.innerHTML = `
      <table class="findings-table">
        <thead><tr>
          <th>Name</th><th>Title</th><th>Company</th><th>LinkedIn</th><th>Email</th>
        </tr></thead>
        <tbody>
          ${state.findings.contacts.map((contact) => {
            const company = contact.company || {};
            const email = contact.email || resolvedEmails[normalizeLinkedin(contact.linkedin_url)];
            return `
              <tr>
                <td>${escapeHtml(contact.full_name)}${company.is_seed ? '<span class="tag tag-seed">Searched</span>' : ""}</td>
                <td>${escapeHtml(contact.title || "-")}</td>
                <td>${escapeHtml(company.name || company.domain || "-")}</td>
                <td class="mono"><a class="findings-link" href="${escapeHtml(contact.linkedin_url)}" target="_blank" rel="noopener">${escapeHtml(contact.linkedin_url)}</a></td>
                <td class="mono">${email
                  ? `<span class="tag tag-email-ok">${escapeHtml(email)}</span>`
                  : '<span class="tag tag-email-no">Not found</span>'}</td>
              </tr>
            `;
          }).join("")}
        </tbody>
      </table>
    `;
  }

  function renderFindings() {
    renderSummary();
    renderCompanies();
    renderContacts();
    el("findings-section").classList.add("visible");
  }

  function initials(name) {
    const parts = (name || "").trim().split(/\s+/);
    if (parts.length >= 2) return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
    return (name || "?").slice(0, 2).toUpperCase();
  }

  function renderDrafts(drafts) {
    state.drafts = drafts.map((draft) => ({ ...draft }));
    const container = el("email-cards");
    container.innerHTML = "";

    state.drafts.forEach((draft, index) => {
      const card = document.createElement("article");
      card.className = `email-card${state.sendMode === "direct" ? " direct-mode" : ""}`;
      card.dataset.index = String(index);
      card.innerHTML = `
        <div class="email-card-header">
          <div class="email-checkbox-wrap">
            <input type="checkbox" class="email-checkbox" checked data-index="${index}" />
          </div>
          <div class="avatar">${initials(draft.contact_name)}</div>
          <div class="email-meta">
            <div class="email-name">${escapeHtml(draft.contact_name)}</div>
            <div class="email-title">${escapeHtml(draft.contact_title)}</div>
            <div class="email-company">${escapeHtml(draft.company_name)}</div>
            <div class="email-address">${escapeHtml(draft.contact_email)}</div>
            <div class="email-subject">
              <label class="email-subject-label" for="subject-${index}">Subject</label>
              <input type="text" class="email-subject-input" id="subject-${index}" data-index="${index}" value="${escapeAttr(draft.subject)}" />
            </div>
            <label class="email-body-label" for="preview-${index}">Email body</label>
            <div class="email-body-editor" id="preview-${index}" contenteditable="true" data-index="${index}"></div>
          </div>
        </div>
      `;
      container.appendChild(card);
      el(`preview-${index}`).innerHTML = draft.body_html || "";
    });

    el("findings-section").classList.add("visible");
    updateConfirmCount();
    updateSendUi();
  }

  function resetUi() {
    if (state.eventSource) {
      state.eventSource.close();
      state.eventSource = null;
    }

    state.drafts = [];
    state.sendCompleted = false;
    state.findings = { companies: [], contacts: [], resolved: [], unresolved: [] };

    showError("");
    el("findings-section").classList.remove("visible");
    el("confirm-section").classList.remove("visible");
    el("send-results").classList.remove("visible");
    el("email-cards").innerHTML = "";
    el("companies-list").innerHTML = "";
    el("contacts-list").innerHTML = "";
    el("findings-summary").innerHTML = "";
    el("failed-list").innerHTML = "";

    for (let stage = 1; stage <= 4; stage += 1) {
      el(`stage-${stage}`).className = "stage-card";
      const status = el(`status-${stage}`);
      status.className = "stage-status idle";
      status.innerHTML = '<span class="icon">○</span> Waiting';
    }

    const sendBtn = el("send-btn");
    sendBtn.disabled = false;
    sendBtn.textContent = "Send Selected Emails";
  }

  function setStageRunning(stage, label, tool) {
    el(`stage-${stage}`).className = "stage-card running";
    el(`status-${stage}`).className = "stage-status running";
    el(`status-${stage}`).innerHTML = '<span class="spinner"></span> <span class="dots">Running</span>';
    if (tool) el(`stage-${stage}`).querySelector(".stage-tool").textContent = tool;
    if (label) el(`stage-${stage}`).querySelector(".stage-label").textContent = label;
  }

  function setStageDone(stage, label, count) {
    const units = { 1: "companies", 3: "emails", 4: "drafts" };
    el(`stage-${stage}`).className = "stage-card done";
    const status = el(`status-${stage}`);
    status.className = "stage-status done";
    status.innerHTML = `<span class="icon">✓</span> ${count} ${units[stage] || "contacts"} found`;
    if (label) el(`stage-${stage}`).querySelector(".stage-label").textContent = label;
  }

  function setStageError(stage, message) {
    el(`stage-${stage}`).className = "stage-card error";
    const status = el(`status-${stage}`);
    status.className = "stage-status error";
    status.innerHTML = `<span class="icon">✗</span> ${message}`;
  }

  function runPipeline() {
    const domain = el("domain-input").value.trim();
    if (!domain) {
      showError("Please enter a company domain.");
      return;
    }

    resetUi();
    el("run-btn").disabled = true;
    state.eventSource = new EventSource(`/api/run-pipeline?domain=${encodeURIComponent(domain)}`);

    state.eventSource.addEventListener("stage_start", (event) => {
      const { stage, label, tool } = JSON.parse(event.data);
      setStageRunning(stage, label, tool);
    });

    state.eventSource.addEventListener("stage_done", (event) => {
      const { stage, label, count, data } = JSON.parse(event.data);
      setStageDone(stage, label, count);
      if (!data) return;

      if (stage === 1) state.findings.companies = data;
      if (stage === 2) state.findings.contacts = data;
      if (stage === 3) {
        state.findings.resolved = data;
        const resolved = new Set(data.map((c) => normalizeLinkedin(c.linkedin_url)));
        state.findings.unresolved = state.findings.contacts.filter(
          (c) => !resolved.has(normalizeLinkedin(c.linkedin_url))
        );
      }
      renderFindings();
    });

    state.eventSource.addEventListener("pipeline_complete", (event) => {
      const payload = JSON.parse(event.data);
      state.findings.companies = payload.companies || state.findings.companies;
      state.findings.contacts = payload.contacts || state.findings.contacts;
      state.findings.resolved = payload.resolved || state.findings.resolved;
      state.findings.unresolved = payload.unresolved || state.findings.unresolved;

      state.eventSource.close();
      state.eventSource = null;
      el("run-btn").disabled = false;

      renderFindings();
      renderDrafts(payload.drafts || []);
      state.senderEmail = payload.sender_email || "";
      el("from-badge").textContent = `from ${state.senderEmail || "you@yourdomain.com"}`;

      if (state.sendMode === "direct" && (payload.drafts || []).length > 0) {
        sendEmails({ auto: true });
      }
    });

    state.eventSource.addEventListener("pipeline_error", (event) => {
      const { message } = JSON.parse(event.data);
      state.eventSource.close();
      state.eventSource = null;
      el("run-btn").disabled = false;
      showError(message);

      for (let stage = 1; stage <= 4; stage += 1) {
        if (el(`stage-${stage}`).classList.contains("running")) {
          setStageError(stage, "Failed");
        }
      }
    });

    state.eventSource.onerror = () => {
      if (state.eventSource && state.eventSource.readyState === EventSource.CLOSED) return;
      if (state.eventSource) {
        state.eventSource.close();
        state.eventSource = null;
      }
      el("run-btn").disabled = false;
      if (!el("confirm-section").classList.contains("visible")) {
        showError("Connection lost. Please try again.");
      }
    };
  }

  async function sendEmails(options = {}) {
    if (state.sendCompleted) return;

    syncAllDrafts();
    const autoSend = options.auto === true || state.sendMode === "direct";
    const draftsToSend = autoSend
      ? [...state.drafts]
      : [...document.querySelectorAll(".email-checkbox:checked")]
          .map((node) => parseInt(node.dataset.index, 10))
          .map((index) => state.drafts[index]);

    if (!draftsToSend.length) {
      showError("No emails selected. Check at least one contact.");
      return;
    }

    const sendBtn = el("send-btn");
    if (!autoSend) {
      sendBtn.disabled = true;
      sendBtn.innerHTML = '<span class="spinner"></span> Sending...';
    } else {
      showError("");
      const status = el("status-4");
      status.className = "stage-status running";
      status.innerHTML = '<span class="spinner"></span> Sending emails...';
    }

    try {
      const response = await fetch("/api/send-emails", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ drafts: draftsToSend }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || data.message || "Send failed");

      state.sendCompleted = true;
      el("result-sent").textContent = `${data.sent_count} email${data.sent_count === 1 ? "" : "s"} sent`;
      el("result-failed").textContent = data.failed_count > 0 ? `${data.failed_count} failed` : "";
      el("failed-list").innerHTML = (data.failed || [])
        .map((item) => `<li>${escapeHtml(item.email)}: ${escapeHtml(item.error || "Unknown error")}</li>`)
        .join("");

      el("send-results").classList.add("visible");
      el("confirm-section").classList.remove("visible");

      if (autoSend) {
        const status = el("status-4");
        status.className = "stage-status done";
        status.innerHTML = `<span class="icon">✓</span> ${data.sent_count} email${data.sent_count === 1 ? "" : "s"} sent`;
      } else {
        sendBtn.textContent = "Sent";
      }
    } catch (error) {
      showError(`Send failed: ${error.message}`);
      if (!autoSend) {
        sendBtn.disabled = false;
        sendBtn.textContent = "Send Selected Emails";
      } else {
        setStageError(4, "Send failed");
      }
    }
  }

  function bindEvents() {
    el("run-btn").addEventListener("click", runPipeline);
    el("send-btn").addEventListener("click", () => sendEmails());
    el("domain-input").addEventListener("keydown", (event) => {
      if (event.key === "Enter") runPipeline();
    });

    document.querySelectorAll(".mode-btn[data-mode]").forEach((btn) => {
      btn.addEventListener("click", () => setSendMode(btn.dataset.mode));
    });

    el("email-cards").addEventListener("change", (event) => {
      const checkbox = event.target.closest(".email-checkbox");
      if (!checkbox) return;
      const card = checkbox.closest(".email-card");
      card.classList.toggle("deselected", !checkbox.checked);
      updateConfirmCount();
    });

    el("email-cards").addEventListener("input", (event) => {
      const field = event.target.closest("[data-index]");
      if (!field) return;
      syncDraft(parseInt(field.dataset.index, 10));
    });
  }

  bindEvents();
  setSendMode(state.sendMode);
})();
