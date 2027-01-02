/**
 * Review History panel for the Reviewer chat.
 *
 * Provides:
 * - Search input (filters by task id, title, or body)
 * - Scrollable list of reviewed tasks
 * - Link Validator card (shows unresolved or slow links)
 *
 * Mounted in the Reviewer chat pane at 375px width.
 */

class ReviewHistoryPanel {
  constructor() {
    this.container = null;
    this.searchInput = null;
    this.historyList = null;
    this.findingsList = null;
    this.currentQuery = "";
  }

  mount(parentElement) {
    this.container = document.createElement("div");
    this.container.className = "review-history-panel";
    this.container.style.cssText =
      "display: flex; flex-direction: column; height: 100%; gap: 12px;";

    // Search input
    this.searchInput = document.createElement("input");
    this.searchInput.type = "search";
    this.searchInput.placeholder = "Search review history...";
    this.searchInput.className = "review-history-search";
    this.searchInput.style.cssText =
      "padding: 8px; border: 1px solid #ccc; border-radius: 4px; font-size: 14px;";
    this.searchInput.addEventListener("input", (e) => {
      this.currentQuery = e.target.value;
      this.loadHistory(e.target.value);
    });

    // Scrollable history list
    this.historyList = document.createElement("div");
    this.historyList.className = "review-history-list";
    this.historyList.style.cssText =
      "flex: 1; overflow-y: auto; border: 1px solid #eee; border-radius: 4px; padding: 8px;";

    // Link Validator card
    const validatorCard = document.createElement("div");
    validatorCard.className = "link-validator-card";
    validatorCard.style.cssText =
      "border: 1px solid #f0ad4e; border-radius: 4px; padding: 12px; background: #fffbe6;";

    const validatorTitle = document.createElement("h3");
    validatorTitle.textContent = "Link Validator";
    validatorTitle.style.cssText = "margin: 0 0 8px 0; font-size: 14px;";

    const validatorButton = document.createElement("button");
    validatorButton.textContent = "Validate Now";
    validatorButton.style.cssText =
      "padding: 6px 12px; background: #f0ad4e; color: white; border: none; border-radius: 4px; cursor: pointer; margin-bottom: 8px;";
    validatorButton.addEventListener("click", () => this.validateLinks());

    this.findingsList = document.createElement("div");
    this.findingsList.className = "link-findings-list";
    this.findingsList.style.cssText =
      "max-height: 200px; overflow-y: auto; font-size: 12px;";

    validatorCard.appendChild(validatorTitle);
    validatorCard.appendChild(validatorButton);
    validatorCard.appendChild(this.findingsList);

    this.container.appendChild(this.searchInput);
    this.container.appendChild(this.historyList);
    this.container.appendChild(validatorCard);
    parentElement.appendChild(this.container);

    // Load initial data
    this.loadHistory("");
    this.loadFindings();
  }

  async loadHistory(query) {
    try {
      const response = await fetch(
        `/api/review-history/search?q=${encodeURIComponent(query)}`
      );
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const results = await response.json();
      this.renderHistoryList(results);
    } catch (error) {
      console.error("Failed to load review history:", error);
      this.historyList.innerHTML = `<div style="color: red;">Error: ${error.message}</div>`;
    }
  }

  renderHistoryList(results) {
    this.historyList.innerHTML = "";
    if (results.length === 0) {
      this.historyList.innerHTML =
        '<div style="color: #999; text-align: center; padding: 20px;">No results</div>';
      return;
    }

    results.forEach((item) => {
      const row = document.createElement("div");
      row.className = "review-history-row";
      row.style.cssText =
        "padding: 8px; border-bottom: 1px solid #eee; cursor: pointer;";
      row.innerHTML = `
        <div style="font-weight: bold; font-size: 14px;">${this.escapeHtml(
          item.taskId
        )}</div>
        <div style="font-size: 12px; color: #666;">${this.escapeHtml(
          item.title
        )}</div>
      `;
      row.addEventListener("click", () => this.openTask(item.taskId));
      this.historyList.appendChild(row);
    });
  }

  async loadFindings() {
    try {
      const response = await fetch("/api/review-history/findings");
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const findings = await response.json();
      this.renderFindings(findings);
    } catch (error) {
      console.error("Failed to load findings:", error);
      this.findingsList.innerHTML = `<div style="color: red;">Error: ${error.message}</div>`;
    }
  }

  renderFindings(findings) {
    this.findingsList.innerHTML = "";
    if (findings.length === 0) {
      this.findingsList.innerHTML =
        '<div style="color: #666; text-align: center; padding: 8px;">No findings</div>';
      return;
    }

    findings.forEach((finding) => {
      const item = document.createElement("div");
      item.style.cssText =
        "padding: 4px 0; border-bottom: 1px solid #f0ad4e33;";
      item.innerHTML = `
        <span style="color: ${
          finding.type === "unresolved" ? "red" : "orange"
        }; font-weight: bold;">${finding.type}</span>
        <span style="margin-left: 8px;">${this.escapeHtml(
          finding.message
        )}</span>
      `;
      this.findingsList.appendChild(item);
    });
  }

  async validateLinks() {
    try {
      const response = await fetch("/api/review-history/index", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ taskId: "_validate", title: "", summary: "" }),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      await this.loadFindings();
    } catch (error) {
      console.error("Validation failed:", error);
      this.findingsList.innerHTML = `<div style="color: red;">Validation error: ${error.message}</div>`;
    }
  }

  async openTask(taskId) {
    try {
      const response = await fetch(`/api/review-history/page/${taskId}`);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      // Open in new tab or show in chat
      window.open(`/review-history/${taskId}`, "_blank");
    } catch (error) {
      console.error("Failed to open task:", error);
    }
  }

  escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
  }
}

// Export for use in chat.js
if (typeof module !== "undefined" && module.exports) {
  module.exports = { ReviewHistoryPanel };
}
