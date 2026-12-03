    function setStatus(message, label, stateClass) {
      statusEl.textContent = message;
      statusPill.textContent = label;
      statusPill.className = "status-pill";
      if (stateClass) statusPill.classList.add(stateClass);
      statusBar.classList.add("is-visible");
      window.clearTimeout(statusTimer);
      statusRemaining = stateClass === "is-error" ? 7000 : 3600;
      scheduleStatusHide();
    }

    function scheduleStatusHide() {
      window.clearTimeout(statusTimer);
      if (statusPaused) return;
      statusHideDeadline = Date.now() + statusRemaining;
      statusTimer = window.setTimeout(() => statusBar.classList.remove("is-visible"), statusRemaining);
    }

    function pauseStatusHide() {
      if (statusPaused) return;
      statusPaused = true;
      statusRemaining = Math.max(0, statusHideDeadline - Date.now());
      window.clearTimeout(statusTimer);
    }

    function resumeStatusHide() {
      if (!statusPaused) return;
      statusPaused = false;
      scheduleStatusHide();
    }

    function refreshStatusPause() {
      if (statusHovering || statusFocused) pauseStatusHide();
      else resumeStatusHide();
    }
