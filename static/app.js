(() => {
  const state = {
    stories: [],
    scenarios: [],
    scripts: [],
    defaultAiInstructions: "",
    llmReady: false,
    llmMaxContext: null,
    llmMaxContextSource: null,
    llmThinkingMode: "none",
    llmThinkingLevels: ["off", "low", "medium", "high", "xhigh"],
    currentStory: null,
    mode: "do",
    isGenerating: false,
    isMutating: false,
    userStoppedGeneration: false,
    pendingStopPromise: null,
    abortController: null,
    editingSegmentId: null,
    inlineEditRange: null,
    activeToolbarSegmentId: null,
    editingScenarioId: null,
    editingScenarioChoices: [],
    editingScenarioCards: [],
    editingScenarioBuiltinScript: { enabled: true, library: "", input: "", context: "", output: "" },
    editingScenarioAttachedScripts: [],
    editingScenarioScriptsOverridden: false,
    playSetup: null,
    chatSetup: null,
    previewScenario: null,
    scriptEditor: null,
    activeView: "home",
    homeTab: "adventures",
    homeSearch: "",
    homeSort: "newest",
    homeTagFilters: [],
    scenariosGridDirty: false,
    chronicleData: null,
    chronicleUpdating: false,
    chronicleError: "",
    chronicleTab: "clock",
    chronicleWatchToken: 0,
    chronicleEditingObId: null,
  };

  const els = {
    storyTitle: document.getElementById("story-title"),
    homeBrand: document.getElementById("home-brand"),
    btnHome: document.getElementById("btn-home"),
    llmPill: document.getElementById("llm-pill"),
    communityStatusPill: document.getElementById("community-status-pill"),
    playToolbar: document.getElementById("play-toolbar"),
    btnChronicle: document.getElementById("btn-chronicle"),
    chroniclePillLabel: document.getElementById("chronicle-pill-label"),
    drawerChronicle: document.getElementById("drawer-chronicle"),
    btnCloseChronicle: document.getElementById("btn-close-chronicle"),
    btnChronicleRefresh: document.getElementById("btn-chronicle-refresh"),
    chronicleStatusBar: document.getElementById("chronicle-status-bar"),
    chronicleTabs: Array.from(document.querySelectorAll("[data-chronicle-tab]")),
    chroniclePaneClock: document.getElementById("chronicle-pane-clock"),
    chroniclePaneNpcs: document.getElementById("chronicle-pane-npcs"),
    chroniclePaneWorld: document.getElementById("chronicle-pane-world"),
    chroniclePaneCards: document.getElementById("chronicle-pane-cards"),
    btnEndpoint: document.getElementById("btn-endpoint"),
    endpointBtnLabel: document.getElementById("endpoint-btn-label"),

    endpointModal: document.getElementById("endpoint-modal"),
    btnCloseEndpoint: document.getElementById("btn-close-endpoint"),
    btnCancelEndpoint: document.getElementById("btn-cancel-endpoint"),
    btnSaveEndpoint: document.getElementById("btn-save-endpoint"),
    epUrlInput: document.getElementById("ep-url-input"),
    epKeyInput: document.getElementById("ep-key-input"),
    btnEpClearKey: document.getElementById("btn-ep-clear-key"),
    epModelInput: document.getElementById("ep-model-input"),
    epModelStatic: document.getElementById("ep-model-static"),
    btnEpRefreshModels: document.getElementById("btn-ep-refresh-models"),
    epModelSelect: document.getElementById("ep-model-select"),
    epModelInfo: document.getElementById("ep-model-info"),
    epInfoStatus: document.getElementById("ep-info-status"),
    epInfoContext: document.getElementById("ep-info-context"),
    epInfoThinking: document.getElementById("ep-info-thinking"),
    epStatusMsg: document.getElementById("ep-status-msg"),

    homeView: document.getElementById("home-view"),
    stageView: document.getElementById("stage-view"),
    homeTabs: Array.from(document.querySelectorAll(".home-tab")),
    homePaneAdventures: document.getElementById("home-pane-adventures"),
    homePaneScenarios: document.getElementById("home-pane-scenarios"),
    homeAdventuresGrid: document.getElementById("home-adventures-grid"),
    homeScenariosGrid: document.getElementById("home-scenarios-grid"),
    homeSortSelect: document.getElementById("home-sort-select"),
    homeTagFilterWrap: document.getElementById("home-tag-filter-wrap"),
    btnHomeTagFilter: document.getElementById("btn-home-tag-filter"),
    homeTagPopover: document.getElementById("home-tag-popover"),
    btnHomeTagClear: document.getElementById("btn-home-tag-clear"),
    homeTagPopoverList: document.getElementById("home-tag-popover-list"),
    homeActiveTags: document.getElementById("home-active-tags"),
    homeSearchInput: document.getElementById("home-search-input"),
    btnHomeSearchClear: document.getElementById("btn-home-search-clear"),
    btnHomeCreateScenario: document.getElementById("btn-home-create-scenario"),
    btnHomeImportScenario: document.getElementById("btn-home-import-scenario"),

    scenarioModal: document.getElementById("scenario-modal"),
    btnCloseScenarios: document.getElementById("btn-close-scenarios"),
    scenarioFormHeading: document.getElementById("scenario-modal-title"),
    scenarioNameInput: document.getElementById("scenario-name-input"),
    scenarioDescriptionInput: document.getElementById("scenario-description-input"),
    scenarioTagsInput: document.getElementById("scenario-tags-input"),
    btnAutoTagScenario: document.getElementById("btn-auto-tag-scenario"),
    scenarioTypeSelect: document.getElementById("scenario-type-select"),
    scenarioOpeningWrap: document.getElementById("scenario-opening-wrap"),
    scenarioOpeningInput: document.getElementById("scenario-opening-input"),
    scenarioOpeningCount: document.getElementById("scenario-opening-count"),
    scenarioChoicesWrap: document.getElementById("scenario-choices-wrap"),
    scenarioChoicesList: document.getElementById("scenario-choices-list"),
    btnAddScenarioChoice: document.getElementById("btn-add-scenario-choice"),
    scenarioCcNote: document.getElementById("scenario-cc-note"),
    scenarioAiInstructions: document.getElementById("scenario-ai-instructions"),
    btnInsertDefaultScenarioInstructions: document.getElementById("btn-insert-default-scenario-instructions"),
    scenarioStorySummary: document.getElementById("scenario-story-summary"),
    scenarioPlotEssentials: document.getElementById("scenario-plot-essentials"),
    scenarioAuthorsNote: document.getElementById("scenario-authors-note"),
    scenarioThirdPerson: document.getElementById("scenario-third-person"),
    scenarioThirdPersonFields: document.getElementById("scenario-third-person-fields"),
    scenarioCharacterName: document.getElementById("scenario-character-name"),
    btnAddScenarioCard: document.getElementById("btn-add-scenario-card"),
    scenarioCardsList: document.getElementById("scenario-cards-list"),
    scenarioScriptStatus: document.getElementById("scenario-script-status"),
    scenarioScriptsBadge: document.getElementById("scenario-scripts-badge"),
    scenarioScriptWarning: document.getElementById("scenario-script-warning"),
    btnRedetectScenarioScripts: document.getElementById("btn-redetect-scenario-scripts"),
    btnClearScenarioScripts: document.getElementById("btn-clear-scenario-scripts"),
    btnEditScenarioScript: document.getElementById("btn-edit-scenario-script"),
    scenarioAttachScriptSelect: document.getElementById("scenario-attach-script-select"),
    btnAttachScenarioScript: document.getElementById("btn-attach-scenario-script"),
    scenarioAttachedScriptsList: document.getElementById("scenario-attached-scripts-list"),
    scenarioFormError: document.getElementById("scenario-form-error"),
    btnCancelEditScenario: document.getElementById("btn-cancel-edit-scenario"),
    btnSaveScenario: document.getElementById("btn-save-scenario"),
    btnSavePlayScenario: document.getElementById("btn-save-play-scenario"),

    btnSettings: document.getElementById("btn-settings"),
    btnCloseSettings: document.getElementById("btn-close-settings"),
    drawerSettings: document.getElementById("drawer-settings"),
    settingsMainTabs: Array.from(document.querySelectorAll("[data-settings-tab]")),
    settingsPaneAdventure: document.getElementById("settings-pane-adventure"),
    settingsPaneAi: document.getElementById("settings-pane-ai"),
    drawerTabs: Array.from(document.querySelectorAll("[data-drawer-tab]")),
    tabPanePlot: document.getElementById("tab-pane-plot"),
    tabPaneCards: document.getElementById("tab-pane-cards"),
    tabPaneScripts: document.getElementById("tab-pane-scripts"),
    tabPaneDetails: document.getElementById("tab-pane-details"),
    storyDetailsTitle: document.getElementById("story-details-title"),
    storyDetailsDesc: document.getElementById("story-details-desc"),
    storyDetailsTags: document.getElementById("story-details-tags"),
    btnDownloadAdventure: document.getElementById("btn-download-adventure"),
    storyBuiltinStatus: document.getElementById("story-builtin-status"),
    storyBuiltinEnabled: document.getElementById("story-builtin-enabled"),
    btnEditStoryBuiltinScript: document.getElementById("btn-edit-story-builtin-script"),
    storyAttachScriptSelect: document.getElementById("story-attach-script-select"),
    btnAttachStoryScript: document.getElementById("btn-attach-story-script"),
    btnNewReusableScript: document.getElementById("btn-new-reusable-script"),
    btnInstallInnerSelf: document.getElementById("btn-install-inner-self"),
    btnInstallAutoCards: document.getElementById("btn-install-auto-cards"),
    storyAttachedScriptsList: document.getElementById("story-attached-scripts-list"),
    storyScriptLogs: document.getElementById("story-script-logs"),
    btnClearStoryLogs: document.getElementById("btn-clear-story-logs"),
    storyCardsSearch: document.getElementById("story-cards-search"),
    storyCardsTypeFilter: document.getElementById("story-cards-type-filter"),
    btnAddStoryCard: document.getElementById("btn-add-story-card"),
    btnImportCards: document.getElementById("btn-import-cards"),
    btnExportCards: document.getElementById("btn-export-cards"),
    importCardsFileInput: document.getElementById("import-cards-file-input"),
    storyCardsList: document.getElementById("story-cards-list"),
    storyAiInstructions: document.getElementById("story-ai-instructions"),
    btnInsertDefaultStoryInstructions: document.getElementById("btn-insert-default-story-instructions"),
    storySummaryInput: document.getElementById("story-summary-input"),
    btnAutoSummarize: document.getElementById("btn-auto-summarize"),
    plotEssentialsInput: document.getElementById("plot-essentials-input"),
    authorsNoteInput: document.getElementById("authors-note-input"),
    storyThirdPerson: document.getElementById("story-third-person"),
    storyThirdPersonFields: document.getElementById("story-third-person-fields"),
    storyCharacterName: document.getElementById("story-character-name"),
    storyThirdPersonStatus: document.getElementById("story-third-person-status"),
    settingTemp: document.getElementById("setting-temp"),
    settingMaxTokens: document.getElementById("setting-max-tokens"),
    settingTopP: document.getElementById("setting-top-p"),
    settingTopK: document.getElementById("setting-top-k"),
    settingRepeatPenalty: document.getElementById("setting-repeat-penalty"),
    settingPresencePenalty: document.getElementById("setting-presence-penalty"),
    settingFrequencyPenalty: document.getElementById("setting-frequency-penalty"),
    settingContextLengthSlider: document.getElementById("setting-context-length-slider"),
    settingContextLength: document.getElementById("setting-context-length"),
    settingContextMaxLabel: document.getElementById("setting-context-max-label"),
    settingAutoSummarize: document.getElementById("setting-auto-summarize"),
    settingMemoryBank: document.getElementById("setting-memory-bank"),
    settingSceneArchive: document.getElementById("setting-scene-archive"),
    settingRagMode: document.getElementById("setting-rag-mode"),
    settingRagBackendStatus: document.getElementById("setting-rag-backend-status"),
    btnSettingRagMigrate: document.getElementById("btn-setting-rag-migrate"),
    settingRawOutput: document.getElementById("setting-raw-output"),
    settingFollowLatest: document.getElementById("setting-follow-latest"),
    settingThinkingToggleRow: document.getElementById("setting-thinking-toggle-row"),
    settingThinking: document.getElementById("setting-thinking"),
    settingEffortControl: document.getElementById("setting-effort-control"),
    settingReasoningEffort: document.getElementById("setting-reasoning-effort"),
    settingEffortBadge: document.getElementById("setting-effort-badge"),
    settingEffortFill: document.getElementById("setting-effort-fill"),
    settingEffortDesc: document.getElementById("setting-effort-desc"),
    effortStopsContainer: document.querySelector("#setting-effort-control .effort-stops"),
    effortStops: Array.from(document.querySelectorAll(".effort-stop")),
    settingThinkingLimitControl: document.getElementById("setting-thinking-limit-control"),
    settingThinkingLimitSlider: document.getElementById("setting-thinking-limit-slider"),
    settingThinkingLimit: document.getElementById("setting-thinking-limit"),
    settingThinkingLimitLabel: document.getElementById("setting-thinking-limit-label"),
    settingsSaveStatus: document.getElementById("settings-save-status"),

    btnContext: document.getElementById("btn-context"),
    btnContextNext: document.getElementById("btn-context-next"),
    btnContextLast: document.getElementById("btn-context-last"),
    contextModal: document.getElementById("context-modal"),
    btnCloseContext: document.getElementById("btn-close-context"),
    contextTotalSummary: document.getElementById("context-total-summary"),
    contextSectionsList: document.getElementById("context-sections-list"),

    scenarioPreviewModal: document.getElementById("scenario-preview-modal"),
    scenarioPreviewTitle: document.getElementById("scenario-preview-title"),
    scenarioPreviewType: document.getElementById("scenario-preview-type"),
    scenarioPreviewTags: document.getElementById("scenario-preview-tags"),
    scenarioPreviewDesc: document.getElementById("scenario-preview-desc"),
    scenarioPreviewOpening: document.getElementById("scenario-preview-opening"),
    btnCloseScenarioPreview: document.getElementById("btn-close-scenario-preview"),
    btnScenarioPreviewClose: document.getElementById("btn-scenario-preview-close"),
    btnScenarioPreviewEdit: document.getElementById("btn-scenario-preview-edit"),
    btnScenarioPreviewPlay: document.getElementById("btn-scenario-preview-play"),

    playSetupModal: document.getElementById("play-setup-modal"),
    playSetupTitle: document.getElementById("play-setup-title"),
    playSetupSubtitle: document.getElementById("play-setup-subtitle"),
    playSetupBody: document.getElementById("play-setup-body"),
    btnSetupInnerSelf: document.getElementById("btn-setup-inner-self"),
    btnSetupAutoCards: document.getElementById("btn-setup-auto-cards"),
    btnClosePlaySetup: document.getElementById("btn-close-play-setup"),
    btnCancelPlaySetup: document.getElementById("btn-cancel-play-setup"),
    btnBackPlaySetup: document.getElementById("btn-back-play-setup"),
    btnNextPlaySetup: document.getElementById("btn-next-play-setup"),
    btnConfirmPlaySetup: document.getElementById("btn-confirm-play-setup"),

    storyFeed: document.getElementById("story-feed"),
    scriptMessageBanner: document.getElementById("script-message-banner"),
    errorBanner: document.getElementById("error-banner"),

    scriptEditorModal: document.getElementById("script-editor-modal"),
    scriptEditorTitle: document.getElementById("script-editor-title"),
    btnCloseScriptEditor: document.getElementById("btn-close-script-editor"),
    scriptMetaFields: document.getElementById("script-meta-fields"),
    scriptMetaName: document.getElementById("script-meta-name"),
    scriptMetaVersion: document.getElementById("script-meta-version"),
    scriptMetaDesc: document.getElementById("script-meta-desc"),
    scriptHookTabs: Array.from(document.querySelectorAll(".script-hook-tab")),
    scriptCodeEditor: document.getElementById("script-code-editor"),
    scriptTestHook: document.getElementById("script-test-hook"),
    scriptTestInput: document.getElementById("script-test-input"),
    btnRunScriptTest: document.getElementById("btn-run-script-test"),
    scriptTestOutput: document.getElementById("script-test-output"),
    btnCancelScriptEditor: document.getElementById("btn-cancel-script-editor"),
    btnSaveScriptEditor: document.getElementById("btn-save-script-editor"),

    importModal: document.getElementById("import-modal"),
    btnCloseImport: document.getElementById("btn-close-import"),
    importUrlInput: document.getElementById("import-url-input"),
    btnImportUrl: document.getElementById("btn-import-url"),
    importFileInput: document.getElementById("import-file-input"),
    importFileName: document.getElementById("import-file-name"),
    importJsonInput: document.getElementById("import-json-input"),
    importError: document.getElementById("import-error"),
    btnConfirmImport: document.getElementById("btn-confirm-import"),

    modeSwitcher: document.getElementById("mode-switcher"),
    btnModeCollapse: document.getElementById("btn-mode-collapse"),
    modeBtns: Array.from(document.querySelectorAll(".mode-btn")),
    segmentActionBar: document.getElementById("segment-action-bar"),
    composer: document.querySelector(".composer"),
    playerInput: document.getElementById("player-input"),
    btnSend: document.getElementById("btn-send"),
    btnAddOnly: document.getElementById("btn-add-only"),
    btnUndo: document.getElementById("btn-undo"),
    btnRedo: document.getElementById("btn-redo"),
    btnRetry: document.getElementById("btn-retry"),
    btnRetryChanges: document.getElementById("btn-retry-changes"),
    retryChangesBar: document.getElementById("retry-changes-bar"),
    retryChangesInput: document.getElementById("retry-changes-input"),
    btnSubmitRetryChanges: document.getElementById("btn-submit-retry-changes"),
    btnCancelRetryChanges: document.getElementById("btn-cancel-retry-changes"),
    btnErase: document.getElementById("btn-erase"),
  };

  const MODE_META = {
    do: { placeholder: "What do you do? (e.g., pick up a bucket)" },
    say: { placeholder: "What do you say? (e.g., Anyone here?)" },
    story: { placeholder: "Write narrative text to add directly inline..." },
    guide: { placeholder: "Give the AI an out-of-character direction for this turn (not added to story text)..." },
  };

  function showError(msg) {
    if (!msg) {
      els.errorBanner.classList.add("hidden");
      els.errorBanner.textContent = "";
      return;
    }
    els.errorBanner.textContent = msg;
    els.errorBanner.classList.remove("hidden");
  }

  let _authPromptPromise = null;

  function promptAppAuthLogin() {
    if (_authPromptPromise) return _authPromptPromise;
    _authPromptPromise = new Promise((resolve) => {
      const overlay = document.createElement("div");
      overlay.className = "modal-backdrop";
      overlay.style.zIndex = "9999";
      overlay.innerHTML = `
        <div class="modal-card" role="dialog" aria-modal="true" aria-label="Authentication Required" style="max-width:380px;">
          <div class="modal-header"><h3>Authentication Required</h3></div>
          <form class="modal-body" style="display:flex;flex-direction:column;gap:10px;">
            <p class="muted" style="margin:0;font-size:0.9rem;">Enter the server access token (<code>APP_AUTH_TOKEN</code>) to continue.</p>
            <input type="password" autocomplete="current-password" placeholder="Access token" required style="width:100%;padding:8px 10px;" />
            <div class="auth-err" style="color:var(--danger,#e5534b);font-size:0.85rem;min-height:1em;"></div>
            <div style="display:flex;justify-content:flex-end;gap:8px;">
              <button type="button" class="btn-secondary auth-cancel">Cancel</button>
              <button type="submit" class="btn-primary auth-submit">Sign In</button>
            </div>
          </form>
        </div>
      `;
      const form = overlay.querySelector("form");
      const input = overlay.querySelector("input");
      const errEl = overlay.querySelector(".auth-err");
      const cancelBtn = overlay.querySelector(".auth-cancel");
      const submitBtn = overlay.querySelector(".auth-submit");
      const finish = (ok) => {
        overlay.remove();
        _authPromptPromise = null;
        resolve(ok);
      };
      cancelBtn.addEventListener("click", () => finish(false));
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        errEl.textContent = "";
        submitBtn.disabled = true;
        try {
          const r = await fetch("/api/auth/login", {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ token: input.value.trim() }),
          });
          if (r.ok) {
            finish(true);
            return;
          }
          const d = await r.json().catch(() => ({}));
          errEl.textContent = d.error || "Invalid token";
        } catch (err) {
          errEl.textContent = err.message || "Network error";
        } finally {
          submitBtn.disabled = false;
        }
      });
      document.body.appendChild(overlay);
      input.focus();
    });
    return _authPromptPromise;
  }

  async function api(path, options = {}) {
    const { headers: optHeaders, _authRetried, ...restOptions } = options;
    const resp = await fetch(path, {
      credentials: "same-origin",
      ...restOptions,
      headers: { "Content-Type": "application/json", ...(optHeaders || {}) },
    });
    if (resp.status === 401 && !_authRetried && path !== "/api/auth/login") {
      const ok = await promptAppAuthLogin();
      if (ok) {
        return api(path, { ...options, _authRetried: true });
      }
    }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || `Request failed (${resp.status})`);
    }
    return data;
  }

  function updateModeUI() {
    els.modeBtns.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.mode === state.mode);
    });
    if (!state.chatSetup) {
      els.playerInput.placeholder = MODE_META[state.mode].placeholder;
    }
    updateControlsState();
  }

  function setModeExpanded(expanded) {
    const open = Boolean(expanded);
    els.modeSwitcher.classList.toggle("expanded", open);
    els.modeSwitcher.closest(".composer-top")?.classList.toggle("mode-expanded", open);
  }

  function setMode(mode) {
    if (!MODE_META[mode]) return;
    state.mode = mode;
    updateModeUI();
    setModeExpanded(false);
    if (document.activeElement !== els.playerInput) {
      els.playerInput.focus({ preventScroll: true });
    }
  }

  function updateControlsState() {
    const genBusy = state.isGenerating;
    const busy = state.isGenerating || state.isMutating;
    const segs = state.currentStory?.segments || [];
    const hasStory = Boolean(state.currentStory);
    const lastIsAi = segs.length > 0 && segs[segs.length - 1].kind === "ai";
    const onlyFixedOpening = segs.length === 1 && segs[0].kind === "opening";

    const hasUndoStack = Boolean(state.currentStory?.can_undo) || (state.currentStory?.undo_stack || []).length > 0;
    const hasRedoStack = Boolean(state.currentStory?.can_redo) || (state.currentStory?.redo_stack || []).length > 0;

    const hasInput = Boolean(els.playerInput.value.trim());

    els.btnSend.textContent = genBusy ? "Stop" : (hasInput ? "Send" : "Continue");
    els.btnSend.title = genBusy
      ? "Stop generation"
      : (hasInput ? "Send input" : "Let AI continue without input");
    els.btnSend.classList.toggle("danger", genBusy);
    els.btnSend.disabled = state.isMutating || (!genBusy && !hasStory);
    els.btnAddOnly.disabled = busy || !hasStory || state.mode === "guide";
    els.btnUndo.disabled = busy || !hasStory || (!hasUndoStack && (segs.length === 0 || onlyFixedOpening));
    els.btnRedo.disabled = busy || !hasStory || !hasRedoStack;
    els.btnRetry.disabled = busy || !hasStory || !lastIsAi;
    els.btnRetryChanges.disabled = busy || !hasStory || !lastIsAi;
    els.btnErase.disabled = busy || !hasStory || segs.length === 0 || onlyFixedOpening;
  }

  async function runStoryMutation(fn) {
    if (!state.currentStory || state.isGenerating || state.isMutating) return;
    const targetId = state.currentStory.id;
    state.isMutating = true;
    updateControlsState();
    try {
      await fn(targetId);
    } catch (err) {
      showError(err.message);
    } finally {
      state.isMutating = false;
      updateControlsState();
    }
  }

  function scrollFeedToBottom(force = false) {
    if (force || state.currentStory?.settings?.follow_latest_text !== false) {
      els.storyFeed.scrollTop = els.storyFeed.scrollHeight;
    }
  }

  function getStreamingScrollTop(anchorEl) {
    const feed = els.storyFeed;
    const maxFeedScroll = Math.max(0, feed.scrollHeight - feed.clientHeight);
    if (!anchorEl || !anchorEl.isConnected) return maxFeedScroll;
    const feedRect = feed.getBoundingClientRect();
    const anchorRect = anchorEl.getBoundingClientRect();
    const prevEl = anchorEl.previousElementSibling;
    let topMargin = 14;
    if (prevEl) {
      const prevRect = prevEl.getBoundingClientRect();
      const cs = getComputedStyle(prevEl);
      const lineHeight = parseFloat(cs.lineHeight) || 27;
      const padBottom = parseFloat(cs.paddingBottom) || 4;
      const gap = Math.max(0, anchorRect.top - prevRect.bottom);
      // Leave the last ~1 line of the preceding/user message visible at the top of the feed.
      const keepEndHeight = Math.min(prevRect.height, lineHeight + padBottom + 6);
      topMargin = keepEndHeight + gap;
    } else if (anchorEl.classList.contains("stream-continuation")) {
      const cs = getComputedStyle(anchorEl);
      const lineHeight = parseFloat(cs.lineHeight) || 29;
      // Leave ~1 line of the existing AI prose visible above the continuation point.
      topMargin = lineHeight + 10;
    }
    const topLimit = Math.max(0, feed.scrollTop + (anchorRect.top - feedRect.top) - topMargin);
    return Math.min(maxFeedScroll, topLimit);
  }

  function hasIncompleteTail(text) {
    const prev = String(text || "").trimEnd();
    if (!prev) return false;
    if (prev.endsWith("...") || prev.endsWith("…")) return true;
    const lastPara = prev.split("\n").pop() || "";
    const dblCount = (lastPara.match(/"/g) || []).length;
    if (dblCount % 2 === 1) return true;
    const openCurly = (lastPara.match(/\u201c/g) || []).length;
    const closeCurly = (lastPara.match(/\u201d/g) || []).length;
    if (openCurly > closeCurly) return true;
    const last = prev[prev.length - 1];
    if ("—–-,;:(".includes(last)) return true;
    const endedSentence =
      ".!?".includes(last) ||
      (prev.length >= 2 && "\"\u201d'\u2019)".includes(last) && ".!?".includes(prev[prev.length - 2]));
    return !endedSentence;
  }

  function continuationSeparator(prevText, firstToken) {
    const prev = String(prevText || "").trimEnd();
    const add = String(firstToken || "").trimStart();
    if (!prev || !add) return "";
    if (',.;:!?")\u201d\u2019]'.includes(add[0])) return "";
    if ("—–-\u201c".includes(prev[prev.length - 1])) return "";
    if (hasIncompleteTail(prev) || /^[a-z]/.test(add)) return " ";
    return "\n\n";
  }

  function segmentJoinSeparator(prevSeg, nextSeg) {
    if (!prevSeg || !nextSeg) return "";
    const prevText = String(prevSeg.text || "").trimEnd();
    const nextText = String(nextSeg.text || "").trimStart();
    if (!prevText || !nextText) return "";
    if (
      prevSeg.kind === "do" ||
      prevSeg.kind === "say" ||
      nextSeg.kind === "do" ||
      nextSeg.kind === "say"
    ) {
      return "\n\n";
    }
    if (prevSeg.kind === "story" && (nextSeg.kind === "ai" || nextSeg.kind === "story") && !prevText.includes("\n")) {
      return ',.;:!?")\u201d\u2019]'.includes(nextText[0]) ? "" : " ";
    }
    return continuationSeparator(prevText, nextText);
  }

  function updateStoryThirdPersonUI() {
    const on = els.storyThirdPerson.checked;
    els.storyThirdPersonFields.classList.toggle("hidden", !on);
    els.storyThirdPersonStatus.textContent = on
      ? "Third-person input on."
      : "Third-person input off.";
  }

  function updateScenarioThirdPersonUI() {
    const on = els.scenarioThirdPerson.checked;
    els.scenarioThirdPersonFields.classList.toggle("hidden", !on);
  }

  function updateScenarioOpeningCounter() {
    const len = els.scenarioOpeningInput.value.length;
    els.scenarioOpeningCount.textContent = `${len} / 4000`;
  }

  function renderCardEditors(
    container,
    cards,
    {
      search = "",
      cardType = "",
      onChange,
      onInput,
      allowAiGenerate = false,
      showCcFields = false,
    } = {}
  ) {
    container.innerHTML = "";
    const q = search.trim().toLowerCase();
    const filtered = cards.filter((c) => {
      if (cardType && (c.card_type || "Custom") !== cardType) return false;
      if (!q) return true;
      return (
        (c.title || "").toLowerCase().includes(q) ||
        (c.keys || "").toLowerCase().includes(q) ||
        (c.entry || "").toLowerCase().includes(q) ||
        (c.description || "").toLowerCase().includes(q)
      );
    });

    if (filtered.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.style.fontSize = "0.84rem";
      empty.textContent = cards.length === 0
        ? "No Story Cards yet."
        : "No Story Cards match the current filter.";
      container.appendChild(empty);
      return;
    }

    filtered.forEach((card) => {
      const idx = cards.indexOf(card);
      const box = document.createElement("div");
      box.className = "story-card-editor";

      const row = document.createElement("div");
      row.className = "story-card-editor-row";

      const titleInput = document.createElement("input");
      titleInput.type = "text";
      titleInput.placeholder = "Title (player-facing, e.g., Grue)";
      titleInput.value = card.title || "";
      titleInput.oninput = () => {
        card.title = titleInput.value;
        if (onInput) onInput();
      };

      const typeInput = document.createElement("input");
      typeInput.type = "text";
      typeInput.setAttribute("list", "card-type-options");
      typeInput.placeholder = "Type";
      typeInput.style.maxWidth = "116px";
      typeInput.value = card.card_type || "Custom";
      typeInput.oninput = () => {
        card.card_type = typeInput.value;
        if (onInput) onInput();
      };

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "clear-card-btn";
      delBtn.title = "Remove Story Card";
      delBtn.textContent = "🗑";
      delBtn.onclick = () => {
        cards.splice(idx, 1);
        if (onChange) onChange();
      };

      row.append(titleInput, typeInput, delBtn);

      const keysInput = document.createElement("input");
      keysInput.type = "text";
      keysInput.placeholder = "Trigger keywords (comma-separated, e.g., grue, dark)";
      keysInput.value = card.keys || "";
      keysInput.oninput = () => {
        card.keys = keysInput.value;
        if (onInput) onInput();
      };

      const entryInput = document.createElement("textarea");
      entryInput.rows = 3;
      entryInput.placeholder = "Entry (what the AI sees when triggered—mention the card's name here)";
      entryInput.value = card.entry || "";
      entryInput.oninput = () => {
        card.entry = entryInput.value;
        if (onInput) onInput();
      };

      const pinLabel = document.createElement("label");
      pinLabel.className = "checkbox-row";
      pinLabel.style.fontSize = "0.78rem";
      const pinCb = document.createElement("input");
      pinCb.type = "checkbox";
      pinCb.checked = Boolean(card.is_pinned);
      pinCb.onchange = () => {
        card.is_pinned = pinCb.checked;
        if (onChange) onChange();
      };
      const pinTxt = document.createElement("span");
      pinTxt.textContent = "Pinned (always active in context)";
      pinLabel.append(pinCb, pinTxt);

      const descInput = document.createElement("textarea");
      descInput.rows = 2;
      descInput.placeholder = showCcFields
        ? "Notes / Description (shown to players during Character Creation; AI doesn't see this)"
        : "Notes / Description (player/script notes; AI doesn't see this)";
      descInput.value = card.description || "";
      descInput.oninput = () => {
        card.description = descInput.value;
        if (onInput) onInput();
      };

      box.append(row, keysInput, entryInput, pinLabel);
      if (allowAiGenerate && state.currentStory) {
        const genRow = document.createElement("div");
        genRow.style.display = "flex";
        genRow.style.gap = "6px";
        genRow.style.alignItems = "center";

        const genBtn = document.createElement("button");
        genBtn.type = "button";
        genBtn.className = "chip-btn";
        genBtn.textContent = "✨ Generate Entry";
        genBtn.onclick = async () => {
          const targetId = state.currentStory?.id;
          if (!targetId) return;
          const title = (card.title || "").trim();
          if (!title) {
            showError("Enter a Card Title before generating its Entry.");
            return;
          }
          genBtn.disabled = true;
          genBtn.textContent = "Generating...";
          try {
            const res = await api(
              `/api/stories/${encodeURIComponent(targetId)}/cards/generate`,
              {
                method: "POST",
                body: JSON.stringify({
                  title,
                  card_type: card.card_type || "Custom",
                }),
              }
            );
            if (state.currentStory?.id !== targetId) return;
            if ((card.entry || "").trim() && !(card.description || "").trim()) {
              card.description = card.entry.trim();
              descInput.value = card.description;
            }
            card.entry = res.entry || "";
            entryInput.value = card.entry;
            if (!(card.keys || "").trim()) {
              card.keys = title;
              keysInput.value = card.keys;
            }
            if (onChange) onChange();
          } catch (err) {
            if (state.currentStory?.id === targetId) showError(err.message);
          } finally {
            genBtn.disabled = false;
            genBtn.textContent = "✨ Generate Entry";
          }
        };
        genRow.appendChild(genBtn);
        box.appendChild(genRow);
      }
      box.append(descInput);

      if (showCcFields) {
        const ccLabel = document.createElement("label");
        ccLabel.className = "checkbox-row";
        ccLabel.style.fontSize = "0.78rem";
        const ccCb = document.createElement("input");
        ccCb.type = "checkbox";
        ccCb.checked = Boolean(card.use_for_character_creation);
        ccCb.onchange = () => {
          card.use_for_character_creation = ccCb.checked;
        };
        const ccTxt = document.createElement("span");
        ccTxt.textContent = "Selectable in Character Creator";
        ccLabel.append(ccCb, ccTxt);
        box.append(ccLabel);
      }
      container.appendChild(box);
    });
  }

  const rpgRagState = {
    kind: "",
    status: "active",
    items: [],
    stats: {},
  };

  function renderStoryCardsList() {
    if (state.currentStory?.mode === "chat") {
      renderRagAsCards();
      return;
    }
    const story = state.currentStory;
    const isRagBackend = story?.lore_backend === "rag";
    if (!isRagBackend) {
      const cards = story?.story_cards || [];
      const currentFilter = els.storyCardsTypeFilter.value;
      delete els.storyCardsTypeFilter.dataset.ragMode;
      const types = Array.from(new Set(cards.map((c) => c.card_type || "Custom"))).sort();
      els.storyCardsTypeFilter.innerHTML = '<option value="">All Types</option>';
      for (const t of types) {
        const opt = document.createElement("option");
        opt.value = t;
        opt.textContent = t;
        els.storyCardsTypeFilter.appendChild(opt);
      }
      if (types.includes(currentFilter)) {
        els.storyCardsTypeFilter.value = currentFilter;
      }
      renderCardEditors(els.storyCardsList, cards, {
        search: els.storyCardsSearch.value,
        cardType: els.storyCardsTypeFilter.value,
        allowAiGenerate: true,
        onInput: () => scheduleAdventureSave(),
        onChange: () => {
          renderStoryCardsList();
          persistAdventureSettings().catch((err) => showError(err.message));
        },
      });
      if (story?.id && cards.length > 0) {
        const banner = document.createElement("div");
        banner.className = "rpg-rag-migrate-banner";
        const msg = document.createElement("span");
        msg.textContent = `Legacy JSON cards (${cards.length}). Migrate to Hybrid RAG (backs up DB).`;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "secondary-btn small-btn";
        btn.textContent = "Migrate to RAG";
        btn.addEventListener("click", async () => {
          btn.disabled = true;
          btn.textContent = "Migrating...";
          try {
            const rep = await api(`/api/stories/${encodeURIComponent(story.id)}/rag-migrate`, {
              method: "POST",
              body: JSON.stringify({}),
            });
            story.lore_backend = "rag";
            renderStoryCardsList();
            showToast?.(`Migrated ${rep.cards_indexed} cards + ${(rep.chronicle?.npcs || 0) + (rep.chronicle?.places || 0)} NPCs/places`);
          } catch (err) {
            showError(err.message);
            btn.disabled = false;
            btn.textContent = "Migrate to RAG";
          }
        });
        banner.append(msg, btn);
        els.storyCardsList.prepend(banner);
      }
      return;
    }
    fetchAndRenderRpgRagInspector();
  }

  async function fetchAndRenderRpgRagInspector() {
    const story = state.currentStory;
    if (!story?.id || story.mode === "chat") return;
    const q = (els.storyCardsSearch?.value || "").trim();
    const params = new URLSearchParams({ limit: "200" });
    if (q) params.set("q", q);
    if (rpgRagState.kind) params.set("kind", rpgRagState.kind);
    if (rpgRagState.status) params.set("status", rpgRagState.status);
    try {
      const data = await api(`/api/stories/${encodeURIComponent(story.id)}/rag?${params.toString()}`);
      rpgRagState.items = data.items || [];
      rpgRagState.stats = data.stats || {};
      const sel = els.storyCardsTypeFilter;
      if (sel && !sel.dataset.rpgRagBound) {
        sel.dataset.rpgRagBound = "1";
        sel.addEventListener("change", () => {
          if (state.currentStory?.mode !== "chat" && state.currentStory?.lore_backend === "rag") {
            rpgRagState.kind = sel.value;
            fetchAndRenderRpgRagInspector();
          }
        });
      }
      if (sel) {
        delete sel.dataset.ragMode;
        sel.innerHTML =
          '<option value="">All Lore</option>' +
          '<option value="card">Cards</option>' +
          '<option value="npcs_places">NPCs &amp; Places</option>' +
          '<option value="facts">Facts &amp; Quests</option>' +
          '<option value="scene">Cold Scenes</option>';
        sel.value = rpgRagState.kind;
      }
      const searchEl = els.storyCardsSearch;
      if (searchEl && !searchEl.dataset.rpgRagBound) {
        searchEl.dataset.rpgRagBound = "1";
        let timer = null;
        searchEl.addEventListener("input", () => {
          if (state.currentStory?.mode === "chat" || state.currentStory?.lore_backend !== "rag") return;
          clearTimeout(timer);
          timer = setTimeout(() => fetchAndRenderRpgRagInspector(), 180);
        });
      }
      const container = els.storyCardsList;
      container.innerHTML = "";
      const bar = document.createElement("div");
      bar.className = "rpg-rag-bar";
      const chips = document.createElement("div");
      chips.className = "rpg-rag-chips";
      const st = rpgRagState.stats;
      [
        ["active", `Active (${Math.max(0, (st.total || 0) - (st.muted || 0) - (st.superseded || 0))})`],
        ["pinned", `Pinned (${st.pinned || 0})`],
        ["superseded", `Superseded (${st.superseded || 0})`],
        ["muted", `Muted (${st.muted || 0})`],
        ["", `All (${st.total || 0})`],
      ].forEach(([val, label]) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "rpg-rag-chip" + (rpgRagState.status === val ? " active" : "");
        b.textContent = label;
        b.addEventListener("click", () => {
          rpgRagState.status = val;
          fetchAndRenderRpgRagInspector();
        });
        chips.appendChild(b);
      });
      const reidxBtn = document.createElement("button");
      reidxBtn.type = "button";
      reidxBtn.className = "ghost-btn small-btn";
      reidxBtn.style.marginLeft = "auto";
      reidxBtn.textContent = `Reindex (${st.entity_links || 0} links)`;
      reidxBtn.addEventListener("click", async () => {
        reidxBtn.disabled = true;
        try {
          await api(`/api/stories/${encodeURIComponent(story.id)}/rag-action`, {
            method: "POST",
            body: JSON.stringify({ action: "reindex" }),
          });
          fetchAndRenderRpgRagInspector();
        } catch (err) {
          showError(err.message);
        } finally {
          reidxBtn.disabled = false;
        }
      });
      chips.appendChild(reidxBtn);
      bar.appendChild(chips);
      container.appendChild(bar);

      if (!rpgRagState.items.length) {
        const empty = document.createElement("div");
        empty.className = "muted";
        empty.style.padding = "12px 2px";
        empty.textContent = "No matching lore entries.";
        container.appendChild(empty);
        return;
      }

      for (const item of rpgRagState.items) {
        const card = document.createElement("div");
        card.className = "rpg-rag-entry" + (item.is_muted ? " muted" : "") + (item.superseded_by ? " superseded" : "");
        const head = document.createElement("div");
        head.className = "rpg-rag-entry-head";
        const left = document.createElement("div");
        left.className = "rpg-rag-badges";
        const titleEl = document.createElement("strong");
        titleEl.textContent = item.title || item.entry_key;
        left.appendChild(titleEl);
        const srcB = document.createElement("span");
        srcB.className = `rpg-rag-badge source-${item.source_type}`;
        srcB.textContent = item.source_type === "chronicle_delta" ? "Chronicle" : item.source_type === "auto_card" ? "Auto" : item.source_type === "scene_archive" ? "Scene" : "Manual";
        left.appendChild(srcB);
        if (item.story_day_from != null) {
          const dB = document.createElement("span");
          dB.className = "rpg-rag-badge";
          dB.textContent = `Day ${item.story_day_from}`;
          left.appendChild(dB);
        }
        if (item.is_pinned) {
          const pB = document.createElement("span");
          pB.className = "rpg-rag-badge pinned";
          pB.textContent = "PINNED";
          left.appendChild(pB);
        }
        if (item.superseded_by) {
          const sB = document.createElement("span");
          sB.className = "rpg-rag-badge superseded";
          sB.textContent = `SUPERSEDED${item.story_day_invalid != null ? ` Day ${item.story_day_invalid}` : ""}`;
          left.appendChild(sB);
        }
        const acts = document.createElement("div");
        acts.className = "rpg-rag-actions";
        const doOp = async (op) => {
          try {
            await api(`/api/stories/${encodeURIComponent(story.id)}/rag-action`, {
              method: "POST",
              body: JSON.stringify({ action: op, entry_key: item.entry_key }),
            });
            fetchAndRenderRpgRagInspector();
          } catch (err) {
            showError(err.message);
          }
        };
        const pinBtn = document.createElement("button");
        pinBtn.type = "button";
        pinBtn.className = "ghost-btn small-btn";
        pinBtn.textContent = item.is_pinned ? "Unpin" : "Pin";
        pinBtn.addEventListener("click", () => doOp(item.is_pinned ? "unpin" : "pin"));
        acts.appendChild(pinBtn);
        if (item.superseded_by || item.is_muted) {
          const resBtn = document.createElement("button");
          resBtn.type = "button";
          resBtn.className = "ghost-btn small-btn";
          resBtn.textContent = "Restore";
          resBtn.addEventListener("click", () => doOp("restore"));
          acts.appendChild(resBtn);
        } else {
          const muteBtn = document.createElement("button");
          muteBtn.type = "button";
          muteBtn.className = "ghost-btn small-btn";
          muteBtn.textContent = "Mute";
          muteBtn.addEventListener("click", () => doOp("mute"));
          acts.appendChild(muteBtn);
        }
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "ghost-btn small-btn";
        delBtn.textContent = "×";
        delBtn.title = "Delete entry";
        delBtn.addEventListener("click", () => doOp("delete"));
        acts.appendChild(delBtn);
        head.append(left, acts);
        const body = document.createElement("div");
        body.className = "rpg-rag-body";
        body.textContent = item.entry_text || "";
        card.append(head, body);
        if (item.keys_text) {
          const kw = document.createElement("div");
          kw.className = "muted";
          kw.style.fontSize = "0.72rem";
          kw.textContent = `Keys: ${item.keys_text}`;
          card.appendChild(kw);
        }
        container.appendChild(card);
      }
    } catch (err) {
      showError(err.message);
    }
  }

  async function fetchAndRenderRagCards(append = false) {
    const storyId = state.currentStory?.id;
    const container = els.storyCardsList;
    if (!storyId || !container) return;
    const q = (els.storyCardsSearch?.value || "").trim();
    const filterVal = (els.storyCardsTypeFilter?.value || "").trim();
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (filterVal === "muted") {
      params.set("only_muted", "1");
    } else if (filterVal === "superseded") {
      params.set("only_superseded", "1");
    } else if (filterVal) {
      params.set("source_type", filterVal);
    }
    params.set("limit", "40");
    params.set("offset", String(append ? (state.ragCardsOffset || 0) : 0));

    let resp;
    try {
      resp = await api(`/api/stories/${encodeURIComponent(storyId)}/rag?${params.toString()}`);
    } catch (err) {
      container.innerHTML = `<div class="rag-card-banner">Failed to load RAG entries: ${escapeHtmlMd(err.message)}</div>`;
      return;
    }
    if (state.currentStory?.id !== storyId) return;

    const hits = Array.isArray(resp.hits) ? resp.hits : [];
    const stats = resp.stats || {};
    state.ragCardsOffset = (append ? (state.ragCardsOffset || 0) : 0) + hits.length;

    if (!append) {
      container.innerHTML = "";
      const banner = document.createElement("div");
      banner.className = "rag-card-banner";
      banner.textContent =
        `Hybrid Bi-Temporal RAG Inspector (read-only · not stored as Story Cards) — ` +
        `Total: ${stats.total_chunks || 0} · Embedded: ${stats.embedded_chunks || 0} · ` +
        `Entities: ${stats.entity_count || 0} · Superseded: ${stats.superseded_chunks || 0} · Muted: ${stats.muted_chunks || 0}` +
        (stats.embedding_configured ? " · Vec ON" : " · Vec OFF (BM25+Graph)");
      container.appendChild(banner);
    } else {
      container.querySelector(".rag-load-more-btn")?.remove();
    }

    if (!append && hits.length === 0) {
      const empty = document.createElement("div");
      empty.className = "rag-card-empty";
      empty.textContent = "No matching RAG entries.";
      container.appendChild(empty);
      return;
    }

    for (const h of hits) {
      const card = document.createElement("div");
      card.className = "rag-virtual-card" + (h.muted ? " is-muted" : "");

      const head = document.createElement("div");
      head.className = "rag-virtual-card-head";

      const meta = document.createElement("div");
      meta.className = "rag-virtual-card-meta";
      const title = document.createElement("strong");
      title.textContent = `${h.msg_ref || h.segment_id?.slice(0, 8) || "chunk"} · ${h.date_label || ""}`;
      const badge = document.createElement("span");
      badge.className = `rag-source-badge src-${h.source_type || "assistant_chat"}`;
      badge.textContent = h.source_type || "assistant_chat";
      meta.append(title, badge);
      if (h.superseded_by) {
        const sb = document.createElement("span");
        sb.className = "rag-source-badge is-superseded-badge";
        sb.textContent = "SUPERSEDED";
        meta.appendChild(sb);
      }
      if (h.muted) {
        const mb = document.createElement("span");
        mb.className = "rag-source-badge is-muted-badge";
        mb.textContent = "MUTED";
        meta.appendChild(mb);
      }
      if (h.via) {
        const vb = document.createElement("span");
        vb.className = "rag-score-pill";
        vb.textContent = h.via;
        meta.appendChild(vb);
      }
      if (typeof h.score === "number") {
        const sc = document.createElement("span");
        sc.className = "rag-score-pill";
        sc.textContent = `rrf ${h.score.toFixed(4)}`;
        meta.appendChild(sc);
      }

      const muteBtn = document.createElement("button");
      muteBtn.type = "button";
      muteBtn.className = "ghost-btn small-btn";
      muteBtn.textContent = h.muted ? "Unmute" : "Mute";
      muteBtn.addEventListener("click", async () => {
        const nextMuted = !h.muted;
        try {
          await api(`/api/stories/${encodeURIComponent(storyId)}/rag-mute`, {
            method: "POST",
            body: JSON.stringify({ chunk_id: h.id, muted: nextMuted }),
          });
          h.muted = nextMuted;
          card.classList.toggle("is-muted", nextMuted);
          muteBtn.textContent = nextMuted ? "Unmute" : "Mute";
        } catch (err) {
          showError(err.message || "Mute failed");
        }
      });

      head.append(meta, muteBtn);

      const body = document.createElement("div");
      body.className = "rag-virtual-card-body";
      body.textContent = h.text || "";

      card.append(head, body);
      container.appendChild(card);
    }

    if (!q && hits.length >= 40) {
      const more = document.createElement("button");
      more.type = "button";
      more.className = "secondary-btn small-btn rag-load-more-btn";
      more.textContent = "Load more RAG entries";
      more.addEventListener("click", () => fetchAndRenderRagCards(true));
      container.appendChild(more);
    }
  }

  function renderRagAsCards() {
    const sel = els.storyCardsTypeFilter;
    if (sel && !sel.dataset.ragBound) {
      sel.dataset.ragBound = "1";
      sel.addEventListener("change", () => {
        if (state.currentStory?.mode === "chat") fetchAndRenderRagCards(false);
      });
    }
    if (sel && sel.dataset.ragMode !== "1") {
      sel.dataset.ragMode = "1";
      sel.innerHTML =
        '<option value="">All Sources</option>' +
        '<option value="user_chat">user_chat (1.25× trust)</option>' +
        '<option value="assistant_chat">assistant_chat (0.90× trust)</option>' +
        '<option value="file_upload">file_upload (1.00× trust)</option>' +
        '<option value="superseded">Superseded Only</option>' +
        '<option value="muted">Muted Only</option>';
    }
    const searchEl = els.storyCardsSearch;
    if (searchEl && !searchEl.dataset.ragBound) {
      searchEl.dataset.ragBound = "1";
      let timer = null;
      searchEl.addEventListener("input", () => {
        if (state.currentStory?.mode !== "chat") return;
        clearTimeout(timer);
        timer = setTimeout(() => fetchAndRenderRagCards(false), 180);
      });
    }
    fetchAndRenderRagCards(false);
  }

  function renderScenarioCardsList() {
    renderCardEditors(els.scenarioCardsList, state.editingScenarioCards, {
      showCcFields: true,
      onChange: renderScenarioCardsList,
    });
  }

  function hasAnyScriptCode(scObj) {
    if (!scObj) return false;
    return ["library", "input", "context", "output"].some((k) => Boolean((scObj[k] || "").trim()));
  }

  function renderScriptMessageBanner() {
    const msg = state.currentStory?.script_state?.message;
    const dismissed = state.currentStory?.dismissed_script_message;
    if (msg && String(msg).trim() && String(msg) !== String(dismissed || "")) {
      els.scriptMessageBanner.textContent = String(msg);
      els.scriptMessageBanner.classList.remove("hidden");
    } else {
      els.scriptMessageBanner.textContent = "";
      els.scriptMessageBanner.classList.add("hidden");
    }
  }

  const SCRIPT_MUTUAL_EXCLUSIONS = {
    "native-chronicle": new Set([
      "community-inner-self",
      "community-inner-self-ac",
      "community-auto-cards",
      "community-lola-ac",
      "community-mms-v5",
    ]),
    "community-mms-v5": new Set([
      "native-chronicle",
      "community-inner-self",
      "community-inner-self-ac",
      "community-auto-cards",
      "community-lola-ac",
      "community-living-characters",
      "community-sce",
    ]),
    "community-lola-ac": new Set([
      "native-chronicle",
      "community-auto-cards",
      "community-inner-self-ac",
      "community-mms-v5",
    ]),
    "community-inner-self-ac": new Set([
      "native-chronicle",
      "community-inner-self",
      "community-auto-cards",
      "community-lola-ac",
      "community-mms-v5",
    ]),
    "community-inner-self": new Set(["native-chronicle", "community-inner-self-ac", "community-mms-v5"]),
    "community-auto-cards": new Set(["native-chronicle", "community-inner-self-ac", "community-lola-ac", "community-mms-v5"]),
    "community-living-characters": new Set(["community-mms-v5"]),
    "community-sce": new Set(["community-mms-v5"]),
  };

  function getScriptConflicts(scriptId) {
    return SCRIPT_MUTUAL_EXCLUSIONS[scriptId] || new Set();
  }

  function findEnabledConflicts(list, scriptId) {
    const conflicts = getScriptConflicts(scriptId);
    if (!conflicts.size || !Array.isArray(list)) return [];
    return list.filter((x) => x && x.enabled !== false && x.script_id !== scriptId && conflicts.has(x.script_id));
  }

  function disableConflictingScripts(list, scriptId) {
    const conflicts = getScriptConflicts(scriptId);
    if (!conflicts.size || !Array.isArray(list)) return;
    for (const x of list) {
      if (x && x.script_id !== scriptId && conflicts.has(x.script_id)) {
        x.enabled = false;
      }
    }
  }

  function renderScriptSelectOptions(selectEl, attachedList = []) {
    selectEl.innerHTML = "";
    if (state.scripts.length === 0) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "No saved scripts yet";
      selectEl.appendChild(opt);
      return;
    }
    for (const sc of state.scripts) {
      const opt = document.createElement("option");
      opt.value = sc.id;
      const conflicts = findEnabledConflicts(attachedList, sc.id);
      const suffix = conflicts.length
        ? ` — conflicts w/ ${conflicts.map((c) => getScriptPillMeta(c.script_id).label).join(", ")}`
        : "";
      opt.textContent = `${sc.name} (${sc.version || "1.0"})${suffix}`;
      selectEl.appendChild(opt);
    }
  }

  function renderAttachedScripts(container, attachedList, onChange) {
    container.innerHTML = "";
    if (!attachedList || attachedList.length === 0) {
      const empty = document.createElement("div");
      empty.className = "cards-help";
      empty.textContent = "No attached Scripts yet.";
      container.appendChild(empty);
      return;
    }

    attachedList.forEach((entry, idx) => {
      const meta = state.scripts.find((s) => s.id === entry.script_id);
      const card = document.createElement("div");
      card.className = "attached-script-card" + (entry.enabled === false ? " disabled" : "");

      const head = document.createElement("div");
      head.className = "attached-script-head";

      const name = document.createElement("div");
      name.className = "attached-script-name";
      name.textContent = meta ? meta.name : `Missing Script (${entry.script_id})`;

      const ctrls = document.createElement("div");
      ctrls.className = "attached-script-controls";

      const upBtn = document.createElement("button");
      upBtn.type = "button";
      upBtn.className = "mini-btn";
      upBtn.textContent = "↑";
      upBtn.disabled = idx === 0;
      upBtn.onclick = () => {
        const tmp = attachedList[idx - 1];
        attachedList[idx - 1] = attachedList[idx];
        attachedList[idx] = tmp;
        onChange();
      };

      const downBtn = document.createElement("button");
      downBtn.type = "button";
      downBtn.className = "mini-btn";
      downBtn.textContent = "↓";
      downBtn.disabled = idx === attachedList.length - 1;
      downBtn.onclick = () => {
        const tmp = attachedList[idx + 1];
        attachedList[idx + 1] = attachedList[idx];
        attachedList[idx] = tmp;
        onChange();
      };

      const toggleLabel = document.createElement("label");
      toggleLabel.className = "toggle-switch";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = entry.enabled !== false;
      cb.onchange = () => {
        entry.enabled = cb.checked;
        if (cb.checked) {
          disableConflictingScripts(attachedList, entry.script_id);
        }
        onChange();
      };
      const slider = document.createElement("span");
      slider.className = "toggle-slider";
      toggleLabel.append(cb, slider);

      const quickRemBtn = document.createElement("button");
      quickRemBtn.type = "button";
      quickRemBtn.className = "mini-btn";
      quickRemBtn.title = "Remove script";
      quickRemBtn.setAttribute("aria-label", "Remove script");
      quickRemBtn.textContent = "×";
      quickRemBtn.onclick = () => {
        attachedList.splice(idx, 1);
        onChange();
      };

      ctrls.append(upBtn, downBtn, toggleLabel, quickRemBtn);
      head.append(name, ctrls);
      card.appendChild(head);

      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.className = "cards-help";
      summary.style.cursor = "pointer";
      summary.textContent = meta ? `v${meta.version || "1.0"} · Details & Actions` : "Details";
      details.appendChild(summary);

      const desc = document.createElement("div");
      desc.className = "cards-help";
      desc.style.marginTop = "6px";
      desc.textContent = meta?.description || "No description.";
      details.appendChild(desc);

      const rowActions = document.createElement("div");
      rowActions.className = "plot-card-foot";
      rowActions.style.marginTop = "6px";
      if (meta) {
        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "chip-btn";
        editBtn.textContent = "Edit Code";
        editBtn.onclick = () => openScriptEditor("reusable", meta);
        rowActions.appendChild(editBtn);
      }
      const remBtn = document.createElement("button");
      remBtn.type = "button";
      remBtn.className = "chip-btn";
      remBtn.textContent = "Remove";
      remBtn.onclick = () => {
        attachedList.splice(idx, 1);
        onChange();
      };
      rowActions.appendChild(remBtn);
      details.appendChild(rowActions);
      card.appendChild(details);
      container.appendChild(card);
    });
  }

  function renderStoryScriptsPanel() {
    const s = state.currentStory;
    if (!s) return;
    if (!s.builtin_script) {
      s.builtin_script = { enabled: true, library: "", input: "", context: "", output: "" };
    }
    if (!Array.isArray(s.attached_scripts)) s.attached_scripts = [];
    els.storyBuiltinEnabled.checked = s.builtin_script.enabled !== false;
    els.storyBuiltinStatus.textContent = hasAnyScriptCode(s.builtin_script) ? "Active" : "Empty";
    renderScriptSelectOptions(els.storyAttachScriptSelect, s.attached_scripts);
    renderAttachedScripts(els.storyAttachedScriptsList, s.attached_scripts, () => {
      renderStoryScriptsPanel();
      persistAdventureSettings().catch((err) => showError(err.message));
    });
    const logs = s.script_logs || [];
    els.storyScriptLogs.textContent = logs.length > 0 ? logs.join("\n") : "(No logs yet)";
  }

  function renderScenarioScriptsPanel() {
    els.scenarioScriptStatus.textContent = hasAnyScriptCode(state.editingScenarioBuiltinScript)
      ? "Configured"
      : "Empty";

    const list = state.editingScenarioAttachedScripts || [];
    const hasId = Boolean(state.editingScenarioId);
    const isOverridden = Boolean(state.editingScenarioScriptsOverridden);

    if (els.scenarioScriptsBadge) {
      if (hasId && isOverridden) {
        els.scenarioScriptsBadge.textContent = "Manual override";
        els.scenarioScriptsBadge.className = "script-origin-badge manual";
      } else if (!isOverridden && list.length > 0) {
        els.scenarioScriptsBadge.textContent = "Auto-detected";
        els.scenarioScriptsBadge.className = "script-origin-badge auto";
      } else {
        els.scenarioScriptsBadge.className = "script-origin-badge hidden";
        els.scenarioScriptsBadge.textContent = "";
      }
    }

    if (els.btnRedetectScenarioScripts) {
      els.btnRedetectScenarioScripts.classList.toggle("hidden", !hasId);
    }
    if (els.btnClearScenarioScripts) {
      els.btnClearScenarioScripts.classList.toggle("hidden", list.length === 0);
    }

    if (els.scenarioScriptWarning) {
      const activeIds = list.filter((x) => x.enabled !== false).map((x) => x.script_id);
      const seenPairs = new Set();
      const conflictMsgs = [];
      for (const sid of activeIds) {
        const hits = findEnabledConflicts(list, sid);
        for (const h of hits) {
          const pair = [sid, h.script_id].sort().join("|");
          if (seenPairs.has(pair)) continue;
          seenPairs.add(pair);
          conflictMsgs.push(`${getScriptPillMeta(sid).label} ↔ ${getScriptPillMeta(h.script_id).label}`);
        }
      }
      if (conflictMsgs.length > 0) {
        els.scenarioScriptWarning.textContent =
          "Mutually exclusive scripts active: " + conflictMsgs.join("; ") + ". Disable or remove duplicates.";
        els.scenarioScriptWarning.classList.remove("hidden");
      } else {
        els.scenarioScriptWarning.textContent = "";
        els.scenarioScriptWarning.classList.add("hidden");
      }
    }

    renderScriptSelectOptions(els.scenarioAttachScriptSelect, state.editingScenarioAttachedScripts);
    renderAttachedScripts(
      els.scenarioAttachedScriptsList,
      state.editingScenarioAttachedScripts,
      () => {
        state.editingScenarioScriptsOverridden = true;
        renderScenarioScriptsPanel();
      }
    );
  }

  function openScriptEditor(target, reusableObj = null) {
    let draft;
    let title = "Built-in Script";
    const showMeta = target === "reusable" || target === "new_reusable";
    if (target === "reusable" && reusableObj) {
      draft = { ...reusableObj };
      title = `Edit Script: ${reusableObj.name}`;
    } else if (target === "new_reusable") {
      draft = { name: "", version: "1.0", description: "", library: "", input: "", context: "", output: "" };
      title = "Create Reusable Script";
    } else if (target === "scenario_builtin") {
      draft = { ...state.editingScenarioBuiltinScript };
      title = "Scenario Built-in Script";
    } else {
      draft = { ...(state.currentStory?.builtin_script || { enabled: true, library: "", input: "", context: "", output: "" }) };
      title = "Adventure Built-in Script";
    }

    state.scriptEditor = { target, hook: "input", draft };
    els.scriptEditorTitle.textContent = title;
    els.scriptMetaFields.classList.toggle("hidden", !showMeta);
    if (showMeta) {
      els.scriptMetaName.value = draft.name || "";
      els.scriptMetaVersion.value = draft.version || "1.0";
      els.scriptMetaDesc.value = draft.description || "";
    }
    els.scriptHookTabs.forEach((t) => t.classList.toggle("active", t.dataset.hookTab === "input"));
    els.scriptCodeEditor.value = draft.input || "";
    els.scriptTestOutput.classList.add("hidden");
    els.scriptTestOutput.textContent = "";
    els.scriptEditorModal.classList.remove("hidden");
  }

  function populateSettingsPanel() {
    const s = state.currentStory;
    if (!s) return;
    if (!Array.isArray(s.story_cards)) s.story_cards = [];
    els.storyTitle.value = s.title || "Untitled Adventure";
    els.storyDetailsTitle.value = s.title || "Untitled Adventure";
    els.storyDetailsDesc.value = s.description || "";
    els.storyDetailsTags.value = (s.tags || []).join(", ");
    els.storyAiInstructions.value = s.ai_instructions || "";
    els.storySummaryInput.value = s.story_summary || "";
    els.plotEssentialsInput.value = s.plot_essentials || "";
    els.authorsNoteInput.value = s.authors_note || "";
    els.storyThirdPerson.checked = Boolean(s.third_person);
    els.storyCharacterName.value = s.character_name || "";
    updateStoryThirdPersonUI();
    renderStoryCardsList();
    renderStoryScriptsPanel();
    renderScriptMessageBanner();
    els.settingTemp.value = s.settings?.temperature ?? 0.85;
    els.settingMaxTokens.value = s.settings?.max_tokens ?? 320;
    els.settingTopP.value = s.settings?.top_p ?? 0.95;
    els.settingTopK.value = s.settings?.top_k ?? 64;
    els.settingRepeatPenalty.value = s.settings?.repeat_penalty ?? 1.05;
    els.settingPresencePenalty.value = s.settings?.presence_penalty ?? 0;
    els.settingFrequencyPenalty.value = s.settings?.frequency_penalty ?? 0;
    syncContextLengthControls(s.settings?.context_length ?? 16384);
    els.settingAutoSummarize.checked = Boolean(s.settings?.auto_summarize);
    els.settingMemoryBank.checked = Boolean(s.settings?.memory_bank_enabled);
    if (els.settingSceneArchive) els.settingSceneArchive.checked = Boolean(s.settings?.rag_scene_archive);
    if (els.settingRagMode && !els.settingRagMode.dataset.bound) {
      els.settingRagMode.dataset.bound = "1";
      els.settingRagMode.addEventListener("change", () => {
        api("/api/settings", {
          method: "PATCH",
          body: JSON.stringify({ rpg_rag: { rpg_rag_mode: els.settingRagMode.value || "hybrid" } }),
        }).catch((err) => showError(err.message));
      });
    }
    if (els.settingRagMode) {
      api("/api/settings")
        .then((res) => {
          if (res?.rpg_rag?.rpg_rag_mode && els.settingRagMode) {
            els.settingRagMode.value = res.rpg_rag.rpg_rag_mode;
          }
        })
        .catch(() => {});
    }
    const isRag = s.lore_backend === "rag";
    if (els.settingRagBackendStatus) {
      els.settingRagBackendStatus.textContent = isRag ? "Backend: Hybrid RAG" : "Backend: Legacy JSON";
    }
    if (els.btnSettingRagMigrate) {
      els.btnSettingRagMigrate.textContent = isRag ? "Re-sync RAG" : "Migrate to RAG";
      if (!els.btnSettingRagMigrate.dataset.bound) {
        els.btnSettingRagMigrate.dataset.bound = "1";
        els.btnSettingRagMigrate.addEventListener("click", async () => {
          const st = state.currentStory;
          if (!st?.id) return;
          els.btnSettingRagMigrate.disabled = true;
          const prevLabel = els.btnSettingRagMigrate.textContent;
          els.btnSettingRagMigrate.textContent = "Migrating...";
          try {
            const rep = await api(`/api/stories/${encodeURIComponent(st.id)}/rag-migrate`, {
              method: "POST",
              body: JSON.stringify({}),
            });
            st.lore_backend = "rag";
            const chN = (rep.chronicle?.npcs || 0) + (rep.chronicle?.places || 0) + (rep.chronicle?.facts || 0);
            if (els.settingRagBackendStatus) {
              els.settingRagBackendStatus.textContent = `Migrated: ${rep.cards_indexed || 0} cards, ${chN} Chronicle`;
            }
            els.btnSettingRagMigrate.textContent = "Re-sync RAG";
            renderStoryCardsList();
          } catch (err) {
            showError(err.message);
            els.btnSettingRagMigrate.textContent = prevLabel;
          } finally {
            els.btnSettingRagMigrate.disabled = false;
          }
        });
      }
    }
    els.settingRawOutput.checked = Boolean(s.settings?.raw_model_output);
    els.settingFollowLatest.checked = s.settings?.follow_latest_text !== false;
    const effort = normalizeReasoningEffort(
      s.settings?.reasoning_effort,
      s.settings?.enable_thinking
    );
    syncReasoningEffortUI(effort);
    syncThinkingLimitControls(s.settings?.thinking_max_tokens ?? null, true);
  }

  async function cycleRetryVariant(dir) {
    await runStoryMutation(async (targetId) => {
      const res = await api(
        `/api/stories/${encodeURIComponent(targetId)}/retry-cycle`,
        { method: "POST", body: JSON.stringify({ direction: dir }) }
      );
      if (state.currentStory?.id !== targetId) return;
      state.currentStory = res.story;
      renderStoryFeed();
      refreshStoriesList();
    });
  }

  function readInlineEditorText(el) {
    if (!el) return "";
    const raw = el.querySelector("br, div, p") ? el.innerText : el.textContent;
    return String(raw || "").replace(/\r\n?/g, "\n");
  }

  function getActiveInlineEditor() {
    if (!state.editingSegmentId || !els.storyFeed) return null;
    return els.storyFeed.querySelector(".segment.segment-editing");
  }

  function extractFragmentText(node) {
    let out = "";
    for (const child of node.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) {
        out += child.nodeValue || "";
      } else if (child.nodeType === Node.ELEMENT_NODE) {
        const tag = child.tagName;
        if (tag === "BR") {
          out += "\n";
        } else if (tag === "DIV" || tag === "P") {
          if (out && !out.endsWith("\n")) out += "\n";
          out += extractFragmentText(child);
        } else {
          out += extractFragmentText(child);
        }
      }
    }
    return out;
  }

  function getActiveInlineRange(editorEl) {
    const sel = window.getSelection();
    if (sel && sel.rangeCount > 0) {
      const range = sel.getRangeAt(0);
      if (editorEl.contains(range.startContainer)) {
        return range.cloneRange();
      }
    }
    if (state.inlineEditRange && editorEl.contains(state.inlineEditRange.startContainer)) {
      return state.inlineEditRange.cloneRange();
    }
    return null;
  }

  function getTextBeforeCursor(editorEl) {
    const range = getActiveInlineRange(editorEl);
    if (!range) return null;
    const preRange = document.createRange();
    preRange.selectNodeContents(editorEl);
    preRange.setEnd(range.startContainer, range.startOffset);
    if (!editorEl.querySelector("br, div, p")) {
      return preRange.toString().replace(/\r\n?/g, "\n");
    }
    return extractFragmentText(preRange.cloneContents()).replace(/\r\n?/g, "\n");
  }

  function cancelInlineEdit() {
    if (!state.editingSegmentId) return;
    const prevScrollTop = els.storyFeed.scrollTop;
    state.editingSegmentId = null;
    state.inlineEditRange = null;
    renderStoryFeed();
    els.storyFeed.scrollTop = prevScrollTop;
  }

  async function commitInlineEdit(segId, saveBtn = null, cancelBtn = null, rewindBtn = null) {
    const editorEl = getActiveInlineEditor();
    if (!editorEl || state.isMutating || state.isGenerating) return;
    const nextText = readInlineEditorText(editorEl);
    if (saveBtn) saveBtn.disabled = true;
    if (cancelBtn) cancelBtn.disabled = true;
    if (rewindBtn) rewindBtn.disabled = true;
    try {
      await saveEditedSegment(segId, nextText);
    } finally {
      if (saveBtn) saveBtn.disabled = false;
      if (cancelBtn) cancelBtn.disabled = false;
      if (rewindBtn) rewindBtn.disabled = false;
    }
  }

  async function rewindInlineEdit(segId, rewindBtn = null, saveBtn = null, cancelBtn = null) {
    const editorEl = getActiveInlineEditor();
    if (!editorEl || state.isMutating || state.isGenerating) return;
    const textBefore = getTextBeforeCursor(editorEl);
    if (textBefore === null) {
      showError("Place your cursor where you want to rewind to.");
      return;
    }
    if (rewindBtn) rewindBtn.disabled = true;
    if (saveBtn) saveBtn.disabled = true;
    if (cancelBtn) cancelBtn.disabled = true;
    try {
      await runStoryMutation(async (targetId) => {
        const res = await api(
          `/api/stories/${encodeURIComponent(targetId)}/rewind-to-cursor`,
          {
            method: "POST",
            body: JSON.stringify({ seg_id: segId, text_before: textBefore }),
          }
        );
        if (state.currentStory?.id !== targetId) return;
        const prevScrollTop = els.storyFeed.scrollTop;
        state.currentStory = res.story;
        state.editingSegmentId = null;
        state.inlineEditRange = null;
        renderStoryFeed();
        els.storyFeed.scrollTop = prevScrollTop;
        refreshStoriesList();
        if (isChronicleAttachedToStory(state.currentStory)) {
          refreshChronicle({ storyId: targetId }).catch(() => {});
        }
      });
    } finally {
      if (rewindBtn) rewindBtn.disabled = false;
      if (saveBtn) saveBtn.disabled = false;
      if (cancelBtn) cancelBtn.disabled = false;
    }
  }

  function setupInlineEditor(el, seg) {
    el.contentEditable = "plaintext-only";
    const hasPlaintextOnly = el.contentEditable === "plaintext-only";
    if (!hasPlaintextOnly) {
      el.contentEditable = "true";
    }
    el.spellcheck = true;
    el.setAttribute("role", "textbox");
    el.setAttribute("aria-multiline", "true");
    el.setAttribute("aria-label", `Edit ${seg.kind} segment`);
    el.textContent = seg.text;

    const rememberSelection = () => {
      const sel = window.getSelection();
      if (sel && sel.rangeCount > 0) {
        const range = sel.getRangeAt(0);
        if (el.contains(range.startContainer)) {
          state.inlineEditRange = range.cloneRange();
        }
      }
    };
    el.addEventListener("keyup", rememberSelection);
    el.addEventListener("mouseup", rememberSelection);
    el.addEventListener("touchend", rememberSelection, { passive: true });
    el.addEventListener("input", rememberSelection);

    const insertPlainText = (text) => {
      const sel = window.getSelection();
      if (!sel || sel.rangeCount === 0) {
        el.appendChild(document.createTextNode(text));
        return;
      }
      const range = sel.getRangeAt(0);
      if (!el.contains(range.commonAncestorContainer)) return;
      range.deleteContents();
      const textNode = document.createTextNode(text);
      range.insertNode(textNode);
      range.setStartAfter(textNode);
      range.collapse(true);
      sel.removeAllRanges();
      sel.addRange(range);
      rememberSelection();
    };

    el.addEventListener("keydown", (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        e.preventDefault();
        const saveBtn = els.segmentActionBar?.querySelector(".seg-action-btn.save");
        const cancelBtn = els.segmentActionBar?.querySelector(".seg-action-btn.cancel");
        const rewindBtn = els.segmentActionBar?.querySelector(".seg-action-btn.rewind");
        commitInlineEdit(seg.id, saveBtn, cancelBtn, rewindBtn);
      } else if (!hasPlaintextOnly && e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        insertPlainText("\n");
      }
    });

    if (!hasPlaintextOnly) {
      el.addEventListener("paste", (e) => {
        e.preventDefault();
        const text = e.clipboardData?.getData("text/plain") || "";
        insertPlainText(text);
      });
    }
  }

  function renderSegmentActionBar() {
    const bar = els.segmentActionBar;
    if (!bar) return;
    const segs = state.currentStory?.segments || [];
    if (state.editingSegmentId && !state.isGenerating) {
      const editSeg = segs.find((s) => s.id === state.editingSegmentId);
      if (editSeg) {
        bar.innerHTML = "";
        bar.classList.add("is-editing");
        const badge = document.createElement("span");
        badge.className = "seg-badge";
        badge.textContent = `editing ${editSeg.kind}`;

        const rewindBtn = document.createElement("button");
        rewindBtn.type = "button";
        rewindBtn.className = "seg-action-btn del rewind";
        rewindBtn.title = "Keep text before cursor and erase everything after";
        rewindBtn.textContent = "↶ Rewind";
        rewindBtn.addEventListener("mousedown", (e) => e.preventDefault());

        const actions = document.createElement("div");
        actions.className = "seg-edit-actions";

        const cancelBtn = document.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.className = "seg-action-btn cancel";
        cancelBtn.textContent = "Cancel";
        cancelBtn.onclick = () => cancelInlineEdit();

        const saveBtn = document.createElement("button");
        saveBtn.type = "button";
        saveBtn.className = "seg-action-btn save";
        saveBtn.textContent = "Save";
        saveBtn.onclick = () => commitInlineEdit(editSeg.id, saveBtn, cancelBtn, rewindBtn);
        rewindBtn.onclick = () => rewindInlineEdit(editSeg.id, rewindBtn, saveBtn, cancelBtn);

        actions.append(cancelBtn, saveBtn);
        bar.append(badge, rewindBtn, actions);
        bar.classList.remove("hidden");
        if (els.composer) {
          els.composer.classList.add("hidden");
        }
        return;
      }
      state.editingSegmentId = null;
      state.inlineEditRange = null;
    }

    bar.classList.remove("is-editing");
    const isChatSetup = state.activeView === "play" && !state.currentStory && Boolean(state.chatSetup);
    if (els.composer) {
      els.composer.classList.toggle("hidden", isChatSetup);
    }
    const seg = segs.find((s) => s.id === state.activeToolbarSegmentId);
    if (!seg || state.isGenerating) {
      bar.innerHTML = "";
      bar.classList.add("hidden");
      return;
    }

    bar.innerHTML = "";
    const badge = document.createElement("span");
    badge.className = "seg-badge";
    badge.textContent = seg.kind === "opening" ? "opening (fixed)" : seg.kind;
    bar.appendChild(badge);

    if (seg.kind !== "opening") {
      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "seg-action-btn";
      editBtn.textContent = "Edit";
      editBtn.onclick = () => {
        const prevScrollTop = els.storyFeed.scrollTop;
        state.activeToolbarSegmentId = null;
        state.editingSegmentId = seg.id;
        renderStoryFeed();
        els.storyFeed.scrollTop = prevScrollTop;
      };

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "seg-action-btn del";
      delBtn.textContent = "Delete";
      delBtn.onclick = async () => {
        if (state.isGenerating || state.isMutating) return;
        state.activeToolbarSegmentId = null;
        await deleteSegment(seg.id);
      };

      const eraseBtn = document.createElement("button");
      eraseBtn.type = "button";
      eraseBtn.className = "seg-action-btn del";
      eraseBtn.title = "Erase this and all following segments (/eth)";
      eraseBtn.textContent = "Erase to Here";
      eraseBtn.onclick = async () => {
        if (state.isGenerating || state.isMutating) return;
        state.activeToolbarSegmentId = null;
        await runStoryMutation(async (targetId) => {
          const res = await api(
            `/api/stories/${encodeURIComponent(targetId)}/erase-to-here`,
            { method: "POST", body: JSON.stringify({ seg_id: seg.id }) }
          );
          if (state.currentStory?.id !== targetId) return;
          state.currentStory = res.story;
          renderStoryFeed();
          refreshStoriesList();
          if (isChronicleAttachedToStory(state.currentStory)) refreshChronicle({ storyId: targetId }).catch(() => {});
        });
      };

      bar.append(editBtn, delBtn, eraseBtn);

      if (seg.kind === "ai" && state.currentStory?.last_generation_context) {
        const ctxBtn = document.createElement("button");
        ctxBtn.type = "button";
        const ctxWarnings = state.currentStory.last_generation_context.warnings || [];
        ctxBtn.className = "seg-action-btn" + (ctxWarnings.length > 0 ? " has-warning" : "");
        ctxBtn.title =
          ctxWarnings.length > 0
            ? `Context Warning: ${ctxWarnings[0]}`
            : "Inspect the context sent for the last AI generation";
        ctxBtn.textContent = ctxWarnings.length > 0 ? "⚠ View Context" : "View Context";
        ctxBtn.onclick = () => openContextViewer("last");
        bar.appendChild(ctxBtn);
      }

      const isLastAiMulti =
        seg.kind === "ai" &&
        seg.id === segs[segs.length - 1]?.id &&
        Array.isArray(seg.variants) &&
        seg.variants.length > 1;
      if (isLastAiMulti) {
        const prevV = document.createElement("button");
        prevV.type = "button";
        prevV.className = "seg-action-btn";
        prevV.textContent = "‹";
        prevV.title = "Previous retry generation";
        prevV.onclick = () => cycleRetryVariant(-1);

        const badgeV = document.createElement("span");
        badgeV.className = "seg-action-btn";
        badgeV.style.cursor = "default";
        badgeV.textContent = `${(seg.variant_idx ?? 0) + 1}/${seg.variants.length}`;

        const nextV = document.createElement("button");
        nextV.type = "button";
        nextV.className = "seg-action-btn";
        nextV.textContent = "›";
        nextV.title = "Next retry generation";
        nextV.onclick = () => cycleRetryVariant(1);

        bar.append(prevV, badgeV, nextV);
      }

      if (seg.kind === "do" || seg.kind === "say") {
        const nameBtn = document.createElement("button");
        nameBtn.type = "button";
        nameBtn.className = "seg-action-btn";
        nameBtn.title = "Set or update Third Person character name";
        nameBtn.textContent = "Change Name";
        nameBtn.onclick = () => {
          bar.innerHTML = "";
          const nameInput = document.createElement("input");
          nameInput.type = "text";
          nameInput.className = "seg-name-inline-input";
          nameInput.placeholder = "Character name";
          nameInput.value = state.currentStory?.character_name || "";
          const saveNameBtn = document.createElement("button");
          saveNameBtn.type = "button";
          saveNameBtn.className = "seg-action-btn";
          saveNameBtn.textContent = "Save";
          const cancelNameBtn = document.createElement("button");
          cancelNameBtn.type = "button";
          cancelNameBtn.className = "seg-action-btn";
          cancelNameBtn.textContent = "Cancel";
          const commitName = async () => {
            const next = nameInput.value.trim();
            saveNameBtn.disabled = true;
            try {
              await runStoryMutation(async (targetId) => {
                const data = await api(`/api/stories/${encodeURIComponent(targetId)}`, {
                  method: "PATCH",
                  body: JSON.stringify({
                    character_name: next,
                    third_person: Boolean(next) || Boolean(state.currentStory?.third_person),
                  }),
                });
                if (state.currentStory?.id !== targetId) return;
                state.currentStory = data.story;
                populateSettingsPanel();
                updateModeUI();
                renderSegmentActionBar();
              });
            } finally {
              saveNameBtn.disabled = false;
            }
          };
          saveNameBtn.onclick = commitName;
          cancelNameBtn.onclick = () => renderSegmentActionBar();
          nameInput.addEventListener("keydown", (e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              commitName();
            } else if (e.key === "Escape") {
              e.preventDefault();
              renderSegmentActionBar();
            }
          });
          bar.append(nameInput, saveNameBtn, cancelNameBtn);
          nameInput.focus();
          nameInput.select();
        };
        bar.appendChild(nameBtn);
      }
    }

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "seg-action-btn seg-bar-close";
    closeBtn.textContent = "×";
    closeBtn.title = "Deselect";
    closeBtn.onclick = () => {
      state.activeToolbarSegmentId = null;
      els.storyFeed.querySelectorAll(".segment.toolbar-open").forEach((node) => {
        node.classList.remove("toolbar-open");
      });
      renderSegmentActionBar();
    };
    bar.appendChild(closeBtn);
    bar.classList.remove("hidden");
  }

  function getInnerSelfConfiguredAgents(story) {
    const names = [];
    const seen = new Set();
    const addName = (raw) => {
      const cleaned = String(raw || "").replace(/^[-*•\d.)\s]+/, "").trim();
      if (!cleaned) return;
      const key = cleaned.toLowerCase();
      if (seen.has(key)) return;
      seen.add(key);
      names.push(cleaned);
    };
    const cards = Array.isArray(story?.story_cards) ? story.story_cards : [];
    const cfgCard = cards.find((c) => {
      const t = String(c?.title || "").replace(/\s+/g, " ").trim().toLowerCase();
      return t === "configure inner self";
    });
    if (cfgCard && typeof cfgCard.description === "string") {
      const marker = "priority:";
      const idx = cfgCard.description.toLowerCase().indexOf(marker);
      if (idx !== -1) {
        const tail = cfgCard.description.slice(idx + marker.length);
        tail.split(/[,\n]/).forEach(addName);
      }
    }
    const stateAgents = story?.script_state?.InnerSelf?.config?.agents;
    if (Array.isArray(stateAgents)) {
      stateAgents.forEach(addName);
    }
    return names;
  }

  function renderCommunityStatusPill() {
    syncChroniclePill();
    const pill = els.communityStatusPill;
    if (!pill) return;
    const story = state.currentStory;
    if (state.activeView !== "play" || !story) {
      pill.classList.add("hidden");
      return;
    }
    const attached = Array.isArray(story.attached_scripts) ? story.attached_scripts : [];
    const enabledIds = new Set(attached.filter((x) => x.enabled !== false).map((x) => x.script_id));
    const ss = story.script_state && typeof story.script_state === "object" ? story.script_state : {};
    const hasIS = enabledIds.has("community-inner-self") || enabledIds.has("community-inner-self-ac");
    if (!hasIS) {
      pill.classList.add("hidden");
      return;
    }
    const activeAgent = typeof ss.InnerSelf?.agent === "string" ? ss.InnerSelf.agent.trim() : "";
    const configuredAgents = getInnerSelfConfiguredAgents(story);
    if (activeAgent || configuredAgents.length > 0) {
      pill.classList.add("hidden");
      return;
    }
    pill.textContent = "🎭 no NPCs";
    pill.title = "Inner Self: add NPC names to Configure Inner Self card";
    pill.classList.remove("hidden");
  }

  function renderStoryFeed() {
    renderCommunityStatusPill();
    const feed = els.storyFeed;
    feed.innerHTML = "";

    const worldDesc = (state.currentStory?.world_description || "").trim();
    if (worldDesc) {
      const wd = document.createElement("div");
      wd.className = "world-desc-banner";
      wd.textContent = worldDesc;
      feed.appendChild(wd);
    }

    const segs = state.currentStory?.segments || [];
    const isChat = state.currentStory?.mode === "chat";
    syncChatToolsBar();
    if (segs.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = isChat
        ? "Start chatting below. Toggle Web Search or attach files anytime."
        : worldDesc
          ? (state.llmReady || state.isGenerating
              ? "Generating your opening scene, or type below to start..."
              : "Connect an LLM or type below to start your adventure...")
          : "Your story is a blank page. Use Story mode to set the scene, or Do / Say to jump right in.";
      feed.appendChild(empty);
      renderSegmentActionBar();
      updateControlsState();
      return;
    }

    const visibleCap = isChat ? (state.chatVisibleCount || 80) : segs.length;
    const renderStart = isChat && segs.length > visibleCap ? segs.length - visibleCap : 0;
    const visibleSegs = renderStart > 0 ? segs.slice(renderStart) : segs;
    if (renderStart > 0) {
      const loadBtn = document.createElement("button");
      loadBtn.type = "button";
      loadBtn.className = "secondary-btn small-btn chat-load-earlier-btn";
      loadBtn.textContent = `Load earlier messages (${renderStart} hidden)`;
      loadBtn.addEventListener("click", () => {
        state.chatVisibleCount = (state.chatVisibleCount || 80) + 80;
        renderStoryFeed();
      });
      feed.appendChild(loadBtn);
    }

    let activeProseRun = null;
    let prevInlineSeg = null;
    let editingEl = null;
    let latestAiSegId = null;
    for (let i = segs.length - 1; i >= 0; i--) {
      if (segs[i].kind === "ai") {
        latestAiSegId = segs[i].id;
        break;
      }
    }

    for (const seg of visibleSegs) {
      const canSwipeRetry =
        !state.isGenerating &&
        state.editingSegmentId !== seg.id &&
        seg.kind === "ai" &&
        seg.id === segs[segs.length - 1]?.id &&
        Array.isArray(seg.variants) &&
        seg.variants.length > 1;
      const isEditing = state.editingSegmentId === seg.id;

      const bindSegmentToolbarClick = (el, shouldIgnore = null) => {
        el.addEventListener("click", (e) => {
          if (
            (shouldIgnore && shouldIgnore()) ||
            state.isGenerating ||
            state.editingSegmentId ||
            e.target.closest(".segment-editing") ||
            window.getSelection()?.toString()
          ) {
            return;
          }
          state.activeToolbarSegmentId =
            state.activeToolbarSegmentId === seg.id ? null : seg.id;
          feed.querySelectorAll(".segment").forEach((node) => {
            node.classList.toggle(
              "toolbar-open",
              node.dataset.segId === state.activeToolbarSegmentId
            );
          });
          renderSegmentActionBar();
        });
      };

      if (seg.kind === "do" || seg.kind === "say") {
        activeProseRun = null;
        prevInlineSeg = null;
        const el = document.createElement("div");
        el.className =
          `segment segment-action kind-${seg.kind}` +
          (isEditing ? " segment-editing" : "") +
          (!isEditing && state.activeToolbarSegmentId === seg.id ? " toolbar-open" : "");
        el.dataset.segId = seg.id;

        if (isEditing) {
          setupInlineEditor(el, seg);
          editingEl = el;
        } else {
          const textSpan = document.createElement(isChat ? "div" : "span");
          textSpan.className = "segment-text" + (isChat ? " chat-md" : "");
          if (isChat) {
            textSpan.innerHTML = renderChatMarkdown(seg.text);
          } else {
            textSpan.textContent = seg.text;
          }

          el.appendChild(textSpan);
          if (isChat) {
            appendChatExtras(el, seg);
          }
          bindSegmentToolbarClick(el);
        }
        feed.appendChild(el);
        continue;
      }

      const el = document.createElement(isEditing || isChat ? "div" : "span");
      el.className =
        `segment segment-inline kind-${seg.kind}` +
        (isChat ? " chat-turn" : "") +
        (isEditing ? " segment-editing" : "") +
        (seg.id === latestAiSegId ? " latest-ai-turn" : "") +
        (!isEditing && state.activeToolbarSegmentId === seg.id ? " toolbar-open" : "") +
        (canSwipeRetry ? " swipable-retry" : "");
      el.dataset.segId = seg.id;

      if (isEditing) {
        setupInlineEditor(el, seg);
        editingEl = el;
      } else {
        let justSwiped = false;
        const textSpan = document.createElement(isChat ? "div" : "span");
        textSpan.className = "segment-text" + (isChat ? " chat-md" : "");
        if (isChat) {
          textSpan.innerHTML = renderChatMarkdown(seg.text);
        } else {
          textSpan.textContent = seg.text;
        }
        el.appendChild(textSpan);

        if (canSwipeRetry) {
          let startX = 0;
          let startY = 0;
          let startTime = 0;
          let dragDx = 0;
          let axisLock = null;

          el.addEventListener(
            "touchstart",
            (e) => {
              if (e.touches.length !== 1) return;
              startX = e.touches[0].clientX;
              startY = e.touches[0].clientY;
              startTime = Date.now();
              dragDx = 0;
              axisLock = null;
            },
            { passive: true }
          );
          el.addEventListener(
            "touchmove",
            (e) => {
              if (e.touches.length !== 1 || axisLock === "y") return;
              const dx = e.touches[0].clientX - startX;
              const dy = e.touches[0].clientY - startY;
              if (axisLock === null) {
                if (Math.abs(dx) > 14 && Math.abs(dx) > Math.abs(dy) * 1.4) {
                  axisLock = "x";
                  justSwiped = true;
                } else if (Math.abs(dy) > 12) {
                  axisLock = "y";
                  return;
                } else {
                  return;
                }
              }
              dragDx = dx;
            },
            { passive: true }
          );
          const finishDrag = (commit) => {
            if (axisLock === "x") {
              const elapsed = Math.max(1, Date.now() - startTime);
              const vx = dragDx / elapsed;
              if (commit && !window.getSelection()?.toString()) {
                if (dragDx < -80 || (dragDx < -48 && vx < -0.5)) {
                  cycleRetryVariant(1).catch((err) => showError(err.message));
                } else if (dragDx > 80 || (dragDx > 48 && vx > 0.5)) {
                  cycleRetryVariant(-1).catch((err) => showError(err.message));
                }
              }
              setTimeout(() => {
                justSwiped = false;
              }, 140);
            }
            axisLock = null;
          };
          el.addEventListener("touchend", () => finishDrag(true), { passive: true });
          el.addEventListener("touchcancel", () => finishDrag(false), { passive: true });
        }

        bindSegmentToolbarClick(el, () => justSwiped);
      }

      if (!activeProseRun) {
        activeProseRun = document.createElement("div");
        activeProseRun.className = "prose-run";
        feed.appendChild(activeProseRun);
      }
      if (prevInlineSeg) {
        const sep = segmentJoinSeparator(prevInlineSeg, seg);
        if (sep) {
          activeProseRun.appendChild(document.createTextNode(sep));
        }
      }
      activeProseRun.appendChild(el);
      prevInlineSeg = seg;
      if (isChat) {
        appendChatExtras(activeProseRun, seg);
      }
    }

    renderSegmentActionBar();
    updateControlsState();
    if (editingEl) {
      editingEl.focus({ preventScroll: true });
      const sel = window.getSelection();
      if (sel && (sel.rangeCount === 0 || !editingEl.contains(sel.getRangeAt(0).startContainer))) {
        const range = document.createRange();
        const startNode = editingEl.firstChild && editingEl.firstChild.nodeType === Node.TEXT_NODE
          ? editingEl.firstChild
          : editingEl;
        range.setStart(startNode, 0);
        range.collapse(true);
        sel.removeAllRanges();
        sel.addRange(range);
      }
      if (sel && sel.rangeCount > 0) {
        const activeRange = sel.getRangeAt(0);
        if (editingEl.contains(activeRange.startContainer)) {
          state.inlineEditRange = activeRange.cloneRange();
        }
      }
    }
  }

  function setHomeTab(tab) {
    state.homeTab = tab === "scenarios" ? "scenarios" : "adventures";
    els.homeTabs.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.homeTab === state.homeTab);
    });
    els.homePaneAdventures.classList.toggle("hidden", state.homeTab !== "adventures");
    els.homePaneScenarios.classList.toggle("hidden", state.homeTab !== "scenarios");
    if (els.homeSearchInput) {
      const label = state.homeTab === "scenarios" ? "Search scenarios..." : "Search adventures...";
      els.homeSearchInput.placeholder = label;
      els.homeSearchInput.setAttribute("aria-label", label.replace("...", ""));
    }
    if (els.homeTagPopover && state.homeTab !== "scenarios") {
      els.homeTagPopover.classList.add("hidden");
      if (els.btnHomeTagFilter) els.btnHomeTagFilter.setAttribute("aria-expanded", "false");
    }
    if (els.homeSortSelect) {
      const isAdv = state.homeTab === "adventures";
      Array.from(els.homeSortSelect.options).forEach((opt) => {
        if (opt.dataset.adventuresOnly) {
          opt.hidden = !isAdv;
          opt.disabled = !isAdv;
        }
        if (opt.dataset.scenariosOnly) {
          opt.hidden = isAdv;
          opt.disabled = isAdv;
        }
      });
      if (!isAdv && (state.homeSort === "segments_desc" || state.homeSort === "segments_asc")) {
        state.homeSort = "newest";
        els.homeSortSelect.value = "newest";
        state.scenariosGridDirty = true;
      }
      if (isAdv && (state.homeSort === "recently_played" || state.homeSort === "least_recently_played")) {
        state.homeSort = "newest";
        els.homeSortSelect.value = "newest";
        renderStoriesList();
      }
    }
    if (state.homeTab === "scenarios" && state.scenariosGridDirty) {
      renderScenariosGrid();
    }
    syncHomeTagFilterVisibility();
  }

  function setActiveView(view) {
    const isChatSetup = view === "play" && !state.currentStory && Boolean(state.chatSetup);
    const isPlay = view === "play" && (Boolean(state.currentStory) || isChatSetup);
    state.activeView = isPlay ? "play" : "home";
    els.homeView.classList.toggle("hidden", isPlay);
    els.stageView.classList.toggle("hidden", !isPlay);
    els.llmPill.classList.toggle("hidden", !isPlay || isChatSetup);
    els.btnHome.classList.toggle("hidden", !isPlay);
    els.homeBrand.classList.toggle("hidden", isPlay);
    els.storyTitle.classList.toggle("hidden", !isPlay);
    els.btnEndpoint.classList.toggle("hidden", isPlay);
    els.btnUndo.classList.toggle("hidden", !isPlay || isChatSetup);
    els.btnRedo.classList.toggle("hidden", !isPlay || isChatSetup);
    els.btnContext.classList.toggle("hidden", !isPlay || isChatSetup);
    if (els.playToolbar) {
      els.playToolbar.classList.toggle("hidden", !isPlay || isChatSetup);
    }
    els.btnSettings.classList.toggle("hidden", !isPlay || isChatSetup);
    if (!isPlay || isChatSetup) {
      els.drawerSettings.classList.add("hidden");
      if (els.drawerChronicle) els.drawerChronicle.classList.add("hidden");
    }
    syncChroniclePill();
    if (els.composer) {
      els.composer.classList.toggle("hidden", isChatSetup || Boolean(state.editingSegmentId));
    }
    els.storyTitle.readOnly = isChatSetup;
    if (isChatSetup && state.chatSetup) {
      els.storyTitle.value = state.chatSetup.scenario.name || "New Adventure";
    }
    renderCommunityStatusPill();
  }

  function matchesHomeSearch(parts, query) {
    const terms = String(query || "")
      .trim()
      .toLowerCase()
      .split(/\s+/)
      .filter(Boolean);
    if (terms.length === 0) return true;
    const haystack = parts.filter(Boolean).join(" ").toLowerCase();
    return terms.every((term) => haystack.includes(term));
  }

  function setHomeSearch(value) {
    state.homeSearch = String(value || "");
    if (els.homeSearchInput && els.homeSearchInput.value !== state.homeSearch) {
      els.homeSearchInput.value = state.homeSearch;
    }
    if (els.btnHomeSearchClear) {
      els.btnHomeSearchClear.classList.toggle("hidden", !state.homeSearch);
    }
    renderStoriesList();
    renderScenariosGrid();
  }

  function renderStoriesList() {
    els.homeAdventuresGrid.innerHTML = "";
    if (state.stories.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No adventures yet. Switch to the Scenarios tab to start one!";
      els.homeAdventuresGrid.appendChild(empty);
      return;
    }

    const filteredStories = sortHomeItems(
      state.stories.filter((item) =>
        matchesHomeSearch([item.title, item.preview], state.homeSearch)
      ),
      "title"
    );
    if (filteredStories.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = `No adventures match "${state.homeSearch.trim()}".`;
      els.homeAdventuresGrid.appendChild(empty);
      return;
    }

    const frag = document.createDocumentFragment();
    for (const item of filteredStories) {
      const card = document.createElement("div");
      card.className = "home-card clickable";
      card.tabIndex = 0;
      card.setAttribute("role", "button");
      card.setAttribute("aria-label", `Open adventure ${item.title || "Untitled Adventure"}`);
      card.onclick = () => loadStoryById(item.id);
      card.addEventListener("keydown", (e) => {
        if (e.target === card && (e.key === "Enter" || e.key === " ")) {
          e.preventDefault();
          loadStoryById(item.id);
        }
      });

      const head = document.createElement("div");
      head.className = "home-card-head";

      const title = document.createElement("div");
      title.className = "home-card-title";
      title.textContent = item.title || "Untitled Adventure";

      const badge = document.createElement("span");
      badge.className = "home-card-badge";
      badge.textContent = `${item.segment_count ?? 1} segs`;

      head.append(title, badge);

      const preview = document.createElement("div");
      preview.className = "home-card-desc";
      preview.textContent = item.preview || "Empty story";

      const actions = document.createElement("div");
      actions.className = "home-card-actions";

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "ghost-btn del";
      delBtn.textContent = "Delete";
      delBtn.onclick = async (e) => {
        e.stopPropagation();
        delBtn.disabled = true;
        try {
          await deleteStoryById(item.id);
        } finally {
          delBtn.disabled = false;
        }
      };

      actions.append(delBtn);
      card.append(head, preview, actions);
      frag.appendChild(card);
    }
    els.homeAdventuresGrid.appendChild(frag);
  }

  function showScenarioError(msg) {
    if (!msg) {
      els.scenarioFormError.classList.add("hidden");
      els.scenarioFormError.textContent = "";
      return;
    }
    els.scenarioFormError.textContent = msg;
    els.scenarioFormError.classList.remove("hidden");
  }

  function makeBlankChoice() {
    return {
      id: Math.random().toString(16).slice(2, 10),
      label: "",
      description: "",
      opening: "",
      plot_essentials: "",
      ai_instructions: "",
      story_summary: "",
      authors_note: "",
      third_person: null,
      character_name: "",
      story_cards: [],
      choices: [],
    };
  }

  function cloneChoiceNode(ch) {
    return {
      ...ch,
      story_cards: (ch.story_cards || []).map((c) => ({ ...c })),
      attached_scripts: (ch.attached_scripts || []).map((s) => ({ ...s })),
      choices: (ch.choices || []).map(cloneChoiceNode),
    };
  }

  function renderChoiceNodes(nodes, container, depth = 0) {
    nodes.forEach((ch, idx) => {
      if (!Array.isArray(ch.choices)) ch.choices = [];
      const box = document.createElement("div");
      box.className = "choice-editor-box" + (depth > 0 ? " nested" : "");

      const head = document.createElement("div");
      head.className = "choice-editor-head";
      const badge = document.createElement("span");
      badge.className = "choice-depth-badge";
      badge.textContent = depth === 0 ? `Option ${idx + 1}` : `Sub-Option (L${depth + 1}.${idx + 1})`;

      const headActions = document.createElement("div");
      headActions.className = "choice-head-actions";
      if (depth < 4) {
        const subBtn = document.createElement("button");
        subBtn.type = "button";
        subBtn.className = "chip-btn";
        subBtn.textContent = "+ Sub-Choice";
        subBtn.onclick = () => {
          ch.choices.push(makeBlankChoice());
          renderScenarioChoicesList();
        };
        headActions.appendChild(subBtn);
      }

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "clear-card-btn";
      delBtn.textContent = "🗑";
      delBtn.onclick = () => {
        nodes.splice(idx, 1);
        renderScenarioChoicesList();
      };
      headActions.appendChild(delBtn);
      head.append(badge, headActions);

      const labelInput = document.createElement("input");
      labelInput.type = "text";
      labelInput.placeholder = "Choice label (e.g., Play as the Vampire)";
      labelInput.value = ch.label || "";
      labelInput.oninput = () => {
        ch.label = labelInput.value;
      };

      const descInput = document.createElement("input");
      descInput.type = "text";
      descInput.placeholder = "Player-facing description (optional)";
      descInput.value = ch.description || "";
      descInput.oninput = () => {
        ch.description = descInput.value;
      };

      const openInput = document.createElement("textarea");
      openInput.rows = ch.choices.length > 0 ? 2 : 3;
      openInput.placeholder =
        ch.choices.length > 0
          ? "Optional group/branch opening (inherited by child options if empty)..."
          : "Opening prompt for this choice...";
      openInput.value = ch.opening || "";
      openInput.oninput = () => {
        ch.opening = openInput.value;
      };

      const adv = document.createElement("details");
      adv.className = "choice-advanced-details";
      if (ch.ai_instructions || ch.plot_essentials || ch.authors_note) {
        adv.open = true;
      }
      const sum = document.createElement("summary");
      sum.textContent = "Option Plot Overrides (AI Instructions, Plot Essentials, Author's Note)";
      adv.appendChild(sum);

      const aiInp = document.createElement("textarea");
      aiInp.rows = 2;
      aiInp.placeholder = "Option AI Instructions (optional)...";
      aiInp.value = ch.ai_instructions || "";
      aiInp.oninput = () => {
        ch.ai_instructions = aiInp.value;
      };

      const peInp = document.createElement("textarea");
      peInp.rows = 2;
      peInp.placeholder = "Option Plot Essentials (optional)...";
      peInp.value = ch.plot_essentials || "";
      peInp.oninput = () => {
        ch.plot_essentials = peInp.value;
      };

      const anInp = document.createElement("input");
      anInp.type = "text";
      anInp.placeholder = "Option Author's Note (optional)...";
      anInp.value = ch.authors_note || "";
      anInp.oninput = () => {
        ch.authors_note = anInp.value;
      };

      adv.append(aiInp, peInp, anInp);
      box.append(head, labelInput, descInput, openInput, adv);

      if (ch.choices.length > 0) {
        const subWrap = document.createElement("div");
        subWrap.className = "choice-children-wrap";
        renderChoiceNodes(ch.choices, subWrap, depth + 1);
        box.appendChild(subWrap);
      }

      container.appendChild(box);
    });
  }

  function renderScenarioChoicesList() {
    els.scenarioChoicesList.innerHTML = "";
    renderChoiceNodes(state.editingScenarioChoices, els.scenarioChoicesList, 0);
  }

  function updateScenarioTypeUI() {
    const stype = els.scenarioTypeSelect.value;
    const showOpening = stype === "story" || stype === "character_creator";
    els.scenarioOpeningWrap.classList.toggle("hidden", !showOpening);
    els.scenarioOpeningCount.classList.toggle("hidden", !showOpening);
    els.scenarioOpeningInput.placeholder =
      stype === "character_creator"
        ? "World Description / Premise (AI uses this + selected Character Cards to generate the opening scene)"
        : "How does your story begin? Example: You are ${character.name}, a knight from ${enter a country...}";
    els.scenarioChoicesWrap.classList.toggle("hidden", stype !== "multiple_choice");
    els.scenarioCcNote.classList.toggle("hidden", stype !== "character_creator");
  }

  function parseScenarioTagsInput(raw) {
    const out = [];
    const seen = new Set();
    for (const part of String(raw || "").split(/[,\n]+/)) {
      const tag = part.trim().replace(/^["'`#]+|["'`]+$/g, "").replace(/\s+/g, " ").trim();
      if (!tag || tag.length > 48) continue;
      const words = tag.split(" ");
      if (words.length < 1 || words.length > 3) continue;
      const key = tag.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      out.push(tag);
      if (out.length >= 7) break;
    }
    return out;
  }

  function resetScenarioForm() {
    state.editingScenarioId = null;
    state.editingScenarioChoices = [];
    state.editingScenarioCards = [];
    state.editingScenarioBuiltinScript = { enabled: true, library: "", input: "", context: "", output: "" };
    state.editingScenarioAttachedScripts = [];
    state.editingScenarioScriptsOverridden = false;
    els.scenarioFormHeading.textContent = "Create Scenario";
    els.scenarioNameInput.value = "";
    if (els.scenarioDescriptionInput) els.scenarioDescriptionInput.value = "";
    if (els.scenarioTagsInput) els.scenarioTagsInput.value = "";
    if (els.btnAutoTagScenario) els.btnAutoTagScenario.classList.add("hidden");
    els.scenarioTypeSelect.value = "story";
    els.scenarioOpeningInput.value = "";
    els.scenarioAiInstructions.value = "";
    els.scenarioStorySummary.value = "";
    els.scenarioPlotEssentials.value = "";
    els.scenarioAuthorsNote.value = "";
    els.scenarioThirdPerson.checked = false;
    els.scenarioCharacterName.value = "";
    updateScenarioTypeUI();
    updateScenarioOpeningCounter();
    updateScenarioThirdPersonUI();
    renderScenarioChoicesList();
    renderScenarioCardsList();
    renderScenarioScriptsPanel();
    els.btnCancelEditScenario.classList.add("hidden");
    showScenarioError("");
  }

  function openScenarioModal() {
    showScenarioError("");
    els.scenarioModal.classList.remove("hidden");
    if (!state.scripts.length) {
      refreshScriptsList().catch(() => {});
    }
  }

  function closeScenarioModal() {
    els.scenarioModal.classList.add("hidden");
  }

  function loadScenarioIntoEditor(sc) {
    state.editingScenarioId = sc.id;
    state.editingScenarioChoices = (sc.choices || []).map(cloneChoiceNode);
    state.editingScenarioCards = (sc.story_cards || []).map((c) => ({ ...c }));
    state.editingScenarioBuiltinScript = { ...(sc.builtin_script || { enabled: true, library: "", input: "", context: "", output: "" }) };
    state.editingScenarioAttachedScripts = (sc.attached_scripts || []).map((x) => ({ ...x }));
    state.editingScenarioScriptsOverridden = Boolean(sc.scripts_overridden);
    els.scenarioFormHeading.textContent = "Edit Scenario";
    els.scenarioNameInput.value = sc.name;
    if (els.scenarioDescriptionInput) els.scenarioDescriptionInput.value = sc.description || "";
    if (els.scenarioTagsInput) els.scenarioTagsInput.value = (sc.tags || []).join(", ");
    if (els.btnAutoTagScenario) els.btnAutoTagScenario.classList.remove("hidden");
    els.scenarioTypeSelect.value = sc.scenario_type || "story";
    els.scenarioOpeningInput.value = sc.opening || "";
    els.scenarioAiInstructions.value = sc.ai_instructions || "";
    els.scenarioStorySummary.value = sc.story_summary || "";
    els.scenarioPlotEssentials.value = sc.plot_essentials || "";
    els.scenarioAuthorsNote.value = sc.authors_note || "";
    els.scenarioThirdPerson.checked = Boolean(sc.third_person);
    els.scenarioCharacterName.value = sc.character_name || "";
    updateScenarioTypeUI();
    updateScenarioOpeningCounter();
    updateScenarioThirdPersonUI();
    renderScenarioChoicesList();
    renderScenarioCardsList();
    renderScenarioScriptsPanel();
    els.btnCancelEditScenario.classList.remove("hidden");
    showScenarioError("");
  }

  async function ensureFullScenario(sc) {
    if (!sc || !sc.summary_only) return sc;
    const data = await api(`/api/scenarios/${encodeURIComponent(sc.id)}`);
    return data.scenario || sc;
  }

  function openScenarioPreview(sc) {
    if (!els.scenarioPreviewModal || !sc) return;
    state.previewScenario = sc;
    const typeLabel = sc.scenario_type === "multiple_choice"
      ? "Multiple Choice"
      : sc.scenario_type === "character_creator"
      ? "Character Creator"
      : "Story";
    els.scenarioPreviewTitle.textContent = sc.name || "Untitled Scenario";
    els.scenarioPreviewType.textContent = typeLabel;

    if (els.scenarioPreviewTags) {
      els.scenarioPreviewTags.innerHTML = "";
      const tags = Array.isArray(sc.tags) ? sc.tags : [];
      els.scenarioPreviewTags.classList.toggle("hidden", tags.length === 0);
      for (const tag of tags) {
        const pill = document.createElement("span");
        pill.className = "card-tag-pill";
        pill.textContent = tag;
        els.scenarioPreviewTags.appendChild(pill);
      }
    }

    const descText = String(sc.description || "").trim();
    const openingText = String(sc.opening || "").trim();
    els.scenarioPreviewDesc.textContent = descText || "(No description)";
    els.scenarioPreviewOpening.textContent = openingText || "(No opening text)";
    els.scenarioPreviewModal.classList.remove("hidden");

    if (sc.summary_only) {
      const targetId = sc.id;
      ensureFullScenario(sc)
        .then((full) => {
          if (!state.previewScenario || state.previewScenario.id !== targetId) return;
          state.previewScenario = full;
          els.scenarioPreviewDesc.textContent = String(full.description || "").trim() || "(No description)";
          els.scenarioPreviewOpening.textContent = String(full.opening || "").trim() || "(No opening text)";
        })
        .catch(() => {});
    }
  }

  function closeScenarioPreview() {
    if (!els.scenarioPreviewModal) return;
    els.scenarioPreviewModal.classList.add("hidden");
    state.previewScenario = null;
  }

  function buildScenarioCardElement(sc) {
    const typeLabel = sc.scenario_type === "multiple_choice"
      ? "Multiple Choice"
      : sc.scenario_type === "character_creator"
      ? "Character Creator"
      : "Story";
    const summaryText = sc.scenario_type === "multiple_choice"
      ? (sc.choices || []).map((c) => `• ${c.label}`).join("  ") || "Multiple choices"
      : sc.scenario_type === "character_creator"
      ? `Character Creator (${sc.story_card_count ?? (sc.story_cards || []).length} Story Cards)`
      : sc.opening || "(No opening message)";

    const card = document.createElement("div");
    card.className = "home-card clickable";
    card.tabIndex = 0;
    card.setAttribute("role", "button");
    card.setAttribute("aria-label", `Preview scenario ${sc.name}`);
    card.onclick = () => openScenarioPreview(sc);
    card.addEventListener("keydown", (e) => {
      if (e.target === card && (e.key === "Enter" || e.key === " ")) {
        e.preventDefault();
        openScenarioPreview(sc);
      }
    });

    const head = document.createElement("div");
    head.className = "home-card-head";
    const title = document.createElement("div");
    title.className = "home-card-title";
    title.textContent = sc.name;
    const badge = document.createElement("span");
    badge.className = "home-card-badge";
    badge.textContent = typeLabel;
    head.append(title, badge);
    card.appendChild(head);

    const opening = document.createElement("div");
    opening.className = "home-card-desc";
    opening.textContent = sc.description || summaryText;

    let tagsEl = null;
    const scTags = Array.isArray(sc.tags) ? sc.tags : [];
    if (scTags.length > 0) {
      tagsEl = document.createElement("div");
      tagsEl.className = "card-tags";
      for (const tag of scTags) {
        const pill = document.createElement("button");
        pill.type = "button";
        pill.className = "card-tag-pill";
        if (state.homeTagFilters.some((t) => t.toLowerCase() === tag.toLowerCase())) {
          pill.classList.add("active");
        }
        pill.textContent = tag;
        pill.title = `Filter by "${tag}"`;
        pill.onclick = (e) => {
          e.stopPropagation();
          toggleHomeTagFilter(tag);
        };
        tagsEl.appendChild(pill);
      }
    }

    const actions = document.createElement("div");
    actions.className = "home-card-actions";

    const rightBtns = document.createElement("div");
    rightBtns.className = "home-card-btns";

    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "ghost-btn";
    editBtn.textContent = "Edit";
    editBtn.onclick = async (e) => {
      e.stopPropagation();
      editBtn.disabled = true;
      try {
        const full = await ensureFullScenario(sc);
        loadScenarioIntoEditor(full);
        openScenarioModal();
        els.scenarioNameInput.focus();
      } catch (err) {
        showError(err.message);
      } finally {
        editBtn.disabled = false;
      }
    };

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "ghost-btn del";
    delBtn.textContent = "Delete";
    delBtn.onclick = async (e) => {
      e.stopPropagation();
      if (!window.confirm(`Delete scenario "${sc.name || "Untitled Scenario"}"? This cannot be undone.`)) {
        return;
      }
      delBtn.disabled = true;
      try {
        await api(`/api/scenarios/${encodeURIComponent(sc.id)}`, { method: "DELETE" });
        if (state.editingScenarioId === sc.id) {
          resetScenarioForm();
        }
        await refreshScenariosList();
      } catch (err) {
        showError(err.message);
      } finally {
        delBtn.disabled = false;
      }
    };

    rightBtns.append(editBtn, delBtn);
    const playBtn = document.createElement("button");
    playBtn.type = "button";
    playBtn.className = "primary-btn home-card-play-btn";
    playBtn.textContent = "Play";
    playBtn.onclick = (e) => {
      e.stopPropagation();
      initiatePlayScenario(sc);
    };
    actions.append(playBtn, rightBtns);
    if (tagsEl) {
      card.append(opening, tagsEl, actions);
    } else {
      card.append(opening, actions);
    }
    return card;
  }

  function sortHomeItems(items, nameKey) {
    const arr = [...items];
    if (state.homeSort === "oldest") {
      arr.sort((a, b) => Number(a.updated_at || 0) - Number(b.updated_at || 0));
    } else if (state.homeSort === "name") {
      arr.sort((a, b) => String(a[nameKey] || "").localeCompare(String(b[nameKey] || "")));
    } else if (state.homeSort === "segments_desc") {
      arr.sort((a, b) => Number(b.segment_count || 0) - Number(a.segment_count || 0));
    } else if (state.homeSort === "segments_asc") {
      arr.sort((a, b) => Number(a.segment_count || 0) - Number(b.segment_count || 0));
    } else if (state.homeSort === "recently_played") {
      arr.sort((a, b) => {
        const aTime = a.last_played_at || 0;
        const bTime = b.last_played_at || 0;
        if (aTime === 0 && bTime !== 0) return 1;
        if (bTime === 0 && aTime !== 0) return -1;
        return bTime - aTime;
      });
    } else if (state.homeSort === "least_recently_played") {
      arr.sort((a, b) => {
        const aTime = a.last_played_at || 0;
        const bTime = b.last_played_at || 0;
        if (aTime === 0 && bTime !== 0) return 1;
        if (bTime === 0 && aTime !== 0) return -1;
        return aTime - bTime;
      });
    } else {
      arr.sort((a, b) => Number(b.updated_at || 0) - Number(a.updated_at || 0));
    }
    return arr;
  }

  function toggleHomeTagFilter(tag) {
    const lower = String(tag || "").trim().toLowerCase();
    if (!lower) return;
    const idx = state.homeTagFilters.findIndex((t) => t.toLowerCase() === lower);
    if (idx >= 0) {
      state.homeTagFilters.splice(idx, 1);
    } else {
      state.homeTagFilters.push(tag);
    }
    renderScenariosGrid();
  }

  function syncHomeTagFilterVisibility(hasTags = null) {
    if (!els.homeTagFilterWrap) return;
    const anyTags = hasTags !== null
      ? hasTags
      : state.scenarios.some((sc) => Array.isArray(sc.tags) && sc.tags.length > 0);
    els.homeTagFilterWrap.classList.toggle("hidden", state.homeTab !== "scenarios" || !anyTags);
  }

  function renderHomeTagFilterUI() {
    const counts = new Map();
    const displayMap = new Map();
    for (const sc of state.scenarios) {
      for (const rawTag of sc.tags || []) {
        const key = String(rawTag || "").trim().toLowerCase();
        if (!key) continue;
        counts.set(key, (counts.get(key) || 0) + 1);
        if (!displayMap.has(key)) displayMap.set(key, rawTag);
      }
    }
    syncHomeTagFilterVisibility(counts.size > 0);

    state.homeTagFilters = state.homeTagFilters.filter((t) => counts.has(t.toLowerCase()));
    const activeSet = new Set(state.homeTagFilters.map((t) => t.toLowerCase()));

    if (els.btnHomeTagFilter) {
      els.btnHomeTagFilter.classList.toggle("active", activeSet.size > 0);
      els.btnHomeTagFilter.title = activeSet.size > 0 ? `Tags (${activeSet.size} active)` : "Filter by tags";
      els.btnHomeTagFilter.setAttribute("aria-label", els.btnHomeTagFilter.title);
      const dot = els.btnHomeTagFilter.querySelector(".home-filter-dot");
      if (dot) dot.classList.toggle("hidden", activeSet.size === 0);
    }
    if (els.btnHomeTagClear) {
      els.btnHomeTagClear.classList.toggle("hidden", activeSet.size === 0);
    }

    if (els.homeTagPopoverList) {
      els.homeTagPopoverList.innerHTML = "";
      const sortedKeys = Array.from(counts.keys()).sort((a, b) => {
        const diff = (counts.get(b) || 0) - (counts.get(a) || 0);
        return diff !== 0 ? diff : a.localeCompare(b);
      });
      for (const key of sortedKeys) {
        const label = displayMap.get(key);
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = `home-tag-chip${activeSet.has(key) ? " active" : ""}`;
        chip.textContent = `${label} (${counts.get(key)})`;
        chip.onclick = (e) => {
          e.stopPropagation();
          toggleHomeTagFilter(label);
        };
        els.homeTagPopoverList.appendChild(chip);
      }
    }

    if (els.homeActiveTags) {
      els.homeActiveTags.innerHTML = "";
      if (state.homeTagFilters.length === 0) {
        els.homeActiveTags.classList.add("hidden");
      } else {
        els.homeActiveTags.classList.remove("hidden");
        for (const tag of state.homeTagFilters) {
          const chip = document.createElement("button");
          chip.type = "button";
          chip.className = "home-tag-chip active";
          chip.textContent = `${tag} ×`;
          chip.title = `Remove "${tag}" filter`;
          chip.onclick = () => toggleHomeTagFilter(tag);
          els.homeActiveTags.appendChild(chip);
        }
      }
    }
  }

  function renderScenariosGrid() {
    if (state.homeTab !== "scenarios") {
      state.scenariosGridDirty = true;
      return;
    }
    state.scenariosGridDirty = false;
    renderHomeTagFilterUI();
    els.homeScenariosGrid.innerHTML = "";
    if (state.scenarios.length === 0) {
      const e2 = document.createElement("div");
      e2.className = "empty-state";
      e2.textContent = "No scenarios yet. Click + Create Scenario or Import!";
      els.homeScenariosGrid.appendChild(e2);
      return;
    }

    const activeLower = state.homeTagFilters.map((t) => t.toLowerCase());
    const filteredScenarios = sortHomeItems(
      state.scenarios.filter((sc) => {
        if (activeLower.length > 0) {
          const scTagSet = new Set((sc.tags || []).map((t) => String(t).toLowerCase()));
          if (!activeLower.every((req) => scTagSet.has(req))) return false;
        }
        const typeLabel =
          sc.scenario_type === "multiple_choice"
            ? "Multiple Choice"
            : sc.scenario_type === "character_creator"
            ? "Character Creator"
            : "Story";
        const choicesText = (sc.choices || [])
          .map((c) => `${c.label || ""} ${c.description || ""}`)
          .join(" ");
        return matchesHomeSearch(
          [sc.name, sc.description, sc.opening, typeLabel, choicesText, ...(sc.tags || [])],
          state.homeSearch
        );
      }),
      "name"
    );
    if (filteredScenarios.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      const tagSummary = state.homeTagFilters.join(", ");
      empty.textContent = activeLower.length > 0 && state.homeSearch.trim()
        ? `No scenarios with tags (${tagSummary}) match "${state.homeSearch.trim()}".`
        : activeLower.length > 0
        ? `No scenarios have all selected tags (${tagSummary}).`
        : `No scenarios match "${state.homeSearch.trim()}".`;
      els.homeScenariosGrid.appendChild(empty);
      return;
    }

    const frag = document.createDocumentFragment();
    for (const sc of filteredScenarios) {
      frag.appendChild(buildScenarioCardElement(sc));
    }
    els.homeScenariosGrid.appendChild(frag);
  }

  async function refreshScenariosList() {
    const data = await api("/api/scenarios");
    state.scenarios = data.scenarios || [];
    if (data.default_ai_instructions) {
      state.defaultAiInstructions = data.default_ai_instructions;
    }
    renderScenariosGrid();
  }

  async function refreshScriptsList() {
    const data = await api("/api/scripts");
    state.scripts = data.scripts || [];
    renderStoryScriptsPanel();
    renderScenarioScriptsPanel();
  }

  async function saveScenarioForm() {
    const name = els.scenarioNameInput.value.trim();
    const scenarioType = els.scenarioTypeSelect.value;
    const opening = els.scenarioOpeningInput.value.trim();
    if (!name) {
      showScenarioError("Please enter a scenario name.");
      return null;
    }
    if (scenarioType === "multiple_choice" && state.editingScenarioChoices.length === 0) {
      showScenarioError("Add at least one choice for Multiple Choice scenarios.");
      return null;
    }
    showScenarioError("");

    const payload = {
      name,
      description: els.scenarioDescriptionInput ? els.scenarioDescriptionInput.value.trim() : "",
      scenario_type: scenarioType,
      opening,
      choices: state.editingScenarioChoices,
      ai_instructions: els.scenarioAiInstructions.value.trim(),
      story_summary: els.scenarioStorySummary.value.trim(),
      plot_essentials: els.scenarioPlotEssentials.value.trim(),
      authors_note: els.scenarioAuthorsNote.value.trim(),
      third_person: els.scenarioThirdPerson.checked,
      character_name: els.scenarioCharacterName.value.trim(),
      tags: parseScenarioTagsInput(els.scenarioTagsInput?.value || ""),
      story_cards: state.editingScenarioCards,
      builtin_script: state.editingScenarioBuiltinScript,
      attached_scripts: state.editingScenarioAttachedScripts,
      scripts_overridden: Boolean(state.editingScenarioScriptsOverridden),
    };

    let data;
    if (state.editingScenarioId) {
      data = await api(
        `/api/scenarios/${encodeURIComponent(state.editingScenarioId)}`,
        {
          method: "PATCH",
          body: JSON.stringify(payload),
        }
      );
    } else {
      data = await api("/api/scenarios", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    }
    resetScenarioForm();
    await refreshScenariosList();
    return data.scenario;
  }

  function resolveChoiceChain(sc, choicePath = [], selectedLeafId = null) {
    const chain = [];
    let level = sc.choices || [];
    for (const cid of choicePath || []) {
      const found = level.find((c) => c.id === cid);
      if (!found) break;
      chain.push(found);
      level = found.choices || [];
    }
    let activeChoice = null;
    if (selectedLeafId) {
      const leaf = level.find((c) => c.id === selectedLeafId);
      if (leaf && !(leaf.choices && leaf.choices.length)) {
        activeChoice = leaf;
      }
    }
    if (!activeChoice && level.length > 0) {
      const firstLeaf = level.find((c) => !(c.choices && c.choices.length));
      if (firstLeaf) activeChoice = firstLeaf;
    }
    const effectiveChain = activeChoice ? [...chain, activeChoice] : [...chain];
    return { chain, currentOptions: level, activeChoice, effectiveChain };
  }

  function applyPlaceholdersToText(text, answers) {
    if (!text || !answers) return text || "";
    const re = /\$\{([^{}]+)\}/g;
    let current = String(text);
    let sentinel = "\u0000PH_OPEN\u0000";
    while (current.includes(sentinel)) {
      sentinel = `\u0000PH_${sentinel.length}\u0000`;
    }
    const maxLen = Math.max(65536, current.length * 4);
    for (let pass = 0; pass < 12; pass += 1) {
      const updated = current.replace(re, (match, key) => {
        if (
          Object.prototype.hasOwnProperty.call(answers, key) &&
          answers[key] !== null &&
          answers[key] !== undefined &&
          String(answers[key]) !== ""
        ) {
          return String(answers[key]).replaceAll("${", sentinel);
        }
        return match;
      });
      if (updated === current) break;
      if (updated.length > maxLen) {
        current = updated.slice(0, maxLen);
        break;
      }
      current = updated;
    }
    return current.replaceAll(sentinel, "${");
  }

  function extractScenarioPlaceholderKeys(sc, choiceInput = null, answers = null) {
    const chain = Array.isArray(choiceInput)
      ? choiceInput
      : choiceInput
      ? [choiceInput]
      : [];
    const texts = [
      sc.opening,
      sc.ai_instructions,
      sc.story_summary,
      sc.plot_essentials,
      sc.authors_note,
      sc.character_name,
    ];
    for (const ch of chain) {
      texts.push(
        ch.opening,
        ch.description,
        ch.plot_essentials,
        ch.ai_instructions,
        ch.story_summary,
        ch.authors_note,
        ch.character_name
      );
      for (const c of ch.story_cards || []) {
        texts.push(c.title, c.keys, c.entry);
      }
    }
    for (const c of sc.story_cards || []) {
      texts.push(c.title, c.keys, c.entry);
    }
    const seen = new Set();
    const keys = [];
    const re = /\$\{([^{}]+)\}/g;
    for (const rawText of texts) {
      if (!rawText) continue;
      const t = answers ? applyPlaceholdersToText(rawText, answers) : rawText;
      re.lastIndex = 0;
      let m;
      while ((m = re.exec(t)) !== null) {
        if (!seen.has(m[1])) {
          seen.add(m[1]);
          keys.push(m[1]);
        }
      }
    }
    return keys;
  }

  function getCharacterCreatorSteps(sc, ps) {
    const allCards = sc.story_cards || [];
    const ccFlagged = allCards.filter((c) => c.use_for_character_creation);
    const selectableCards = ccFlagged.length > 0 ? ccFlagged : allCards;

    const catMap = new Map();
    for (const c of selectableCards) {
      const rawCat = (c.card_type || "Custom").trim();
      const catLabel = rawCat ? rawCat.charAt(0).toUpperCase() + rawCat.slice(1) : "Custom";
      if (!catMap.has(catLabel)) catMap.set(catLabel, []);
      catMap.get(catLabel).push(c);
    }

    const steps = [{ kind: "name" }, { kind: "gender" }];
    for (const [category, cards] of catMap.entries()) {
      steps.push({ kind: "category", category, cards });
    }
    const extraKeys = extractScenarioPlaceholderKeys(sc, null).filter(
      (k) => k !== "character.name" && k !== "character.gender"
    );
    if (extraKeys.length > 0) {
      steps.push({ kind: "placeholders", keys: extraKeys });
    }
    return steps;
  }

  const SCRIPT_PILL_META = {
    "native-chronicle": { label: "⏳ Chronicle", title: "Chronicle (native living time, obligations, Inner Self++ & Auto-Cards++)" },
    "community-inner-self": { label: "🎭 Inner Self", title: "Inner Self (NPC memory, goals & self-reflection)" },
    "community-auto-cards": { label: "✨ Auto-Cards", title: "Auto-Cards (auto-create & update Story Cards)" },
    "community-living-characters": { label: "🍀 Living Characters", title: "Living Characters (autonomous NPC social lives & relationships)" },
    "community-lola-ac": { label: "🌐 LoLa + AC", title: "Localized Languages + Auto-Cards" },
    "community-sce": { label: "📇 SCE", title: "Story Card Extension (context-aware recall & timed events)" },
    "community-toolbox": { label: "🧰 Toolbox", title: "Toolbox (utility commands & prompt load order)" },
    "community-mms-v5": { label: "⚙️ MMSv5", title: "Master Merged Script V5 (17-script bundle, configure via Control Panel card)" },
  };

  function getScriptPillMeta(scriptId) {
    if (SCRIPT_PILL_META[scriptId]) return SCRIPT_PILL_META[scriptId];
    const found = (state.scripts || []).find((s) => s.id === scriptId);
    const label = found && found.name ? found.name : scriptId;
    const title = found && found.description ? found.description : label;
    return { label, title };
  }

  function buildSetupScriptPills(sc) {
    const attached = Array.isArray(sc && sc.attached_scripts) ? sc.attached_scripts : [];
    if (!attached.length) {
      return [
        { script_id: "community-inner-self", ...SCRIPT_PILL_META["community-inner-self"], enabled: false, optional: true },
        { script_id: "community-auto-cards", ...SCRIPT_PILL_META["community-auto-cards"], enabled: false, optional: true },
        { script_id: "native-chronicle", ...SCRIPT_PILL_META["native-chronicle"], enabled: false, optional: true },
      ];
    }
    const pills = [];
    const seen = new Set();
    const pushPill = (scriptId, enabled, optional = false) => {
      if (!scriptId || seen.has(scriptId)) return;
      seen.add(scriptId);
      const meta = getScriptPillMeta(scriptId);
      pills.push({ script_id: scriptId, label: meta.label, title: meta.title, enabled: Boolean(enabled), optional: Boolean(optional) });
    };
    for (const item of attached) {
      const sid = item && item.script_id ? String(item.script_id) : "";
      if (!sid) continue;
      const en = item.enabled !== false;
      if (sid === "community-inner-self-ac") {
        pushPill("community-inner-self", en);
        pushPill("community-auto-cards", en);
      } else {
        pushPill(sid, en);
      }
    }
    if (!seen.has("native-chronicle")) {
      pushPill("native-chronicle", false, true);
    }
    return pills;
  }

  function serializeSetupScriptPills(pills) {
    if (!Array.isArray(pills)) return null;
    const hasAttached = pills.some((p) => !p.optional);
    const hasIs = pills.some((p) => p.script_id === "community-inner-self" && p.enabled);
    const hasAc = pills.some((p) => p.script_id === "community-auto-cards" && p.enabled);
    const out = [];
    const seen = new Set();
    for (const p of pills) {
      if (p.optional && !p.enabled) continue;
      if (seen.has(p.script_id)) continue;
      if (p.script_id === "community-inner-self" && !p.enabled && hasAc) continue;
      if (p.script_id === "community-auto-cards" && !p.enabled && hasIs) continue;
      seen.add(p.script_id);
      if (p.script_id === "community-inner-self" && hasIs && hasAc) {
        out.push({ script_id: "community-inner-self-ac", enabled: true });
        seen.add("community-auto-cards");
      } else if (p.script_id === "community-auto-cards" && hasIs && hasAc) {
        continue;
      } else {
        out.push({ script_id: p.script_id, enabled: Boolean(p.enabled) });
      }
    }
    if (!hasAttached && !out.length) return null;
    return out;
  }

  function syncPlaySetupScriptPills(ps) {
    if (!ps) return;
    const pillsWrap = els.playSetupModal && els.playSetupModal.querySelector(".play-setup-script-pills");
    if (!pillsWrap || !Array.isArray(ps.scriptPills)) return;
    pillsWrap.innerHTML = "";
    for (const p of ps.scriptPills) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "setup-pill-btn" + (p.enabled ? " active" : "");
      btn.setAttribute("aria-pressed", String(Boolean(p.enabled)));
      btn.title = p.title || p.label;
      btn.textContent = p.label;
      btn.addEventListener("click", () => {
        p.enabled = !p.enabled;
        if (p.enabled) {
          disableConflictingScripts(ps.scriptPills, p.script_id);
        }
        ps.enableInnerSelf = ps.scriptPills.some((x) => x.script_id === "community-inner-self" && x.enabled);
        ps.enableAutoCards = ps.scriptPills.some((x) => x.script_id === "community-auto-cards" && x.enabled);
        syncPlaySetupScriptPills(ps);
      });
      pillsWrap.appendChild(btn);
    }
  }

  function renderPlaySetupModal() {
    const ps = state.playSetup;
    if (!ps) return;
    const sc = ps.scenario;
    els.playSetupTitle.textContent = sc.name;
    els.playSetupBody.innerHTML = "";
    syncPlaySetupScriptPills(ps);

    if (sc.scenario_type === "character_creator") {
      if (ps.ccPhase === "gate") {
        els.playSetupSubtitle.textContent = "Choose One...";
        els.btnBackPlaySetup.classList.add("hidden");
        els.btnNextPlaySetup.classList.add("hidden");
        els.btnConfirmPlaySetup.classList.add("hidden");

        const gate = document.createElement("div");
        gate.className = "cc-gate-choices";

        const qsBtn = document.createElement("button");
        qsBtn.type = "button";
        qsBtn.className = "cc-gate-btn";
        qsBtn.innerHTML =
          "<strong>⚡ Quickstart</strong><span>Jump right in with a randomly generated Name, Gender, and Story Card combination.</span>";
        qsBtn.onclick = async () => {
          qsBtn.disabled = true;
          try {
            await startStoryFromScenario(sc.id, {
              quickstart: true,
              autoGenerate: true,
              enableInnerSelf: Boolean(ps.enableInnerSelf),
              enableAutoCards: Boolean(ps.enableAutoCards),
              attachedScripts: serializeSetupScriptPills(ps.scriptPills),
            });
          } finally {
            qsBtn.disabled = false;
          }
        };

        const ccBtn = document.createElement("button");
        ccBtn.type = "button";
        ccBtn.className = "cc-gate-btn";
        ccBtn.innerHTML =
          "<strong>🧬 Create a Character</strong><span>Walk step-by-step through Name, Gender, and each character category.</span>";
        ccBtn.onclick = () => {
          ps.ccPhase = "wizard";
          ps.ccStep = 0;
          renderPlaySetupModal();
        };

        gate.append(qsBtn, ccBtn);
        els.playSetupBody.appendChild(gate);
        return;
      }

      const steps = getCharacterCreatorSteps(sc, ps);
      ps.ccStep = Math.max(0, Math.min(steps.length - 1, ps.ccStep || 0));
      const step = steps[ps.ccStep];
      const isLast = ps.ccStep === steps.length - 1;

      els.playSetupSubtitle.textContent = `Step ${ps.ccStep + 1} of ${steps.length}`;
      els.btnBackPlaySetup.classList.remove("hidden");
      els.btnNextPlaySetup.classList.toggle("hidden", isLast);
      els.btnConfirmPlaySetup.classList.toggle("hidden", !isLast);

      if (step.kind === "name") {
        const field = document.createElement("div");
        field.className = "form-field";
        const lbl = document.createElement("label");
        lbl.className = "field-label";
        lbl.textContent = "What is your character's name?";
        const inp = document.createElement("input");
        inp.type = "text";
        inp.value = ps.answers["character.name"] || "";
        inp.placeholder = "Enter character name...";
        inp.oninput = () => {
          ps.answers["character.name"] = inp.value;
        };
        inp.onkeydown = (e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            ps.ccStep += 1;
            renderPlaySetupModal();
          }
        };
        field.append(lbl, inp);
        els.playSetupBody.appendChild(field);
        setTimeout(() => inp.focus(), 0);
      } else if (step.kind === "gender") {
        const who = (ps.answers["character.name"] || "").trim();
        const field = document.createElement("div");
        field.className = "form-field";
        const lbl = document.createElement("label");
        lbl.className = "field-label";
        lbl.textContent = who ? `${who}, what is your gender?` : "What is your gender?";
        const row = document.createElement("div");
        row.className = "cc-gender-row";

        const currentGender = ps.answers["character.gender"] || "";
        const presetBtns = [];
        for (const preset of ["Male", "Female"]) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "chip-btn" + (currentGender === preset ? " active" : "");
          btn.textContent = preset;
          btn.onclick = () => {
            ps.answers["character.gender"] = preset;
            renderPlaySetupModal();
          };
          presetBtns.push({ preset, btn });
          row.appendChild(btn);
        }
        const customInp = document.createElement("input");
        customInp.type = "text";
        customInp.style.flex = "1";
        customInp.placeholder = "Custom...";
        customInp.value = currentGender !== "Male" && currentGender !== "Female" ? currentGender : "";
        customInp.oninput = () => {
          ps.answers["character.gender"] = customInp.value;
          const trimmed = customInp.value.trim();
          presetBtns.forEach(({ preset, btn }) => {
            btn.classList.toggle("active", trimmed === preset);
          });
        };
        row.appendChild(customInp);
        field.append(lbl, row);
        els.playSetupBody.appendChild(field);
      } else if (step.kind === "category") {
        const hdr = document.createElement("label");
        hdr.className = "field-label";
        hdr.textContent = `Choose ${step.category} (${step.cards.length} options)`;
        els.playSetupBody.appendChild(hdr);

        const searchInp = document.createElement("input");
        searchInp.type = "text";
        searchInp.placeholder = `Search ${step.category}...`;
        searchInp.value = ps.ccSearch || "";
        els.playSetupBody.appendChild(searchInp);

        const grid = document.createElement("div");
        grid.className = "cc-cards-grid";

        const renderGrid = () => {
          grid.innerHTML = "";
          const selectedInCat = ps.ccByCategory[step.category] || null;
          const q = (ps.ccSearch || "").trim().toLowerCase();
          const list = step.cards.filter((c) => {
            if (!q) return true;
            return (
              (c.title || "").toLowerCase().includes(q) ||
              (c.description || "").toLowerCase().includes(q) ||
              (c.entry || "").toLowerCase().includes(q)
            );
          });
          for (const card of list) {
            const picked = selectedInCat === card.id;
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "cc-option-card" + (picked ? " selected" : "");

            const head = document.createElement("div");
            head.className = "cc-option-head";
            const t = document.createElement("span");
            t.textContent = card.title || "Option";
            const check = document.createElement("span");
            check.textContent = picked ? "✓" : "";
            head.append(t, check);

            const body = document.createElement("div");
            body.className = "cc-card-entry";
            body.textContent = (card.description || card.entry || "").trim();

            btn.append(head, body);
            btn.onclick = () => {
              if (picked) {
                delete ps.ccByCategory[step.category];
              } else {
                ps.ccByCategory[step.category] = card.id;
              }
              ps.selectedCardIds = new Set(Object.values(ps.ccByCategory).filter(Boolean));
              renderGrid();
            };
            grid.appendChild(btn);
          }
          if (list.length === 0) {
            const noMatch = document.createElement("div");
            noMatch.className = "cards-help";
            noMatch.textContent = "No matching options in this category.";
            grid.appendChild(noMatch);
          }
        };

        searchInp.oninput = () => {
          ps.ccSearch = searchInp.value;
          renderGrid();
        };
        renderGrid();
        els.playSetupBody.appendChild(grid);
      } else if (step.kind === "placeholders") {
        for (const key of step.keys) {
          const field = document.createElement("div");
          field.className = "form-field";
          const label = document.createElement("label");
          label.className = "field-label";
          label.textContent = key;
          const inp = document.createElement("input");
          inp.type = "text";
          inp.value = ps.answers[key] || "";
          inp.placeholder = key;
          inp.oninput = () => {
            ps.answers[key] = inp.value;
          };
          field.append(label, inp);
          els.playSetupBody.appendChild(field);
        }
      }
      return;
    }
  }

  function getChatSetupPlaceholderKeys(cs) {
    if (!cs) return [];
    const sc = cs.scenario;
    const answers = cs.answers || {};
    const mcState =
      sc.scenario_type === "multiple_choice" && cs.choiceId
        ? resolveChoiceChain(sc, cs.choicePath || [], cs.choiceId)
        : null;
    const placeholderChain = mcState ? mcState.effectiveChain : [];
    const keys = extractScenarioPlaceholderKeys(sc, placeholderChain, answers).filter(
      (k) => !Object.prototype.hasOwnProperty.call(answers, k)
    );
    if (
      sc.third_person &&
      !sc.character_name &&
      !Object.prototype.hasOwnProperty.call(answers, "character.name") &&
      !keys.includes("character.name")
    ) {
      keys.push("character.name");
    }
    return keys;
  }

  function getChatSetupCurrentQuestion(cs) {
    if (!cs) return null;
    const sc = cs.scenario;
    if (sc.scenario_type === "multiple_choice" && !cs.choiceId) {
      const mc = resolveChoiceChain(sc, cs.choicePath || [], null);
      if (mc.currentOptions.length > 0) {
        const parent = mc.chain.length > 0 ? mc.chain[mc.chain.length - 1] : null;
        return {
          kind: "choice",
          prompt: parent ? parent.label || "Choose an option" : "Choose your path",
          description: parent ? parent.description || "" : "",
          options: mc.currentOptions,
        };
      }
    }
    const keys = getChatSetupPlaceholderKeys(cs);
    if (keys.length > 0) {
      const key = keys[0];
      const prompt = key === "character.name" ? "Enter your character's name..." : key;
      return {
        kind: "placeholder",
        key,
        prompt,
      };
    }
    return null;
  }

  function renderChatSetupFeed() {
    const cs = state.chatSetup;
    if (!cs) return;
    const feed = els.storyFeed;
    feed.innerHTML = "";

    const stage = document.createElement("div");
    stage.className = "chat-setup-stage";

    const q = getChatSetupCurrentQuestion(cs);
    if (cs.starting) {
      const title = document.createElement("div");
      title.className = "chat-setup-prompt-title";
      title.textContent = "Starting your adventure...";
      stage.appendChild(title);
      feed.appendChild(stage);
      return;
    }

    let focusTarget = null;
    if (q) {
      const title = document.createElement("div");
      title.className = "chat-setup-prompt-title";
      title.textContent = q.prompt;
      stage.appendChild(title);

      if (q.description) {
        const desc = document.createElement("div");
        desc.className = "chat-setup-prompt-desc";
        desc.textContent = q.description;
        stage.appendChild(desc);
      }

      if (q.kind === "choice") {
        const optsWrap = document.createElement("div");
        optsWrap.className = "chat-setup-options";
        const levelKey = cs.choicePath.join("/") || "root";
        const prevSelectedId = (cs.selectedByLevel || {})[levelKey];
        q.options.forEach((ch) => {
          const hasKids = Array.isArray(ch.choices) && ch.choices.length > 0;
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "choice-pick-btn" + (ch.id === prevSelectedId ? " selected" : "");
          const head = document.createElement("div");
          head.className = "choice-pick-head";
          const lbl = document.createElement("strong");
          lbl.textContent = ch.label || "Option";
          head.appendChild(lbl);
          if (hasKids) {
            const pill = document.createElement("span");
            pill.className = "choice-branch-pill";
            pill.textContent = `${ch.choices.length} options ›`;
            head.appendChild(pill);
          }
          btn.appendChild(head);
          const previewText = (ch.description || ch.opening || "").trim();
          if (previewText) {
            const preview = document.createElement("span");
            preview.className = "cc-card-entry";
            preview.textContent = previewText.slice(0, 140);
            btn.appendChild(preview);
          }
          btn.addEventListener("click", () => selectChatSetupChoice(ch));
          optsWrap.appendChild(btn);
        });
        stage.appendChild(optsWrap);

        if ((cs.historyStack || []).length > 0) {
          const navRow = document.createElement("div");
          navRow.className = "chat-setup-nav-row";
          const backBtn = document.createElement("button");
          backBtn.type = "button";
          backBtn.className = "secondary-btn";
          backBtn.textContent = "← Back";
          backBtn.addEventListener("click", stepBackChatSetup);
          navRow.appendChild(backBtn);
          stage.appendChild(navRow);
        }
      } else {
        const inp = document.createElement("input");
        inp.type = "text";
        inp.className = "chat-setup-input";
        inp.placeholder = "Type here...";
        inp.autocomplete = "off";
        inp.value = cs.answers[q.key] || "";

        const navRow = document.createElement("div");
        navRow.className = "chat-setup-nav-row";

        if ((cs.historyStack || []).length > 0) {
          const backBtn = document.createElement("button");
          backBtn.type = "button";
          backBtn.className = "secondary-btn";
          backBtn.textContent = "← Back";
          backBtn.addEventListener("click", stepBackChatSetup);
          navRow.appendChild(backBtn);
        }

        const nextBtn = document.createElement("button");
        nextBtn.type = "button";
        nextBtn.className = "secondary-btn";
        nextBtn.textContent = "Next →";

        inp.addEventListener("input", () => {
          cs.answers[q.key] = inp.value;
        });
        inp.addEventListener("keydown", (e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            submitChatSetupAnswer(inp.value);
          }
        });
        nextBtn.addEventListener("click", () => {
          submitChatSetupAnswer(inp.value);
        });

        navRow.appendChild(nextBtn);
        stage.append(inp, navRow);
        focusTarget = inp;
      }
    }

    const footer = document.createElement("div");
    footer.className = "chat-setup-footer-actions";

    const pillsWrap = document.createElement("div");
    pillsWrap.className = "play-setup-script-pills";
    pillsWrap.setAttribute("role", "group");
    pillsWrap.setAttribute("aria-label", "Scenario Scripts");

    const syncScriptPill = (btn, label, active) => {
      btn.className = "setup-pill-btn" + (active ? " active" : "");
      btn.setAttribute("aria-pressed", String(Boolean(active)));
      btn.textContent = label;
    };

    const keepInputFocus = (btn) => {
      const preventBlur = (e) => {
        if (focusTarget) e.preventDefault();
      };
      btn.addEventListener("pointerdown", preventBlur);
      btn.addEventListener("mousedown", preventBlur);
    };

    const pillButtons = [];
    const syncAllSetupPills = () => {
      for (const entry of pillButtons) {
        syncScriptPill(entry.btn, entry.pill.label, entry.pill.enabled);
      }
    };
    const scriptPills = Array.isArray(cs.scriptPills) ? cs.scriptPills : buildSetupScriptPills(cs.scenario);
    cs.scriptPills = scriptPills;
    for (const pill of scriptPills) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.title = pill.title || pill.label;
      syncScriptPill(btn, pill.label, pill.enabled);
      keepInputFocus(btn);
      btn.addEventListener("click", () => {
        if (cs.starting) return;
        pill.enabled = !pill.enabled;
        if (pill.enabled) {
          disableConflictingScripts(scriptPills, pill.script_id);
        }
        cs.enableInnerSelf = scriptPills.some((x) => x.script_id === "community-inner-self" && x.enabled);
        cs.enableAutoCards = scriptPills.some((x) => x.script_id === "community-auto-cards" && x.enabled);
        syncAllSetupPills();
        if (focusTarget && document.activeElement !== focusTarget) {
          focusTarget.focus({ preventScroll: true });
        }
      });
      pillButtons.push({ btn, pill });
      pillsWrap.appendChild(btn);
    }
    footer.appendChild(pillsWrap);

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "ghost-btn small-btn";
    cancelBtn.textContent = "Cancel";
    cancelBtn.addEventListener("click", cancelChatSetup);
    footer.appendChild(cancelBtn);

    stage.appendChild(footer);
    feed.appendChild(stage);
    updateControlsState();
    if (focusTarget) {
      focusTarget.focus({ preventScroll: true });
    }
  }

  async function advanceChatSetupOrStart(cs) {
    let nextQ = getChatSetupCurrentQuestion(cs);
    let hops = 0;
    while (nextQ && nextQ.kind === "choice" && nextQ.options.length === 1 && hops++ < 50) {
      const onlyChoice = nextQ.options[0];
      const hasKids = Array.isArray(onlyChoice.choices) && onlyChoice.choices.length > 0;
      if (hasKids) {
        cs.choicePath = [...cs.choicePath, onlyChoice.id];
      } else {
        cs.choiceId = onlyChoice.id;
        cs.placeholderIndex = 0;
      }
      nextQ = getChatSetupCurrentQuestion(cs);
    }
    if (nextQ) {
      renderChatSetupFeed();
      return;
    }
    cs.starting = true;
    renderChatSetupFeed();
    try {
      await startStoryFromScenario(cs.scenario.id, {
        choiceId: cs.choiceId,
        choicePath: cs.choicePath,
        placeholderAnswers: cs.answers,
        enableInnerSelf: cs.enableInnerSelf,
        enableAutoCards: cs.enableAutoCards,
        attachedScripts: serializeSetupScriptPills(cs.scriptPills),
      });
    } catch (err) {
      if (state.chatSetup === cs) {
        cs.starting = false;
        renderChatSetupFeed();
      }
      showError(err.message);
    }
  }

  async function selectChatSetupChoice(ch) {
    const cs = state.chatSetup;
    if (!cs || cs.starting) return;
    const q = getChatSetupCurrentQuestion(cs);
    if (!q || q.kind !== "choice") return;

    cs.historyStack.push({
      choicePath: [...cs.choicePath],
      choiceId: cs.choiceId,
      placeholderIndex: cs.placeholderIndex,
      answers: { ...cs.answers },
    });

    const hasKids = Array.isArray(ch.choices) && ch.choices.length > 0;
    if (!cs.selectedByLevel) cs.selectedByLevel = {};
    cs.selectedByLevel[cs.choicePath.join("/") || "root"] = ch.id;
    if (hasKids) {
      cs.choicePath = [...cs.choicePath, ch.id];
    } else {
      cs.choiceId = ch.id;
      cs.placeholderIndex = 0;
    }
    await advanceChatSetupOrStart(cs);
  }

  async function submitChatSetupAnswer(rawText) {
    const cs = state.chatSetup;
    if (!cs || cs.starting) return;
    const val = String(rawText || "").trim();
    const q = getChatSetupCurrentQuestion(cs);
    if (!q || q.kind !== "placeholder") return;

    cs.historyStack.push({
      choicePath: [...cs.choicePath],
      choiceId: cs.choiceId,
      placeholderIndex: cs.placeholderIndex,
      answers: { ...cs.answers },
    });
    cs.answers[q.key] = val;
    cs.placeholderIndex += 1;
    await advanceChatSetupOrStart(cs);
  }

  function stepBackChatSetup() {
    const cs = state.chatSetup;
    if (!cs || cs.starting || !cs.historyStack.length) return;
    const prev = cs.historyStack.pop();
    cs.choicePath = prev.choicePath;
    cs.choiceId = prev.choiceId;
    cs.placeholderIndex = prev.placeholderIndex;
    cs.answers = prev.answers ? { ...prev.answers } : {};
    renderChatSetupFeed();
  }

  function cancelChatSetup() {
    state.chatSetup = null;
    setActiveView("home");
  }

  async function initiatePlayScenario(sc) {
    try {
      sc = await ensureFullScenario(sc);
    } catch (err) {
      showError(err.message);
      return;
    }
    const keys = extractScenarioPlaceholderKeys(sc);
    const needsThirdPersonName = Boolean(sc.third_person && !sc.character_name && !keys.includes("character.name"));
    const needsSetup =
      sc.scenario_type === "multiple_choice" ||
      sc.scenario_type === "character_creator" ||
      keys.length > 0 ||
      needsThirdPersonName;

    if (!needsSetup) {
      await startStoryFromScenario(sc.id);
      return;
    }

    const scriptPills = buildSetupScriptPills(sc);
    const preInnerSelf = scriptPills.some((x) => x.script_id === "community-inner-self" && x.enabled);
    const preAutoCards = scriptPills.some((x) => x.script_id === "community-auto-cards" && x.enabled);

    if (sc.scenario_type !== "character_creator") {
      abortActiveStream();
      await flushPendingAdventureSave();
      state.currentStory = null;
      state.playSetup = null;
      els.playSetupModal.classList.add("hidden");
      closeScenarioModal();
      state.chatSetup = {
        scenario: sc,
        choicePath: [],
        choiceId: null,
        answers: {},
        placeholderIndex: 0,
        historyStack: [],
        scriptPills,
        enableInnerSelf: preInnerSelf,
        enableAutoCards: preAutoCards,
        starting: false,
      };
      setActiveView("play");
      await advanceChatSetupOrStart(state.chatSetup);
      return;
    }

    state.playSetup = {
      scenario: sc,
      choicePath: [],
      choiceId: null,
      selectedCardIds: new Set(),
      answers: {},
      ccPhase: "gate",
      ccStep: 0,
      ccByCategory: {},
      ccSearch: "",
      scriptPills,
      enableInnerSelf: preInnerSelf,
      enableAutoCards: preAutoCards,
    };
    renderPlaySetupModal();
    els.playSetupModal.classList.remove("hidden");
  }

  function resetTransientStoryUI() {
    els.retryChangesBar.classList.add("hidden");
    els.retryChangesInput.value = "";
    els.storyCardsSearch.value = "";
    els.storyCardsTypeFilter.value = "";
    state.activeToolbarSegmentId = null;
    state.inlineEditRange = null;
    state.chronicleData = null;
    state.chronicleUpdating = false;
    state.chronicleError = "";
    state.chronicleEditingObId = null;
    state.chronicleWatchToken += 1;
    if (els.drawerChronicle) els.drawerChronicle.classList.add("hidden");
    syncChroniclePill();
    renderSegmentActionBar();
  }

  async function startStoryFromScenario(
    scenarioId,
    {
      choiceId = null,
      choicePath = null,
      placeholderAnswers = null,
      selectedCardIds = null,
      quickstart = false,
      autoGenerate = false,
      enableInnerSelf = false,
      enableAutoCards = false,
      attachedScripts = null,
    } = {}
  ) {
    cancelPendingStoryLoad();
    abortActiveStream();
    await flushPendingAdventureSave();
    const payload = {
      scenario_id: scenarioId,
      choice_id: choiceId,
      choice_path: choicePath,
      placeholder_answers: placeholderAnswers,
      selected_card_ids: selectedCardIds,
      quickstart,
    };
    if (Array.isArray(attachedScripts)) {
      payload.attached_scripts = attachedScripts;
    } else {
      payload.enable_inner_self = Boolean(enableInnerSelf);
      payload.enable_auto_cards = Boolean(enableAutoCards);
    }
    const data = await api("/api/stories", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (enableInnerSelf || enableAutoCards) {
      await refreshScriptsList();
    }
    state.chatSetup = null;
    state.currentStory = data.story;
    state.editingSegmentId = null;
    resetTransientStoryUI();

    populateSettingsPanel();
    updateModeUI();
    renderStoryFeed();
    await refreshStoriesList();
    setActiveView("play");
    closeScenarioModal();
    els.playSetupModal.classList.add("hidden");
    scrollFeedToBottom();
    if (isChronicleAttachedToStory(state.currentStory)) {
      if (data.chronicle_updating) {
        watchChronicleUpdate(state.currentStory.id);
      } else {
        refreshChronicle({ storyId: state.currentStory.id }).catch(() => {});
      }
    }
    syncChroniclePill();
    els.playerInput.focus();

    if (autoGenerate && state.llmReady) {
      await streamGenerate({});
    }
  }

  function getSectionCategoryColor(label) {
    const lower = String(label || "").toLowerCase();
    if (lower.includes("system") || lower.includes("instructions")) return "#7aa2f7";
    if (lower.includes("memory")) return "#66c284";
    if (lower.includes("card")) return "#a992e2";
    if (lower.includes("plot") || lower.includes("summary") || lower.includes("note")) return "#d99b52";
    if (lower.includes("history") || lower.includes("story") || lower.includes("recent")) return "#5bc0be";
    return "#9aa2b1";
  }

  function renderContextBreakdown(data, modeLabel) {
    els.contextSectionsList.innerHTML = "";
    const limit = Math.max(1, Number(data.context_limit || 16384));
    const reserved = Number(data.reserved_response_tokens || 0);
    const sections = data.sections || [];
    const sectionTokens = sections.map((sec) =>
      sec.tokens !== undefined
        ? Number(sec.tokens)
        : Math.ceil((sec.text || "").length / 4)
    );
    const computedTotal = sectionTokens.reduce((a, b) => a + b, 0);
    const totalToks = data.total_tokens !== undefined ? Number(data.total_tokens) : computedTotal;
    els.contextTotalSummary.textContent = `${totalToks.toLocaleString('en-US')} / ${limit.toLocaleString('en-US')} tokens (${modeLabel})`;

    if (Array.isArray(data.card_reasons) && data.card_reasons.length > 0) {
      const ragBox = document.createElement("div");
      ragBox.className = "context-usage-card";
      const rHead = document.createElement("div");
      rHead.style.fontSize = "0.78rem";
      rHead.style.marginBottom = "4px";
      const lat = data.rag_latency_ms != null ? `${data.rag_latency_ms}ms` : "";
      rHead.innerHTML = `<strong>Lore Retrieval (${escapeHtml(data.rag_mode || "hybrid")})</strong> — ${Number(data.rag_used_tokens || 0)} / ${Number(data.rag_budget_tokens || 0)} tok ${lat}`;
      ragBox.appendChild(rHead);
      const rList = document.createElement("div");
      rList.className = "rpg-rag-reasons";
      for (const cr of data.card_reasons) {
        const row = document.createElement("div");
        row.className = "rpg-rag-reason-row";
        const slotTag = cr.slot === "pinned_top" ? "TOP" : "TAIL";
        const left = document.createElement("span");
        left.textContent = `[${slotTag}] ${cr.title || cr.entry_key}`;
        const right = document.createElement("span");
        right.className = "muted";
        right.textContent = `${(cr.reasons || []).join(", ")} · ${cr.tokens || 0}t`;
        row.append(left, right);
        rList.appendChild(row);
      }
      ragBox.appendChild(rList);
      els.contextSectionsList.appendChild(ragBox);
    }

    if (Array.isArray(data.warnings) && data.warnings.length > 0) {
      const warnBox = document.createElement("div");
      warnBox.className = "context-warning-banner";
      const wHead = document.createElement("strong");
      wHead.textContent = "⚠ Context Warning";
      warnBox.appendChild(wHead);
      const wList = document.createElement("ul");
      for (const w of data.warnings) {
        const li = document.createElement("li");
        li.textContent = w;
        wList.appendChild(li);
      }
      warnBox.appendChild(wList);
      els.contextSectionsList.appendChild(warnBox);
    }

    const barWrap = document.createElement("div");
    barWrap.className = "context-usage-card";
    const barTrack = document.createElement("div");
    barTrack.className = "context-usage-bar";
    sections.forEach((sec, idx) => {
      const tok = sectionTokens[idx];
      if (!tok) return;
      const pct = Math.max(0.6, (tok / limit) * 100);
      const segDiv = document.createElement("div");
      segDiv.className = "context-usage-seg";
      segDiv.style.width = `${pct.toFixed(2)}%`;
      segDiv.style.background = getSectionCategoryColor(sec.label);
      segDiv.title = `${sec.label}: ${tok.toLocaleString('en-US')} tokens`;
      barTrack.appendChild(segDiv);
    });
    if (reserved > 0) {
      const resSeg = document.createElement("div");
      resSeg.className = "context-usage-seg reserved";
      resSeg.style.width = `${Math.max(0.6, (reserved / limit) * 100).toFixed(2)}%`;
      resSeg.title = `Reserved AI Response: ${reserved.toLocaleString('en-US')} tokens`;
      barTrack.appendChild(resSeg);
    }

    const legend = document.createElement("div");
    legend.className = "context-usage-legend";
    sections.forEach((sec, idx) => {
      const item = document.createElement("span");
      item.className = "context-legend-item";
      const dot = document.createElement("i");
      dot.style.background = getSectionCategoryColor(sec.label);
      item.append(dot, document.createTextNode(`${sec.label}: ${sectionTokens[idx].toLocaleString('en-US')}`));
      legend.appendChild(item);
    });
    if (reserved > 0) {
      const rItem = document.createElement("span");
      rItem.className = "context-legend-item";
      const rDot = document.createElement("i");
      rDot.className = "reserved";
      rItem.append(rDot, document.createTextNode(`Response Buffer: ${reserved.toLocaleString('en-US')}`));
      legend.appendChild(rItem);
    }
    barWrap.append(barTrack, legend);
    els.contextSectionsList.appendChild(barWrap);

    if (data.guide_text) {
      const gCard = document.createElement("div");
      gCard.className = "context-section-card";
      gCard.innerHTML = `<div class="context-section-head"><span class="context-section-title">Guide Steering</span></div><div class="context-section-body"></div>`;
      gCard.querySelector(".context-section-body").textContent = data.guide_text;
      els.contextSectionsList.appendChild(gCard);
    }
    if (data.retry_instructions) {
      const rCard = document.createElement("div");
      rCard.className = "context-section-card";
      rCard.innerHTML = `<div class="context-section-head"><span class="context-section-title">Retry Instructions</span></div><div class="context-section-body"></div>`;
      rCard.querySelector(".context-section-body").textContent = data.retry_instructions;
      els.contextSectionsList.appendChild(rCard);
    }
    if (Array.isArray(data.removed_context) && data.removed_context.length > 0) {
      const remCard = document.createElement("div");
      remCard.className = "context-section-card";
      remCard.innerHTML = `<div class="context-section-head"><span class="context-section-title">Removed Context (Repeated Sentences)</span><span class="context-token-badge">${data.removed_context.length}</span></div>`;
      const remBody = document.createElement("div");
      remBody.className = "context-section-body";
      remBody.textContent = data.removed_context.join("\n");
      remCard.appendChild(remBody);
      els.contextSectionsList.appendChild(remCard);
    }

    for (const sec of data.sections || []) {
      const card = document.createElement("div");
      card.className = "context-section-card";

      const head = document.createElement("div");
      head.className = "context-section-head";

      const title = document.createElement("span");
      title.className = "context-section-title";
      title.textContent = sec.label;

      const badge = document.createElement("span");
      badge.className = "context-token-badge";
      badge.textContent =
        sec.tokens !== undefined
          ? `${sec.tokens.toLocaleString('en-US')} tok`
          : `~${Math.ceil((sec.text || "").length / 4).toLocaleString('en-US')} tok`;

      head.append(title, badge);
      card.appendChild(head);

      const body = document.createElement("div");
      body.className = "context-section-body";
      body.textContent = sec.text || "(Empty)";
      card.appendChild(body);
      els.contextSectionsList.appendChild(card);
    }

    if ((data.stored_memories || []).length > 0) {
      const memCard = document.createElement("div");
      memCard.className = "context-section-card";
      const mHead = document.createElement("div");
      mHead.className = "context-section-head";
      const mTitle = document.createElement("span");
      mTitle.className = "context-section-title";
      mTitle.textContent = `Memory Bank Explorer (${data.stored_memories.length} memories)`;
      mHead.appendChild(mTitle);
      memCard.appendChild(mHead);

      for (const m of data.stored_memories) {
        const row = document.createElement("div");
        row.className = "context-section-body";
        row.style.borderTop = "1px solid var(--border)";
        row.style.paddingTop = "6px";
        row.textContent = `[${m.used ? "USED" : "STORED"} · score ${m.score ?? 0} · uses ${m.uses ?? 0}] ${m.text}`;
        memCard.appendChild(row);
      }
      els.contextSectionsList.appendChild(memCard);
    }
  }

  let contextViewerSeq = 0;

  async function openContextViewer(view = "next") {
    if (!state.currentStory) return;
    const seq = ++contextViewerSeq;
    const targetId = state.currentStory.id;
    els.contextModal.classList.remove("hidden");
    const lastSnap = state.currentStory.last_generation_context;
    const useLast = view === "last" && Boolean(lastSnap);
    els.btnContextNext.classList.toggle("active", !useLast);
    els.btnContextLast.classList.toggle("active", useLast);
    els.btnContextLast.disabled = !lastSnap;

    if (useLast) {
      renderContextBreakdown(lastSnap, "last generation snapshot");
      return;
    }

    els.contextTotalSummary.textContent = "Inspecting prompt tokens...";
    els.contextSectionsList.innerHTML = "";
    try {
      const data = await api(
        `/api/stories/${encodeURIComponent(targetId)}/context`
      );
      if (
        seq !== contextViewerSeq ||
        state.currentStory?.id !== targetId ||
        els.contextModal.classList.contains("hidden")
      ) {
        return;
      }
      const modeLabel = data.exact_tokens ? "exact Gemma tokens" : "estimated tokens";
      renderContextBreakdown(data, modeLabel);
    } catch (err) {
      if (
        seq !== contextViewerSeq ||
        state.currentStory?.id !== targetId ||
        els.contextModal.classList.contains("hidden")
      ) {
        return;
      }
      els.contextTotalSummary.textContent = err.message;
    }
  }

  async function refreshStoriesList() {
    const data = await api("/api/stories");
    state.stories = data.stories || [];
    renderStoriesList();
  }

  let storyLoadSeq = 0;
  let storyLoadAbortController = null;

  function cancelPendingStoryLoad() {
    storyLoadSeq += 1;
    if (storyLoadAbortController) {
      storyLoadAbortController.abort();
      storyLoadAbortController = null;
    }
  }

  async function loadStoryById(id) {
    cancelPendingStoryLoad();
    const loadSeq = storyLoadSeq;
    const loadController = new AbortController();
    storyLoadAbortController = loadController;
    abortActiveStream();
    await flushPendingAdventureSave();
    if (loadSeq !== storyLoadSeq) return;
    showError("");
    let data;
    try {
      data = await api(`/api/stories/${encodeURIComponent(id)}`, {
        signal: loadController.signal,
      });
    } catch (err) {
      if (err.name === "AbortError" || loadSeq !== storyLoadSeq) return;
      throw err;
    } finally {
      if (storyLoadAbortController === loadController) {
        storyLoadAbortController = null;
      }
    }
    if (loadSeq !== storyLoadSeq) return;
    state.currentStory = data.story;
    state.editingSegmentId = null;
    resetTransientStoryUI();
    populateSettingsPanel();
    renderStoryFeed();
    setActiveView("play");
    scrollFeedToBottom();
    if (data.generating) {
      attachToGenerationStream(id);
    }
    if (isChronicleAttachedToStory(state.currentStory)) {
      if (data.chronicle_updating) {
        watchChronicleUpdate(id);
      } else {
        refreshChronicle({ storyId: id }).catch(() => {});
      }
    }
    syncChroniclePill();
  }

  async function deleteStoryById(id) {
    const title =
      state.stories.find((s) => s.id === id)?.title ||
      (state.currentStory?.id === id ? state.currentStory.title : "") ||
      "this adventure";
    if (!window.confirm(`Delete adventure "${title}"? This cannot be undone.`)) {
      return;
    }
    if (state.currentStory?.id === id) {
      cancelPendingStoryLoad();
      abortActiveStream();
      cancelPendingAdventureSave();
    }
    try {
      await api(`/api/stories/${encodeURIComponent(id)}`, { method: "DELETE" });
      await refreshStoriesList();
      if (state.currentStory?.id === id) {
        state.currentStory = null;
        els.storyTitle.value = "Select a Scenario";
        setActiveView("home");
        setHomeTab(state.stories.length > 0 ? "adventures" : "scenarios");
      }
    } catch (err) {
      showError(err.message);
    }
  }

  async function _performDeleteSegment(targetId, segId) {
    const data = await api(
      `/api/stories/${encodeURIComponent(targetId)}/segments/${encodeURIComponent(segId)}`,
      { method: "DELETE" }
    );
    if (state.currentStory?.id !== targetId) return;
    state.currentStory = data.story;
    state.editingSegmentId = null;
    state.inlineEditRange = null;
    renderStoryFeed();
    refreshStoriesList();
    if (isChronicleAttachedToStory(state.currentStory)) {
      refreshChronicle({ storyId: targetId }).catch(() => {});
    }
  }

  async function saveEditedSegment(segId, newText) {
    await runStoryMutation(async (targetId) => {
      const trimmed = newText.trim();
      if (!trimmed) {
        if (!window.confirm("Segment is empty. Delete this segment?")) {
          return;
        }
        await _performDeleteSegment(targetId, segId);
        return;
      }
      const data = await api(
        `/api/stories/${encodeURIComponent(targetId)}/segments/${encodeURIComponent(segId)}`,
        {
          method: "PATCH",
          body: JSON.stringify({ text: trimmed }),
        }
      );
      if (state.currentStory?.id !== targetId) return;
      const prevScrollTop = els.storyFeed.scrollTop;
      state.currentStory = data.story;
      state.editingSegmentId = null;
      state.inlineEditRange = null;
      renderStoryFeed();
      els.storyFeed.scrollTop = prevScrollTop;
      refreshStoriesList();
    });
  }

  async function deleteSegment(segId) {
    await runStoryMutation(async (targetId) => {
      await _performDeleteSegment(targetId, segId);
    });
  }

  async function appendOnly() {
    const text = els.playerInput.value.trim();
    if (!text || !state.currentStory || state.isGenerating || state.isMutating) return;
    const targetId = state.currentStory.id;
    showError("");
    state.isMutating = true;
    updateControlsState();
    try {
      const data = await api(
        `/api/stories/${encodeURIComponent(targetId)}/append`,
        {
          method: "POST",
          body: JSON.stringify({ mode: state.mode, text }),
        }
      );
      if (state.currentStory?.id !== targetId) return;
      state.currentStory = data.story;
      els.playerInput.value = "";
      els.playerInput.style.height = "";
      updateModeUI();
      populateSettingsPanel();
      renderStoryFeed();
      scrollFeedToBottom();
      refreshStoriesList();
    } catch (err) {
      showError(err.message);
    } finally {
      state.isMutating = false;
      updateControlsState();
    }
  }

  class StreamHttpError extends Error {
    constructor(message, status) {
      super(message);
      this.status = status;
    }
  }

  let reconnectWakeResolver = null;

  function wakeReconnectWait() {
    if (reconnectWakeResolver) {
      const fn = reconnectWakeResolver;
      reconnectWakeResolver = null;
      fn();
    }
  }

  function waitForReconnect(ms, signal) {
    return new Promise((resolve, reject) => {
      if (signal?.aborted) {
        const err = new Error("Aborted");
        err.name = "AbortError";
        reject(err);
        return;
      }
      let settled = false;
      let timer = null;
      const cleanup = () => {
        if (timer) clearTimeout(timer);
        if (signal) signal.removeEventListener("abort", onAbort);
        if (reconnectWakeResolver === onWake) {
          reconnectWakeResolver = null;
        }
      };
      const onWake = () => {
        if (settled) return;
        settled = true;
        cleanup();
        resolve();
      };
      const onAbort = () => {
        if (settled) return;
        settled = true;
        cleanup();
        const err = new Error("Aborted");
        err.name = "AbortError";
        reject(err);
      };
      reconnectWakeResolver = onWake;
      if (signal) signal.addEventListener("abort", onAbort, { once: true });
      timer = setTimeout(onWake, ms);
    });
  }

  function requestStopGeneration(storyId) {
    state.userStoppedGeneration = true;
    if (storyId) {
      state.pendingStopPromise = api(`/api/stories/${encodeURIComponent(storyId)}/stop`, {
        method: "POST",
        body: "{}",
      }).catch(() => null);
    } else {
      state.pendingStopPromise = null;
    }
    state.abortController?.abort();
    wakeReconnectWait();
  }

  function attachToGenerationStream(storyId) {
    if (!storyId || state.currentStory?.id !== storyId || state.isGenerating || state.isMutating) {
      return;
    }
    streamGenerate({ attachOnly: true }).catch(() => {});
  }

  async function streamGenerate({
    mode = null,
    text = "",
    retry = false,
    retryInstructions = "",
    attachOnly = false,
  } = {}) {
    if (!state.currentStory || state.isGenerating || state.isMutating) return;
    const streamStoryId = state.currentStory.id;
    showError("");
    if (state.currentStory.script_state?.message) {
      state.currentStory.dismissed_script_message = String(
        state.currentStory.script_state.message
      );
      renderScriptMessageBanner();
    }

    const myController = new AbortController();
    state.userStoppedGeneration = false;
    state.isGenerating = true;
    state.abortController = myController;
    updateControlsState();

    let reasoningDetails = null;
    let reasoningPre = null;
    let streamProseRun = null;
    let streamPrevSeg = null;
    let sepNode = null;
    let sepApplied = false;
    let isContinuingInline = false;

    const streamEl = document.createElement("span");
    streamEl.className = "segment segment-inline kind-ai latest-ai-turn";
    const contentSpan = document.createElement("span");
    contentSpan.className = "segment-text streaming-cursor stream-continuation";
    streamEl.appendChild(contentSpan);

    let streamAttached = false;
    let receivedTokens = false;
    let reconnectNote = null;

    const clearReconnectNote = () => {
      if (reconnectNote) {
        reconnectNote.remove();
        reconnectNote = null;
      }
    };

    const showReconnectNote = (num, max) => {
      ensureStreamAttached();
      if (!reconnectNote) {
        reconnectNote = document.createElement("span");
        reconnectNote.className = "stream-reconnect-note";
        streamEl.appendChild(reconnectNote);
      }
      reconnectNote.textContent = ` (Reconnecting ${num}/${max}…)`;
    };

    const resetStreamDomForReplay = () => {
      clearReconnectNote();
      if (reasoningDetails) {
        reasoningDetails.remove();
        reasoningDetails = null;
        reasoningPre = null;
      }
      if (streamEl.parentNode) streamEl.remove();
      if (sepNode && sepNode.parentNode) sepNode.parentNode.removeChild(sepNode);
      contentSpan.textContent = "";
      streamAttached = false;
      streamProseRun = null;
      streamPrevSeg = null;
      sepNode = null;
      sepApplied = false;
      isContinuingInline = false;
      receivedTokens = false;
    };

    const ensureStreamAttached = () => {
      if (!streamAttached) {
        els.storyFeed.querySelectorAll(".latest-ai-turn").forEach((node) => {
          node.classList.remove("latest-ai-turn");
        });
        const empty = els.storyFeed.querySelector(".empty-state");
        if (empty) empty.remove();
        const segsNow = state.currentStory?.segments || [];
        const prevSegNow = segsNow[segsNow.length - 1];
        const lastProseRun = els.storyFeed.lastElementChild;
        if (prevSegNow && lastProseRun && lastProseRun.classList.contains("prose-run")) {
          streamProseRun = lastProseRun;
          streamPrevSeg = prevSegNow;
          isContinuingInline = true;
          sepNode = document.createTextNode("");
          streamProseRun.append(sepNode, streamEl);
        } else {
          streamProseRun = document.createElement("div");
          streamProseRun.className = "prose-run";
          streamProseRun.appendChild(streamEl);
          els.storyFeed.appendChild(streamProseRun);
        }
        streamAttached = true;
      }
    };

    if (attachOnly) {
      ensureStreamAttached();
    }

    let userScrolledAway = false;
    let lastAutoScrollTop = els.storyFeed.scrollTop;
    const onFeedScroll = () => {
      if (Math.abs(els.storyFeed.scrollTop - lastAutoScrollTop) > 4) {
        userScrolledAway = true;
      }
    };
    els.storyFeed.addEventListener("scroll", onFeedScroll, { passive: true });

    const scrollStreamingFeed = (anchorEl) => {
      if (
        state.currentStory?.id !== streamStoryId ||
        userScrolledAway ||
        state.currentStory?.settings?.follow_latest_text === false
      ) {
        return;
      }
      els.storyFeed.scrollTop = getStreamingScrollTop(anchorEl);
      lastAutoScrollTop = els.storyFeed.scrollTop;
    };

    try {
      let useAttachEndpoint = Boolean(attachOnly);
      let postSucceeded = Boolean(attachOnly);
      let clearedComposer = false;
      let receivedDone = false;
      let sseHadError = false;
      let attempt = 0;
      const maxReconnectAttempts = 20;

      const handleEvent = (eventName, payloadStr) => {
        if (state.currentStory?.id !== streamStoryId) return;
        if (!payloadStr) return;
        let data;
        try {
          data = JSON.parse(payloadStr);
        } catch {
          return;
        }

        if (eventName === "user_segment" && data.segment) {
          if (!state.currentStory.segments.some((s) => s.id === data.segment.id)) {
            state.currentStory.segments.push(data.segment);
          }
          resetStreamDomForReplay();
          renderStoryFeed();
          ensureStreamAttached();
          scrollStreamingFeed(contentSpan);
        } else if (eventName === "story_sync" && data.story) {
          state.currentStory = data.story;
          resetStreamDomForReplay();
          renderStoryFeed();
          ensureStreamAttached();
          scrollStreamingFeed(contentSpan);
        } else if (eventName === "reasoning" && data.token) {
          ensureStreamAttached();
          if (!reasoningDetails) {
            reasoningDetails = document.createElement("details");
            reasoningDetails.className = "reasoning-box";
            const summary = document.createElement("summary");
            summary.textContent = "GM Thinking...";
            reasoningPre = document.createElement("div");
            reasoningPre.style.whiteSpace = "pre-wrap";
            reasoningPre.style.marginTop = "6px";
            reasoningDetails.append(summary, reasoningPre);
            if (streamProseRun && streamProseRun.parentNode) {
              streamProseRun.parentNode.insertBefore(reasoningDetails, streamProseRun);
            } else {
              streamEl.insertBefore(reasoningDetails, contentSpan);
            }
          }
          reasoningPre.textContent += data.token;
          scrollStreamingFeed(contentSpan);
        } else if (eventName === "token" && data.token) {
          clearReconnectNote();
          receivedTokens = true;
          ensureStreamAttached();
          if (isContinuingInline && !sepApplied && data.token.trim()) {
            sepNode.textContent = segmentJoinSeparator(streamPrevSeg, {
              kind: "ai",
              text: data.token,
            });
            contentSpan.textContent += data.token.trimStart();
            sepApplied = true;
          } else if (isContinuingInline && !sepApplied) {
            // Skip leading whitespace tokens before separator is decided.
          } else {
            contentSpan.textContent += data.token;
          }
          scrollStreamingFeed(contentSpan);
        } else if (eventName === "text_replace" && typeof data.text === "string") {
          clearReconnectNote();
          ensureStreamAttached();
          if (data.text) {
            receivedTokens = true;
          }
          if (isContinuingInline && data.text.trim()) {
            sepNode.textContent = segmentJoinSeparator(streamPrevSeg, {
              kind: "ai",
              text: data.text,
            });
            contentSpan.textContent = data.text.trimStart();
            sepApplied = true;
          } else {
            contentSpan.textContent = data.text;
          }
          scrollStreamingFeed(contentSpan);
        } else if (eventName === "error") {
          clearReconnectNote();
          contentSpan.classList.remove("streaming-cursor");
          sseHadError = true;
          showError(data.message || "LLM generation error");
        } else if (eventName === "chat_status") {
          setChatSearchStatus(data.status || "");
        } else if (eventName === "chat_meta") {
          setChatSearchStatus("");
        } else if (eventName === "done" && data.story) {
          setChatSearchStatus("");
          clearReconnectNote();
          contentSpan.classList.remove("streaming-cursor");
          receivedDone = true;
          state.currentStory = data.story;
          populateSettingsPanel();
          if (data.chronicle_updating && state.currentStory?.id === streamStoryId) {
            watchChronicleUpdate(streamStoryId);
          } else if (isChronicleAttachedToStory(state.currentStory)) {
            refreshChronicle({ storyId: streamStoryId }).catch(() => {});
          }
        }
      };

      while (true) {
        if (state.currentStory?.id !== streamStoryId || state.userStoppedGeneration) {
          break;
        }
        let shouldReconnect = false;
        try {
          if (attempt > 0) {
            resetStreamDomForReplay();
          }
          const url = useAttachEndpoint
            ? `/api/stories/${encodeURIComponent(streamStoryId)}/generate/stream`
            : `/api/stories/${encodeURIComponent(streamStoryId)}/generate`;
          const isChatReq = state.currentStory?.mode === "chat";
          const reqBody = { mode, text, retry, retry_instructions: retryInstructions };
          if (isChatReq) {
            reqBody.search_enabled = Boolean(state.chatSearchEnabled);
            reqBody.deep_recall = Boolean(state.chatDeepRecall);
            if (Array.isArray(state.chatPendingFiles) && state.chatPendingFiles.length) {
              reqBody.attachments = state.chatPendingFiles.slice();
            }
          }
          const fetchOpts = useAttachEndpoint
            ? { method: "GET", credentials: "same-origin", signal: myController.signal }
            : {
                method: "POST",
                credentials: "same-origin",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(reqBody),
                signal: myController.signal,
              };
          let resp = await fetch(url, fetchOpts);
          if (resp.status === 401) {
            const ok = await promptAppAuthLogin();
            if (ok) {
              resp = await fetch(url, fetchOpts);
            }
          }

          if (!resp.ok) {
            const errData = await resp.json().catch(() => ({}));
            throw new StreamHttpError(
              errData.error || `Generation failed (${resp.status})`,
              resp.status
            );
          }

          postSucceeded = true;
          useAttachEndpoint = true;

          if (!clearedComposer && (mode && (text.trim() || (state.chatPendingFiles || []).length)) && state.currentStory?.id === streamStoryId) {
            clearedComposer = true;
            els.playerInput.value = "";
            els.playerInput.style.height = "";
            if (state.chatPendingFiles && state.chatPendingFiles.length) {
              state.chatPendingFiles = [];
              renderChatPendingFiles();
            }
            updateModeUI();
          }

          if (!resp.body) {
            throw new Error("Streaming response body is unavailable.");
          }
          const reader = resp.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          let currentEvent = "message";

          const processLine = (rawLine) => {
            const line = rawLine.replace(/\r$/, "");
            if (line === "") {
              currentEvent = "message";
            } else if (line.startsWith("event:")) {
              currentEvent = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              handleEvent(currentEvent, line.slice(5).trim());
            }
          };

          const drainBuffer = (flush = false) => {
            let newlineIdx;
            while ((newlineIdx = buffer.indexOf("\n")) !== -1) {
              const line = buffer.slice(0, newlineIdx);
              buffer = buffer.slice(newlineIdx + 1);
              processLine(line);
            }
            if (flush && buffer.trim()) {
              processLine(buffer);
              buffer = "";
            }
          };

          while (true) {
            if (state.currentStory?.id !== streamStoryId || state.userStoppedGeneration) {
              reader.cancel().catch(() => {});
              break;
            }
            const { value, done } = await reader.read();
            if (done) {
              buffer += decoder.decode();
              drainBuffer(true);
              break;
            }
            if (state.currentStory?.id !== streamStoryId || state.userStoppedGeneration) {
              reader.cancel().catch(() => {});
              break;
            }
            buffer += decoder.decode(value, { stream: true });
            drainBuffer(false);
          }

          if (
            !receivedDone &&
            !sseHadError &&
            !state.userStoppedGeneration &&
            state.currentStory?.id === streamStoryId
          ) {
            shouldReconnect = true;
          } else {
            break;
          }
        } catch (err) {
          if (err.name === "AbortError" || err instanceof StreamHttpError) {
            throw err;
          }
          if (!state.userStoppedGeneration && state.currentStory?.id === streamStoryId) {
            if (!postSucceeded) {
              try {
                const probe = await api(`/api/stories/${encodeURIComponent(streamStoryId)}`);
                if (probe.generating) {
                  postSucceeded = true;
                  useAttachEndpoint = true;
                  shouldReconnect = true;
                } else {
                  throw err;
                }
              } catch {
                throw err;
              }
            } else {
              shouldReconnect = true;
            }
          } else {
            throw err;
          }
        }

        if (!shouldReconnect || attempt >= maxReconnectAttempts) {
          if (!receivedDone && !sseHadError && state.currentStory?.id === streamStoryId) {
            const fresh = await api(`/api/stories/${encodeURIComponent(streamStoryId)}`);
            if (state.currentStory?.id === streamStoryId && fresh.story) {
              state.currentStory = fresh.story;
              populateSettingsPanel();
            }
          }
          break;
        }
        attempt += 1;
        showReconnectNote(attempt, maxReconnectAttempts);
        const backoffMs = Math.min(4000, Math.round(800 * Math.pow(1.5, attempt - 1)));
        await waitForReconnect(backoffMs, myController.signal);
      }

      if (sseHadError && state.currentStory?.id === streamStoryId) {
        try {
          const fresh = await api(`/api/stories/${encodeURIComponent(streamStoryId)}`);
          if (state.currentStory?.id === streamStoryId) {
            state.currentStory = fresh.story;
            populateSettingsPanel();
          }
        } catch {
          // ignore
        }
      }
    } catch (err) {
      const ownsStream = state.abortController === myController;
      if (ownsStream && err.name !== "AbortError" && state.currentStory?.id === streamStoryId) {
        showError(err.message);
      }
      // Reload latest persisted state (includes restored retry or partial tokens if stopped)
      if (ownsStream && state.currentStory?.id === streamStoryId) {
        let appliedFromStop = false;
        if (err.name === "AbortError" && state.userStoppedGeneration) {
          const stopPromise = state.pendingStopPromise;
          state.pendingStopPromise = null;
          const stopRes = stopPromise ? await stopPromise : null;
          if (
            stopRes?.story &&
            state.abortController === myController &&
            state.currentStory?.id === streamStoryId
          ) {
            state.currentStory = stopRes.story;
            populateSettingsPanel();
            appliedFromStop = true;
          }
        }
        if (!appliedFromStop) {
          try {
            const fresh = await api(`/api/stories/${encodeURIComponent(streamStoryId)}`);
            if (state.abortController === myController && state.currentStory?.id === streamStoryId && fresh.story) {
              state.currentStory = fresh.story;
              populateSettingsPanel();
            }
          } catch {
            // ignore
          }
        }
      }
    } finally {
      clearReconnectNote();
      contentSpan.classList.remove("streaming-cursor");
      els.storyFeed.removeEventListener("scroll", onFeedScroll);
      const ownsStream = state.abortController === myController;
      if (ownsStream) {
        state.isGenerating = false;
        state.userStoppedGeneration = false;
        state.abortController = null;
        updateControlsState();
      }
      if (ownsStream && state.currentStory?.id === streamStoryId) {
        if (!receivedDone || sseHadError) {
          renderScriptMessageBanner();
        }
        renderStoryFeed();
        if (isContinuingInline) {
          if (!userScrolledAway && state.currentStory?.settings?.follow_latest_text !== false) {
            const maxFeedScroll = Math.max(
              0,
              els.storyFeed.scrollHeight - els.storyFeed.clientHeight
            );
            els.storyFeed.scrollTop = Math.min(maxFeedScroll, lastAutoScrollTop);
          }
        } else {
          const segs = state.currentStory?.segments || [];
          const lastSeg = segs[segs.length - 1];
          if (lastSeg?.kind === "ai") {
            scrollStreamingFeed(els.storyFeed.lastElementChild);
          } else if (!userScrolledAway) {
            scrollFeedToBottom();
          }
        }
      }
      if (ownsStream) {
        refreshStoriesList();
      }
    }
  }

  async function handleSend() {
    if (state.isGenerating) {
      requestStopGeneration(state.currentStory?.id);
      return;
    }
    const text = els.playerInput.value.trim();
    if (!text) {
      await streamGenerate({});
      return;
    }
    await streamGenerate({ mode: state.mode, text });
  }

  let epClearKeyFlag = false;

  const DEFAULT_EFFORT_KEYS = ["off", "low", "medium", "high", "xhigh"];
  const CANONICAL_EFFORT_ORDER = ["off", "minimal", "low", "medium", "high", "xhigh", "max"];
  const EFFORT_META = {
    off: {
      label: "Off",
      desc: "No reasoning tokens; fastest response and natural prose",
    },
    minimal: {
      label: "Minimal",
      desc: "Minimal reasoning tokens; very fast with light checks",
    },
    low: {
      label: "Low",
      desc: "Light reasoning for quick consistency checks",
    },
    medium: {
      label: "Medium",
      desc: "Balanced speed and reasoning quality for most tasks",
    },
    high: {
      label: "High",
      desc: "Deeper reasoning for complex scenes and strict rules",
    },
    xhigh: {
      label: "XHigh",
      desc: "Maximum reasoning depth; slower turns",
    },
    max: {
      label: "Max",
      desc: "Maximum reasoning depth; slowest turns",
    },
  };

  function getActiveReasoningEfforts() {
    const keys =
      state.llmThinkingMode === "effort" &&
      Array.isArray(state.llmThinkingLevels) &&
      state.llmThinkingLevels.length > 0
        ? state.llmThinkingLevels
        : DEFAULT_EFFORT_KEYS;
    const seen = new Set();
    const out = [];
    for (const raw of keys) {
      const key = String(raw || "").trim().toLowerCase();
      if (!key || seen.has(key)) continue;
      seen.add(key);
      const meta = EFFORT_META[key];
      out.push({
        key,
        label: meta?.label || key,
        desc: meta?.desc || `Reasoning effort: ${key}`,
      });
    }
    if (!out.some((e) => e.key === "off")) {
      out.unshift({ key: "off", ...EFFORT_META.off });
    }
    return out;
  }

  function resolveNearestEffort(effortKey, efforts = getActiveReasoningEfforts()) {
    const key = String(effortKey || "off").trim().toLowerCase();
    if (efforts.some((e) => e.key === key)) return key;
    if (key === "off") return "off";
    const nonOff = efforts.filter((e) => e.key !== "off");
    if (nonOff.length === 0) return "off";
    const targetRank = CANONICAL_EFFORT_ORDER.indexOf(key);
    const targetIdx = targetRank >= 0 ? targetRank : CANONICAL_EFFORT_ORDER.indexOf("medium");
    let best = nonOff[0].key;
    let bestDist = Infinity;
    let bestRank = Infinity;
    for (const item of nonOff) {
      const r = CANONICAL_EFFORT_ORDER.indexOf(item.key);
      const rank = r >= 0 ? r : targetIdx;
      const dist = Math.abs(rank - targetIdx);
      if (dist < bestDist || (dist === bestDist && rank < bestRank)) {
        best = item.key;
        bestDist = dist;
        bestRank = rank;
      }
    }
    return best;
  }

  function normalizeReasoningEffort(effort, enableThinking = false) {
    if (typeof effort === "string") {
      const norm = effort.trim().toLowerCase();
      if (CANONICAL_EFFORT_ORDER.includes(norm)) return norm;
    }
    if (enableThinking) {
      const efforts = getActiveReasoningEfforts();
      if (efforts.some((e) => e.key === "medium")) return "medium";
      const firstOn = efforts.find((e) => e.key !== "off");
      return firstOn ? firstOn.key : "low";
    }
    return "off";
  }

  function renderEffortStops() {
    const efforts = getActiveReasoningEfforts();
    if (els.settingReasoningEffort) {
      els.settingReasoningEffort.min = "0";
      els.settingReasoningEffort.max = String(Math.max(1, efforts.length - 1));
    }
    if (!els.effortStopsContainer) return;
    els.effortStopsContainer.innerHTML = "";
    const created = [];
    efforts.forEach((item, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "effort-stop";
      btn.dataset.effort = item.key;
      btn.dataset.idx = String(idx);

      const dot = document.createElement("span");
      dot.className = "effort-dot";
      const lbl = document.createElement("span");
      lbl.className = "effort-stop-label";
      lbl.textContent = item.key;

      btn.append(dot, lbl);
      btn.addEventListener("click", () => {
        syncReasoningEffortUI(item.key);
        persistAiSettingsOnly().catch((err) => showError(err.message));
      });
      els.effortStopsContainer.appendChild(btn);
      created.push(btn);
    });
    els.effortStops = created;
  }

  function syncReasoningEffortUI(effortKey) {
    const efforts = getActiveReasoningEfforts();
    const resolved = resolveNearestEffort(effortKey, efforts);
    const idx = Math.max(
      0,
      efforts.findIndex((e) => e.key === resolved)
    );
    const item = efforts[idx];

    if (els.settingThinking) {
      els.settingThinking.checked = idx > 0;
    }
    if (els.settingReasoningEffort) {
      els.settingReasoningEffort.value = String(idx);
    }
    if (els.settingEffortBadge) {
      els.settingEffortBadge.textContent = item.key;
    }
    if (els.settingEffortFill) {
      const denom = Math.max(1, efforts.length - 1);
      const pct = (idx / denom) * 100;
      els.settingEffortFill.style.width = `${pct}%`;
    }
    if (els.settingEffortDesc) {
      els.settingEffortDesc.textContent = item.desc;
    }
    els.effortStops.forEach((btn, i) => {
      btn.classList.toggle("active", i === idx);
      btn.classList.toggle("passed", i < idx);
    });

    const thinkingOff = idx === 0;
    if (els.settingThinkingLimitSlider) {
      els.settingThinkingLimitSlider.disabled = thinkingOff;
    }
    if (els.settingThinkingLimit) {
      els.settingThinkingLimit.disabled = thinkingOff;
    }
    if (els.settingThinkingLimitControl) {
      els.settingThinkingLimitControl.classList.toggle("disabled", thinkingOff);
    }
  }

  function renderThinkingControlVisibility() {
    const mode = state.llmThinkingMode || "none";
    if (els.settingThinkingToggleRow) {
      els.settingThinkingToggleRow.classList.toggle("hidden", mode !== "toggle");
    }
    if (els.settingEffortControl) {
      els.settingEffortControl.classList.toggle("hidden", mode !== "effort");
    }
    if (els.settingThinkingLimitControl) {
      els.settingThinkingLimitControl.classList.toggle("hidden", mode === "none");
    }
  }

  const DEFAULT_MAX_CONTEXT_LENGTH = 131072;
  const THINKING_LIMIT_MIN = 128;
  const THINKING_LIMIT_STEP = 128;
  const THINKING_LIMIT_MAX_FINITE = 16384;
  const THINKING_LIMIT_INF_SENTINEL = THINKING_LIMIT_MAX_FINITE + THINKING_LIMIT_STEP;

  function parseThinkingLimit(rawVal) {
    if (rawVal === null || rawVal === undefined || typeof rawVal === "boolean") {
      return null;
    }
    const str = String(rawVal).trim().toLowerCase();
    if (!str || ["inf", "infinity", "∞", "unlimited", "none", "null"].includes(str)) {
      return null;
    }
    const num = Number(str);
    if (!Number.isFinite(num) || num <= 0) {
      return null;
    }
    return Math.max(64, Math.min(2000000, Math.round(num)));
  }

  function syncThinkingLimitControls(rawVal = undefined, forceInput = false) {
    const val =
      rawVal !== undefined
        ? parseThinkingLimit(rawVal)
        : parseThinkingLimit(els.settingThinkingLimit?.value);
    if (els.settingThinkingLimitSlider) {
      els.settingThinkingLimitSlider.value =
        val === null
          ? String(THINKING_LIMIT_INF_SENTINEL)
          : String(Math.max(THINKING_LIMIT_MIN, Math.min(THINKING_LIMIT_MAX_FINITE, val)));
    }
    if (
      els.settingThinkingLimit &&
      (forceInput || document.activeElement !== els.settingThinkingLimit)
    ) {
      els.settingThinkingLimit.value = val === null ? "∞" : String(val);
    }
    if (els.settingThinkingLimitLabel) {
      els.settingThinkingLimitLabel.textContent =
        val === null ? "Unlimited (∞)" : `${val.toLocaleString('en-US')} tokens`;
    }
    return val;
  }

  function getContextMaxLimit() {
    if (
      typeof state.llmMaxContext === "number" &&
      Number.isFinite(state.llmMaxContext) &&
      state.llmMaxContext >= 1024
    ) {
      return Math.floor(state.llmMaxContext);
    }
    return DEFAULT_MAX_CONTEXT_LENGTH;
  }

  function clampContextLength(rawVal) {
    const maxCtx = getContextMaxLimit();
    const parsed = Number(rawVal);
    const val = Number.isFinite(parsed) && parsed > 0 ? Math.round(parsed) : 16384;
    return Math.max(1024, Math.min(maxCtx, val));
  }

  function syncContextLengthControls(rawVal = null) {
    const maxCtx = getContextMaxLimit();
    const sliderStep = maxCtx >= 262144 ? 4096 : maxCtx >= 65536 ? 1024 : 512;
    if (els.settingContextLengthSlider) {
      els.settingContextLengthSlider.max = String(maxCtx);
      els.settingContextLengthSlider.step = String(sliderStep);
    }
    if (els.settingContextLength) {
      els.settingContextLength.max = String(maxCtx);
    }
    if (els.settingContextMaxLabel) {
      const sourceTag = state.llmMaxContextSource ? ` (${state.llmMaxContextSource})` : "";
      els.settingContextMaxLabel.textContent = state.llmMaxContext
        ? `Max: ${maxCtx.toLocaleString('en-US')}${sourceTag}`
        : `Max: ${maxCtx.toLocaleString('en-US')}`;
    }
    const baseVal =
      rawVal !== null
        ? rawVal
        : els.settingContextLength?.value ||
          state.currentStory?.settings?.context_length ||
          16384;
    const clamped = clampContextLength(baseVal);
    if (els.settingContextLengthSlider) {
      els.settingContextLengthSlider.value = String(clamped);
    }
    if (els.settingContextLength && document.activeElement !== els.settingContextLength) {
      els.settingContextLength.value = String(clamped);
    }
    return clamped;
  }

  let saveFeedbackTimer = null;
  let adventureSaveTimer = null;
  let adventureSavePromise = null;
  let adventureSaveQueued = false;

  function abortActiveStream() {
    wakeReconnectWait();
    state.pendingStopPromise = null;
    if (state.abortController) {
      const prev = state.abortController;
      state.abortController = null;
      state.isGenerating = false;
      state.userStoppedGeneration = false;
      prev.abort();
      updateControlsState();
    }
  }

  function numInputVal(el, fallback) {
    if (!el || el.value === "") return fallback;
    const n = Number(el.value);
    return Number.isNaN(n) ? fallback : n;
  }

  function readAiSettingsFromForm() {
    const efforts = getActiveReasoningEfforts();
    const effortIdx = Number(els.settingReasoningEffort?.value || 0);
    return {
      temperature: numInputVal(els.settingTemp, 0.85),
      max_tokens: numInputVal(els.settingMaxTokens, 320),
      top_p: numInputVal(els.settingTopP, 0.95),
      top_k: numInputVal(els.settingTopK, 64),
      repeat_penalty: numInputVal(els.settingRepeatPenalty, 1.05),
      presence_penalty: numInputVal(els.settingPresencePenalty, 0),
      frequency_penalty: numInputVal(els.settingFrequencyPenalty, 0),
      context_length: clampContextLength(numInputVal(els.settingContextLength, 16384)),
      auto_summarize: els.settingAutoSummarize.checked,
      memory_bank_enabled: els.settingMemoryBank.checked,
      rag_scene_archive: Boolean(els.settingSceneArchive?.checked),
      raw_model_output: els.settingRawOutput.checked,
      follow_latest_text: els.settingFollowLatest.checked,
      reasoning_effort: efforts[effortIdx]?.key || "off",
      enable_thinking: effortIdx > 0,
      thinking_max_tokens: parseThinkingLimit(els.settingThinkingLimit?.value),
    };
  }

  function flashSavedStatus() {
    if (!els.settingsSaveStatus) return;
    if (saveFeedbackTimer) clearTimeout(saveFeedbackTimer);
    els.settingsSaveStatus.textContent = "Saved ✓";
    els.settingsSaveStatus.classList.add("saved");
    saveFeedbackTimer = setTimeout(() => {
      els.settingsSaveStatus.textContent = "All changes auto-save";
      els.settingsSaveStatus.classList.remove("saved");
    }, 1400);
  }

  function cancelPendingAdventureSave() {
    if (adventureSaveTimer) {
      clearTimeout(adventureSaveTimer);
      adventureSaveTimer = null;
    }
    adventureSaveQueued = false;
  }

  async function flushPendingAdventureSave() {
    if (adventureSaveTimer) {
      clearTimeout(adventureSaveTimer);
      adventureSaveTimer = null;
      if (state.currentStory) {
        await persistAdventureSettings().catch(() => {});
      }
    } else if (adventureSavePromise) {
      await adventureSavePromise.catch(() => {});
    }
  }

  async function persistAiSettingsOnly() {
    const settingsPayload = readAiSettingsFromForm();
    if (state.currentStory) {
      const targetId = state.currentStory.id;
      const data = await api(
        `/api/stories/${encodeURIComponent(targetId)}`,
        {
          method: "PATCH",
          body: JSON.stringify({ settings: settingsPayload, save_as_default: true }),
        }
      );
      if (state.currentStory?.id === targetId && !adventureSavePromise) {
        state.currentStory.settings = data.story.settings;
      }
    } else {
      await api("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({ settings: settingsPayload }),
      });
    }
    flashSavedStatus();
  }

  async function persistAdventureSettings() {
    if (adventureSaveTimer) {
      clearTimeout(adventureSaveTimer);
      adventureSaveTimer = null;
    }
    if (!state.currentStory) {
      await persistAiSettingsOnly();
      return;
    }
    if (adventureSavePromise) {
      adventureSaveQueued = true;
      return adventureSavePromise;
    }
    const targetId = state.currentStory.id;
    const runLoop = async () => {
      do {
        adventureSaveQueued = false;
        if (state.currentStory?.id !== targetId) break;
        const tagsList = (els.storyDetailsTags.value || "")
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean);
        const nextTitle = els.storyDetailsTitle.value.trim() || state.currentStory.title;
        const payload = {
          title: nextTitle,
          description: els.storyDetailsDesc.value,
          tags: tagsList,
          ai_instructions: els.storyAiInstructions.value,
          story_summary: els.storySummaryInput.value,
          plot_essentials: els.plotEssentialsInput.value,
          authors_note: els.authorsNoteInput.value,
          third_person: els.storyThirdPerson.checked,
          character_name: els.storyCharacterName.value.trim(),
          story_cards: state.currentStory.story_cards || [],
          builtin_script: state.currentStory.builtin_script || { enabled: true, library: "", input: "", context: "", output: "" },
          attached_scripts: state.currentStory.attached_scripts || [],
          settings: readAiSettingsFromForm(),
          save_as_default: true,
        };
        const data = await api(
          `/api/stories/${encodeURIComponent(targetId)}`,
          {
            method: "PATCH",
            body: JSON.stringify(payload),
          }
        );
        if (state.currentStory?.id === targetId && !adventureSaveQueued) {
          const curCards = state.currentStory.story_cards;
          const curBuiltin = state.currentStory.builtin_script;
          const curAttached = state.currentStory.attached_scripts;
          Object.assign(state.currentStory, data.story);
          if (
            Array.isArray(curCards) &&
            Array.isArray(data.story.story_cards) &&
            curCards.length === data.story.story_cards.length
          ) {
            curCards.forEach((c, i) => {
              if (data.story.story_cards[i]?.id) c.id = data.story.story_cards[i].id;
            });
            state.currentStory.story_cards = curCards;
          }
          if (curBuiltin) state.currentStory.builtin_script = curBuiltin;
          const serverAttached = Array.isArray(data.story.attached_scripts)
            ? data.story.attached_scripts
            : null;
          if (serverAttached) {
            state.currentStory.attached_scripts = serverAttached;
            renderStoryScriptsPanel();
          } else if (curAttached) {
            state.currentStory.attached_scripts = curAttached;
          }
          els.storyTitle.value = data.story.title || nextTitle;
          updateModeUI();
          renderCommunityStatusPill();
          flashSavedStatus();
        }
      } while (adventureSaveQueued && state.currentStory?.id === targetId);
    };
    adventureSavePromise = runLoop().finally(() => {
      adventureSavePromise = null;
    });
    return adventureSavePromise;
  }

  function scheduleAdventureSave() {
    if (!state.currentStory) return;
    if (adventureSaveTimer) clearTimeout(adventureSaveTimer);
    adventureSaveTimer = setTimeout(() => {
      persistAdventureSettings().catch((err) => showError(err.message));
    }, 400);
  }

  function applyLlmStatusUI(info) {
    const statusTargets = [els.llmPill, els.btnEndpoint];
    statusTargets.forEach((el) => el.classList.remove("ready", "loading", "offline"));
    state.llmReady = info.state === "ready";
    const reportedMaxCtx =
      typeof info.max_context === "number" && info.max_context >= 1024
        ? Math.floor(info.max_context)
        : null;
    const reportedSource = info.max_context_source || null;
    const maxCtxChanged =
      state.llmMaxContext !== reportedMaxCtx ||
      state.llmMaxContextSource !== reportedSource;
    state.llmMaxContext = reportedMaxCtx;
    state.llmMaxContextSource = reportedSource;
    const reportedThinkingMode = ["toggle", "effort", "none"].includes(info.thinking_mode)
      ? info.thinking_mode
      : "none";
    const reportedThinkingLevels =
      reportedThinkingMode === "effort" && Array.isArray(info.thinking_levels) && info.thinking_levels.length > 0
        ? info.thinking_levels.map((x) => String(x || "").trim().toLowerCase()).filter(Boolean)
        : reportedThinkingMode === "effort"
          ? [...DEFAULT_EFFORT_KEYS]
          : [];
    const thinkingLevelsChanged =
      JSON.stringify(state.llmThinkingLevels) !== JSON.stringify(reportedThinkingLevels);
    const thinkingModeChanged = state.llmThinkingMode !== reportedThinkingMode;
    if (thinkingModeChanged || thinkingLevelsChanged) {
      state.llmThinkingMode = reportedThinkingMode;
      state.llmThinkingLevels = reportedThinkingLevels;
      renderThinkingControlVisibility();
      if (reportedThinkingMode === "effort") {
        renderEffortStops();
        const curEffort = state.currentStory?.settings
          ? normalizeReasoningEffort(
              state.currentStory.settings.reasoning_effort,
              state.currentStory.settings.enable_thinking
            )
          : getActiveReasoningEfforts()[Number(els.settingReasoningEffort?.value || 0)]?.key || "off";
        syncReasoningEffortUI(curEffort);
      }
    }
    let statusClass = "offline";
    let statusTitle = info.detail ? `LLM Offline (${info.detail})` : "LLM Offline";
    if (info.state === "ready") {
      statusClass = "ready";
      statusTitle = info.model ? `LLM Ready (${info.model})` : "LLM Ready";
    } else if (info.state === "loading") {
      statusClass = "loading";
      statusTitle = "Loading LLM...";
    }
    statusTargets.forEach((el) => {
      el.classList.add(statusClass);
      el.title = statusTitle;
    });
    const shortModel = info.model ? String(info.model).split("/").pop() : "Model";
    els.endpointBtnLabel.textContent =
      shortModel.length > 22 ? shortModel.slice(0, 20) + "…" : shortModel;
    if (maxCtxChanged) {
      const targetVal =
        state.currentStory?.settings?.context_length ??
        (els.settingContextLength?.value ? Number(els.settingContextLength.value) : 16384);
      syncContextLengthControls(targetVal);
    }
    renderEndpointModelInfo(info);
  }

  function renderEndpointModelInfo(info = {}) {
    if (!els.epModelInfo) return;
    const llmState = info.state || "offline";

    if (els.epInfoStatus) {
      els.epInfoStatus.classList.remove("ready", "loading", "offline", "error");
      let statusCls = "offline";
      let statusText = "Offline";
      if (llmState === "ready") {
        statusCls = "ready";
        statusText = "Ready";
      } else if (llmState === "loading") {
        statusCls = "loading";
        statusText = "Loading";
      } else if (llmState === "error") {
        statusCls = "error";
        statusText = "Error";
      }
      els.epInfoStatus.classList.add(statusCls);
      els.epInfoStatus.textContent = statusText;
      els.epInfoStatus.title = info.detail || "";
    }

    if (els.epInfoContext) {
      els.epInfoContext.textContent = "";
      if (typeof info.max_context === "number" && info.max_context >= 1024) {
        const ctxVal = Math.floor(info.max_context);
        let label = `${ctxVal.toLocaleString('en-US')} tokens`;
        if (ctxVal % 1024 === 0) {
          label += ` (${ctxVal / 1024}k)`;
        }
        els.epInfoContext.appendChild(document.createTextNode(label));
        if (info.max_context_source) {
          const srcSpan = document.createElement("span");
          srcSpan.className = "ep-info-sub";
          srcSpan.textContent = `· ${info.max_context_source}`;
          els.epInfoContext.appendChild(srcSpan);
        }
      } else {
        els.epInfoContext.textContent = llmState === "ready" ? "Unknown" : "—";
      }
    }

    if (els.epInfoThinking) {
      els.epInfoThinking.textContent = "";
      if (llmState !== "ready") {
        els.epInfoThinking.textContent = "—";
      } else if (info.thinking_mode === "effort") {
        const levels =
          Array.isArray(info.thinking_levels) && info.thinking_levels.length > 0
            ? info.thinking_levels
            : DEFAULT_EFFORT_KEYS;
        for (const rawLvl of levels) {
          const key = String(rawLvl || "").trim().toLowerCase();
          const pill = document.createElement("span");
          pill.className = "ep-thinking-pill";
          pill.textContent = EFFORT_META[key]?.label || rawLvl;
          els.epInfoThinking.appendChild(pill);
        }
      } else if (info.thinking_mode === "toggle") {
        for (const lvl of ["Off", "On"]) {
          const pill = document.createElement("span");
          pill.className = "ep-thinking-pill";
          pill.textContent = lvl;
          els.epInfoThinking.appendChild(pill);
        }
        const sub = document.createElement("span");
        sub.className = "ep-info-sub";
        sub.textContent = "(toggle)";
        els.epInfoThinking.appendChild(sub);
      } else {
        const sub = document.createElement("span");
        sub.className = "ep-info-sub";
        sub.textContent = "Not supported";
        els.epInfoThinking.appendChild(sub);
      }
    }
  }

  function populateEndpointModels(models = [], fallbackModel = "") {
    const list = Array.isArray(models)
      ? Array.from(new Set(models.filter(Boolean)))
      : [];
    els.epModelSelect.innerHTML = "";
    if (list.length > 1) {
      els.epModelStatic.classList.add("hidden");
      els.epModelSelect.classList.remove("hidden");
      const current = els.epModelInput.value;
      const selected = list.includes(current)
        ? current
        : list.includes(fallbackModel)
          ? fallbackModel
          : list[0];
      for (const m of list) {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = m;
        if (m === selected) opt.selected = true;
        els.epModelSelect.appendChild(opt);
      }
      els.epModelInput.value = selected;
    } else if (list.length === 1) {
      els.epModelSelect.classList.add("hidden");
      els.epModelStatic.classList.remove("hidden");
      els.epModelInput.value = list[0];
      els.epModelStatic.textContent = list[0];
      els.epModelStatic.title = list[0];
      els.epModelStatic.classList.remove("is-empty");
    } else {
      els.epModelSelect.classList.add("hidden");
      els.epModelStatic.classList.remove("hidden");
      const shown = els.epModelInput.value || fallbackModel || "";
      if (shown) {
        els.epModelStatic.textContent = shown;
        els.epModelStatic.title = shown;
        els.epModelStatic.classList.remove("is-empty");
      } else {
        els.epModelStatic.textContent = "No model detected";
        els.epModelStatic.title = "";
        els.epModelStatic.classList.add("is-empty");
      }
    }
  }

  function showEndpointMsg(msg, isOk = false) {
    if (!msg) {
      els.epStatusMsg.classList.add("hidden");
      els.epStatusMsg.textContent = "";
      els.epStatusMsg.classList.remove("ep-status-ok");
      return;
    }
    els.epStatusMsg.textContent = msg;
    els.epStatusMsg.classList.toggle("ep-status-ok", Boolean(isOk));
    els.epStatusMsg.classList.remove("hidden");
  }

  async function openEndpointModal() {
    epClearKeyFlag = false;
    showEndpointMsg("");
    els.endpointModal.classList.remove("hidden");
    try {
      const [cfgRes, statusRes, settingsRes] = await Promise.all([
        api("/api/llm/config"),
        api("/api/llm/status"),
        api("/api/settings").catch(() => ({})),
      ]);
      const rpgRag = settingsRes?.rpg_rag || {};
      const embEnEl = document.getElementById("ep-rpg-emb-enabled");
      const embFieldsEl = document.getElementById("ep-rpg-emb-fields");
      const embUrlEl = document.getElementById("ep-rpg-emb-url");
      const embModelEl = document.getElementById("ep-rpg-emb-model");
      const embKeyEl = document.getElementById("ep-rpg-emb-key");
      const embOvEl = document.getElementById("ep-rpg-emb-override");
      if (embEnEl) {
        embEnEl.checked = Boolean(rpgRag.embedding_enabled);
        if (embFieldsEl) embFieldsEl.classList.toggle("hidden", !embEnEl.checked);
        if (!embEnEl.dataset.bound) {
          embEnEl.dataset.bound = "1";
          embEnEl.addEventListener("change", () => {
            if (embFieldsEl) embFieldsEl.classList.toggle("hidden", !embEnEl.checked);
          });
        }
      }
      if (embUrlEl) embUrlEl.value = rpgRag.embedding_url || "";
      if (embModelEl) embModelEl.value = rpgRag.embedding_model || "";
      if (embKeyEl) {
        embKeyEl.value = "";
        embKeyEl.placeholder = rpgRag.embedding_api_key_set
          ? `Saved (${rpgRag.embedding_api_key}) — type to replace`
          : "API key (optional)";
      }
      if (embOvEl) embOvEl.value = state.currentStory?.settings?.embedding_override || "inherit";
      const cfg = cfgRes.config || {};
      els.epUrlInput.value = cfg.llm_url || "http://127.0.0.1:8080";
      els.epKeyInput.value = "";
      els.epKeyInput.placeholder = cfg.has_api_key
        ? `Saved (${cfg.api_key_preview}) — type to replace`
        : "Optional (leave blank for local servers)";
      els.btnEpClearKey.classList.toggle("hidden", !cfg.has_api_key);
      els.epModelInput.value = cfg.model || statusRes.model || "";
      populateEndpointModels(statusRes.available_models || [], statusRes.model || cfg.model || "");
      applyLlmStatusUI(statusRes);
    } catch (err) {
      showEndpointMsg(err.message);
    }
  }

  let llmPollInFlight = false;

  async function pollLlmStatus({ force = false } = {}) {
    if (llmPollInFlight) return;
    if (!force && document.hidden) return;
    llmPollInFlight = true;
    try {
      const info = await api("/api/llm/status");
      applyLlmStatusUI(info);
    } catch {
      state.llmReady = false;
      updateControlsState();
      [els.llmPill, els.btnEndpoint].forEach((el) => {
        el.classList.remove("ready", "loading");
        el.classList.add("offline");
        el.title = "Server Offline";
      });
    } finally {
      llmPollInFlight = false;
    }
  }

  function wireEvents() {
    let composerTapHadInputFocus = false;
    const isComposerTextInput = (el) => el === els.playerInput || el === els.retryChangesInput;
    const restoreComposerFocus = () => {
      if (composerTapHadInputFocus && !isComposerTextInput(document.activeElement)) {
        els.playerInput.focus({ preventScroll: true });
      }
      composerTapHadInputFocus = false;
    };

    if (els.composer) {
      els.composer.addEventListener("pointerdown", (e) => {
        if (isComposerTextInput(e.target)) return;
        composerTapHadInputFocus = document.activeElement === els.playerInput;
      });

      // Keep the active textarea focused when tapping anywhere on the composer bar
      // (mode switcher, quick actions, send buttons, or bar gaps) so mobile keyboards stay open.
      els.composer.addEventListener("mousedown", (e) => {
        if (isComposerTextInput(e.target)) return;
        if (document.activeElement === els.playerInput) {
          composerTapHadInputFocus = true;
        }
        e.preventDefault();
      });

      els.composer.addEventListener("click", restoreComposerFocus);
    }

    els.modeSwitcher.addEventListener("click", (e) => {
      if (els.modeSwitcher.classList.contains("expanded")) return;
      e.stopPropagation();
      composerTapHadInputFocus = false;
      setModeExpanded(true);
    });

    els.btnModeCollapse.addEventListener("click", (e) => {
      e.stopPropagation();
      setModeExpanded(false);
      restoreComposerFocus();
    });

    els.modeBtns.forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (!els.modeSwitcher.classList.contains("expanded")) {
          composerTapHadInputFocus = false;
          setModeExpanded(true);
          return;
        }
        composerTapHadInputFocus = false;
        setMode(btn.dataset.mode);
      });
    });

    document.addEventListener("selectionchange", () => {
      const editorEl = getActiveInlineEditor();
      if (!editorEl) return;
      const sel = window.getSelection();
      if (sel && sel.rangeCount > 0) {
        const range = sel.getRangeAt(0);
        if (editorEl.contains(range.startContainer)) {
          state.inlineEditRange = range.cloneRange();
        }
      }
    });

    document.addEventListener("click", (e) => {
      if (els.modeSwitcher.classList.contains("expanded") && !els.modeSwitcher.contains(e.target)) {
        setModeExpanded(false);
      }
      if (state.activeToolbarSegmentId && !e.target.closest(".segment") && !e.target.closest("#segment-action-bar")) {
        state.activeToolbarSegmentId = null;
        els.storyFeed.querySelectorAll(".segment.toolbar-open").forEach((node) => {
          node.classList.remove("toolbar-open");
        });
        renderSegmentActionBar();
      }
    });

    els.playerInput.addEventListener("input", () => {
      updateModeUI();
      els.playerInput.style.height = "auto";
      els.playerInput.style.height = Math.min(180, Math.max(56, els.playerInput.scrollHeight)) + "px";
    });

    els.playerInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        if (!state.isGenerating && !els.playerInput.value.trim()) return;
        handleSend();
      }
    });

    els.errorBanner?.addEventListener("click", () => showError(""));

    const handleEscapeKey = () => {
      if (!els.scriptEditorModal.classList.contains("hidden")) {
        els.scriptEditorModal.classList.add("hidden");
        return true;
      }
      if (!els.endpointModal.classList.contains("hidden")) {
        els.endpointModal.classList.add("hidden");
        return true;
      }
      if (!els.importModal.classList.contains("hidden")) {
        els.importModal.classList.add("hidden");
        return true;
      }
      if (!els.playSetupModal.classList.contains("hidden")) {
        els.playSetupModal.classList.add("hidden");
        state.playSetup = null;
        return true;
      }
      if (els.scenarioPreviewModal && !els.scenarioPreviewModal.classList.contains("hidden")) {
        closeScenarioPreview();
        return true;
      }
      if (!els.contextModal.classList.contains("hidden")) {
        els.contextModal.classList.add("hidden");
        return true;
      }
      if (!els.scenarioModal.classList.contains("hidden")) {
        closeScenarioModal();
        return true;
      }
      if (els.drawerChronicle && !els.drawerChronicle.classList.contains("hidden")) {
        els.drawerChronicle.classList.add("hidden");
        return true;
      }
      if (!els.drawerSettings.classList.contains("hidden")) {
        els.drawerSettings.classList.add("hidden");
        return true;
      }
      if (els.homeTagPopover && !els.homeTagPopover.classList.contains("hidden")) {
        els.homeTagPopover.classList.add("hidden");
        els.btnHomeTagFilter?.setAttribute("aria-expanded", "false");
        return true;
      }
      if (!els.retryChangesBar.classList.contains("hidden")) {
        els.retryChangesBar.classList.add("hidden");
        return true;
      }
      if (state.editingSegmentId) {
        cancelInlineEdit();
        return true;
      }
      if (state.activeToolbarSegmentId) {
        state.activeToolbarSegmentId = null;
        els.storyFeed.querySelectorAll(".segment.toolbar-open").forEach((node) => {
          node.classList.remove("toolbar-open");
        });
        renderSegmentActionBar();
        return true;
      }
      return false;
    };

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (handleEscapeKey()) {
          e.preventDefault();
        }
        return;
      }
      const hasOpenModal = [
        els.scenarioModal,
        els.scenarioPreviewModal,
        els.contextModal,
        els.playSetupModal,
        els.scriptEditorModal,
        els.importModal,
        els.endpointModal,
      ].some((m) => m && !m.classList.contains("hidden"));
      if (state.activeView !== "play" || hasOpenModal) return;
      if (e.altKey && e.key === "1") {
        e.preventDefault();
        setMode("do");
      } else if (e.altKey && e.key === "2") {
        e.preventDefault();
        setMode("say");
      } else if (e.altKey && e.key === "3") {
        e.preventDefault();
        setMode("story");
      } else if (e.altKey && e.key === "4") {
        e.preventDefault();
        setMode("guide");
      }
    });

    const bindStoryActionButton = (btnEl, endpoint) => {
      btnEl.addEventListener("click", () =>
        runStoryMutation(async (targetId) => {
          const data = await api(
            `/api/stories/${encodeURIComponent(targetId)}/${endpoint}`,
            { method: "POST", body: "{}" }
          );
          if (state.currentStory?.id !== targetId) return;
          state.currentStory = data.story;
          renderStoryFeed();
          refreshStoriesList();
          if (isChronicleAttachedToStory(state.currentStory)) {
            refreshChronicle({ storyId: targetId }).catch(() => {});
          }
        })
      );
    };

    els.btnSend.addEventListener("click", handleSend);
    els.btnAddOnly.addEventListener("click", appendOnly);
    bindStoryActionButton(els.btnErase, "erase");
    els.btnRetry.addEventListener("click", () => streamGenerate({ retry: true }));
    els.btnRetryChanges.addEventListener("click", () => {
      els.retryChangesBar.classList.toggle("hidden");
      if (!els.retryChangesBar.classList.contains("hidden")) {
        els.retryChangesInput.focus();
      }
    });
    els.btnCancelRetryChanges.addEventListener("click", () => {
      const hadRetryFocus = document.activeElement === els.retryChangesInput;
      els.retryChangesBar.classList.add("hidden");
      if (hadRetryFocus) {
        els.playerInput.focus({ preventScroll: true });
      }
    });
    const submitRetryChanges = async () => {
      const inst = els.retryChangesInput.value.trim();
      els.retryChangesBar.classList.add("hidden");
      els.retryChangesInput.value = "";
      await streamGenerate({ retry: true, retryInstructions: inst });
    };
    els.btnSubmitRetryChanges.addEventListener("click", submitRetryChanges);
    els.retryChangesInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        submitRetryChanges();
      }
    });

    els.btnContextNext.addEventListener("click", () => openContextViewer("next"));
    els.btnContextLast.addEventListener("click", () => openContextViewer("last"));

    bindStoryActionButton(els.btnUndo, "undo");
    bindStoryActionButton(els.btnRedo, "redo");

    els.storyTitle.addEventListener("change", async () => {
      if (!state.currentStory) return;
      const targetId = state.currentStory.id;
      try {
        const data = await api(
          `/api/stories/${encodeURIComponent(targetId)}`,
          {
            method: "PATCH",
            body: JSON.stringify({ title: els.storyTitle.value }),
          }
        );
        if (state.currentStory?.id === targetId) {
          state.currentStory = data.story;
          els.storyDetailsTitle.value = data.story.title || els.storyTitle.value;
        }
        refreshStoriesList();
      } catch (err) {
        showError(err.message);
      }
    });

    els.btnHome.addEventListener("click", () => {
      cancelPendingStoryLoad();
      abortActiveStream();
      flushPendingAdventureSave();
      state.chatSetup = null;
      setActiveView("home");
    });
    els.homeTabs.forEach((tab) => {
      tab.addEventListener("click", () => setHomeTab(tab.dataset.homeTab));
    });
    if (els.homeSearchInput) {
      els.homeSearchInput.addEventListener("input", () => {
        setHomeSearch(els.homeSearchInput.value);
      });
      els.homeSearchInput.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && state.homeSearch) {
          e.preventDefault();
          e.stopPropagation();
          setHomeSearch("");
        }
      });
    }
    if (els.btnHomeSearchClear) {
      els.btnHomeSearchClear.addEventListener("click", () => {
        setHomeSearch("");
        if (els.homeSearchInput) els.homeSearchInput.focus();
      });
    }
    if (els.homeSortSelect) {
      els.homeSortSelect.addEventListener("change", () => {
        state.homeSort = els.homeSortSelect.value || "newest";
        renderStoriesList();
        renderScenariosGrid();
      });
    }
    if (els.btnHomeTagFilter && els.homeTagPopover) {
      els.btnHomeTagFilter.addEventListener("click", (e) => {
        e.stopPropagation();
        const isHidden = els.homeTagPopover.classList.toggle("hidden");
        els.btnHomeTagFilter.setAttribute("aria-expanded", String(!isHidden));
      });
      document.addEventListener("click", (e) => {
        if (
          !els.homeTagPopover.classList.contains("hidden") &&
          !els.homeTagFilterWrap?.contains(e.target)
        ) {
          els.homeTagPopover.classList.add("hidden");
          els.btnHomeTagFilter.setAttribute("aria-expanded", "false");
        }
      });
    }
    if (els.btnHomeTagClear) {
      els.btnHomeTagClear.addEventListener("click", (e) => {
        e.stopPropagation();
        state.homeTagFilters = [];
        renderScenariosGrid();
      });
    }
    els.btnHomeCreateScenario.addEventListener("click", () => {
      resetScenarioForm();
      openScenarioModal();
    });
    els.btnHomeImportScenario.addEventListener("click", () => {
      els.importError.classList.add("hidden");
      els.importUrlInput.value = "";
      els.importJsonInput.value = "";
      els.importFileInput.value = "";
      if (els.importFileName) els.importFileName.textContent = "No file chosen";
      els.importModal.classList.remove("hidden");
    });

    els.btnCloseScenarios.addEventListener("click", closeScenarioModal);
    els.scenarioModal.addEventListener("click", (e) => {
      if (e.target === els.scenarioModal) closeScenarioModal();
    });

    els.btnCancelEditScenario.addEventListener("click", () => {
      resetScenarioForm();
      closeScenarioModal();
    });
    const handleSaveScenarioAction = async (playAfter) => {
      els.btnSaveScenario.disabled = true;
      els.btnSavePlayScenario.disabled = true;
      try {
        const sc = await saveScenarioForm();
        if (sc) {
          if (playAfter) {
            await initiatePlayScenario(sc);
          } else {
            closeScenarioModal();
          }
        }
      } catch (err) {
        showScenarioError(err.message);
      } finally {
        els.btnSaveScenario.disabled = false;
        els.btnSavePlayScenario.disabled = false;
      }
    };
    els.btnSaveScenario.addEventListener("click", () => handleSaveScenarioAction(false));
    els.btnSavePlayScenario.addEventListener("click", () => handleSaveScenarioAction(true));
    els.btnAutoTagScenario?.addEventListener("click", async () => {
      if (!state.editingScenarioId) return;
      const prevText = els.btnAutoTagScenario.textContent;
      els.btnAutoTagScenario.disabled = true;
      els.btnAutoTagScenario.textContent = "Tagging...";
      showScenarioError("");
      try {
        const res = await api(
          `/api/scenarios/${encodeURIComponent(state.editingScenarioId)}/auto-tags`,
          { method: "POST", body: JSON.stringify({}) }
        );
        if (els.scenarioTagsInput) {
          els.scenarioTagsInput.value = (res.tags || []).join(", ");
        }
        await refreshScenariosList();
      } catch (err) {
        showScenarioError(err.message);
      } finally {
        els.btnAutoTagScenario.disabled = false;
        els.btnAutoTagScenario.textContent = prevText;
      }
    });

    els.scenarioTypeSelect.addEventListener("change", updateScenarioTypeUI);
    els.btnAddScenarioChoice.addEventListener("click", () => {
      state.editingScenarioChoices.push(makeBlankChoice());
      renderScenarioChoicesList();
    });
    els.btnAddScenarioCard.addEventListener("click", () => {
      state.editingScenarioCards.push({
        id: Math.random().toString(16).slice(2, 10),
        title: "",
        card_type: "Custom",
        keys: "",
        entry: "",
      });
      renderScenarioCardsList();
    });

    els.storyCardsSearch.addEventListener("input", renderStoryCardsList);
    els.storyCardsTypeFilter.addEventListener("change", renderStoryCardsList);

    const closePlaySetupModal = () => {
      els.playSetupModal.classList.add("hidden");
      state.playSetup = null;
    };
    els.btnClosePlaySetup.addEventListener("click", closePlaySetupModal);
    els.playSetupModal.addEventListener("click", (e) => {
      if (e.target === els.playSetupModal) closePlaySetupModal();
    });
    els.btnCloseScenarioPreview?.addEventListener("click", closeScenarioPreview);
    els.btnScenarioPreviewClose?.addEventListener("click", closeScenarioPreview);
    els.scenarioPreviewModal?.addEventListener("click", (e) => {
      if (e.target === els.scenarioPreviewModal) closeScenarioPreview();
    });
    els.btnScenarioPreviewEdit?.addEventListener("click", async () => {
      const sc = state.previewScenario;
      closeScenarioPreview();
      if (sc) {
        try {
          const full = await ensureFullScenario(sc);
          loadScenarioIntoEditor(full);
          openScenarioModal();
          els.scenarioNameInput.focus();
        } catch (err) {
          showError(err.message);
        }
      }
    });
    els.btnScenarioPreviewPlay?.addEventListener("click", () => {
      const sc = state.previewScenario;
      closeScenarioPreview();
      if (sc) initiatePlayScenario(sc);
    });
        const bindSetupScriptToggle = (btnEl, prop) => {
      btnEl?.addEventListener("click", () => {
        if (!state.playSetup) return;
        state.playSetup[prop] = !state.playSetup[prop];
        syncPlaySetupScriptPills(state.playSetup);
      });
    };
    bindSetupScriptToggle(els.btnSetupInnerSelf, "enableInnerSelf");
    bindSetupScriptToggle(els.btnSetupAutoCards, "enableAutoCards");
    els.btnCancelPlaySetup.addEventListener("click", closePlaySetupModal);
    els.btnBackPlaySetup.addEventListener("click", () => {
      const ps = state.playSetup;
      if (!ps) return;
      if (ps.ccStep > 0) {
        ps.ccStep -= 1;
      } else {
        ps.ccPhase = "gate";
      }
      ps.ccSearch = "";
      renderPlaySetupModal();
    });
    els.btnNextPlaySetup.addEventListener("click", () => {
      const ps = state.playSetup;
      if (!ps) return;
      ps.ccStep = (ps.ccStep || 0) + 1;
      ps.ccSearch = "";
      renderPlaySetupModal();
    });
    els.btnConfirmPlaySetup.addEventListener("click", async () => {
      const ps = state.playSetup;
      if (!ps) return;
      const sc = ps.scenario;
      const origLabel = els.btnConfirmPlaySetup.textContent;
      els.btnConfirmPlaySetup.disabled = true;
      if (ps.enableInnerSelf || ps.enableAutoCards) {
        els.btnConfirmPlaySetup.textContent = "Preparing Scripts...";
      }
      try {
        await startStoryFromScenario(sc.id, {
          placeholderAnswers: ps.answers,
          selectedCardIds: Array.from(ps.selectedCardIds),
          autoGenerate: true,
          enableInnerSelf: Boolean(ps.enableInnerSelf),
          enableAutoCards: Boolean(ps.enableAutoCards),
          attachedScripts: serializeSetupScriptPills(ps.scriptPills),
        });
      } catch (err) {
        showError(err.message);
      } finally {
        els.btnConfirmPlaySetup.disabled = false;
        els.btnConfirmPlaySetup.textContent = origLabel;
      }
    });

    els.btnSettings.addEventListener("click", () => {
      const willOpen = els.drawerSettings.classList.contains("hidden");
      els.drawerSettings.classList.toggle("hidden", !willOpen);
      if (willOpen && els.drawerChronicle) {
        els.drawerChronicle.classList.add("hidden");
      }
    });
    els.btnCloseSettings.addEventListener("click", () => {
      els.drawerSettings.classList.add("hidden");
    });

    if (els.btnChronicle) {
      els.btnChronicle.addEventListener("click", () => {
        const willOpen = els.drawerChronicle.classList.contains("hidden");
        els.drawerChronicle.classList.toggle("hidden", !willOpen);
        if (willOpen) {
          els.drawerSettings.classList.add("hidden");
          setChronicleTab(state.chronicleTab || "clock");
          renderChronicleDrawer();
          const sid = state.currentStory?.id;
          if (sid) {
            refreshChronicle({ storyId: sid }).catch((err) => {
              if (state.currentStory?.id !== sid) return;
              state.chronicleError = err.message || "Could not load Chronicle";
              renderChronicleDrawer();
            });
          }
        }
      });
    }
    if (els.btnCloseChronicle) {
      els.btnCloseChronicle.addEventListener("click", () => {
        els.drawerChronicle.classList.add("hidden");
      });
    }
    if (els.btnChronicleRefresh) {
      els.btnChronicleRefresh.addEventListener("click", async () => {
        const sid = state.currentStory?.id;
        if (!sid) return;
        state.chronicleError = "";
        try {
          await api(`/api/stories/${encodeURIComponent(sid)}/chronicle/update`, { method: "POST", body: "{}" });
          if (state.currentStory?.id !== sid) return;
          watchChronicleUpdate(sid);
        } catch (err) {
          if (state.currentStory?.id !== sid) return;
          state.chronicleError = err.message || "Could not trigger update";
          renderChronicleDrawer();
        }
      });
    }
    els.chronicleTabs.forEach((tab) => {
      tab.addEventListener("click", () => setChronicleTab(tab.dataset.chronicleTab));
    });

    els.settingsMainTabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        const target = tab.dataset.settingsTab;
        els.settingsMainTabs.forEach((t) => {
          const active = t === tab;
          t.classList.toggle("active", active);
          t.setAttribute("aria-selected", String(active));
        });
        els.settingsPaneAdventure.classList.toggle("hidden", target !== "adventure");
        els.settingsPaneAi.classList.toggle("hidden", target !== "ai");
      });
    });

    els.drawerTabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        const target = tab.dataset.drawerTab;
        els.drawerTabs.forEach((t) => {
          const active = t === tab;
          t.classList.toggle("active", active);
          t.setAttribute("aria-selected", String(active));
        });
        els.tabPanePlot.classList.toggle("hidden", target !== "plot");
        els.tabPaneCards.classList.toggle("hidden", target !== "cards");
        els.tabPaneScripts.classList.toggle("hidden", target !== "scripts");
        els.tabPaneDetails.classList.toggle("hidden", target !== "details");
      });
    });

    els.btnExportCards.addEventListener("click", async () => {
      const targetId = state.currentStory?.id;
      const targetTitle = state.currentStory?.title || "story_cards";
      if (!targetId) return;
      els.btnExportCards.disabled = true;
      try {
        const data = await api(`/api/stories/${encodeURIComponent(targetId)}/cards/export`);
        const blob = new Blob([JSON.stringify(data.cards, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${targetTitle.replace(/[^a-z0-9_-]/gi, "_")}_cards.json`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch (err) {
        if (state.currentStory?.id === targetId) showError(err.message);
      } finally {
        els.btnExportCards.disabled = false;
      }
    });

    els.btnImportCards.addEventListener("click", () => {
      if (!state.currentStory) return;
      els.importCardsFileInput.value = "";
      els.importCardsFileInput.click();
    });

    els.importCardsFileInput.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      const targetId = state.currentStory?.id;
      if (!file || !targetId) return;
      try {
        const parsed = JSON.parse(await file.text());
        if (state.currentStory?.id !== targetId) return;
        if (!Array.isArray(parsed)) {
          showError("Story Cards import expects a JSON array.");
          return;
        }
        const existingCount = (state.currentStory.story_cards || []).length;
        if (
          existingCount > 0 &&
          !window.confirm(
            `Replace all ${existingCount} existing Story Card(s) with ${parsed.length} imported card(s)?`
          )
        ) {
          return;
        }
        if (state.currentStory?.id !== targetId) return;
        const res = await api(
          `/api/stories/${encodeURIComponent(targetId)}/cards/import`,
          { method: "POST", body: JSON.stringify({ cards: parsed }) }
        );
        if (state.currentStory?.id !== targetId) return;
        state.currentStory = res.story;
        renderStoryCardsList();
      } catch (err) {
        if (state.currentStory?.id === targetId) {
          showError(`Could not import Story Cards: ${err.message}`);
        }
      }
    });

    els.btnDownloadAdventure.addEventListener("click", () => {
      if (!state.currentStory) return;
      window.location.href = `/api/stories/${encodeURIComponent(state.currentStory.id)}/export`;
    });

    els.storyBuiltinEnabled.addEventListener("change", () => {
      if (!state.currentStory) return;
      if (!state.currentStory.builtin_script) state.currentStory.builtin_script = {};
      state.currentStory.builtin_script.enabled = els.storyBuiltinEnabled.checked;
      persistAdventureSettings().catch((err) => showError(err.message));
    });
    els.btnEditStoryBuiltinScript.addEventListener("click", () => openScriptEditor("story_builtin"));
    els.btnEditScenarioScript.addEventListener("click", () => openScriptEditor("scenario_builtin"));
    els.btnNewReusableScript.addEventListener("click", () => openScriptEditor("new_reusable"));

    const installCommunityScriptForStory = async (btn, kind, labelText) => {
      if (!state.currentStory) return;
      btn.disabled = true;
      btn.textContent = "Installing...";
      try {
        if (!Array.isArray(state.currentStory.attached_scripts)) {
          state.currentStory.attached_scripts = [];
        }
        const attached = state.currentStory.attached_scripts;
        const hasIS = attached.some((x) => x.script_id === "community-inner-self" || x.script_id === "community-inner-self-ac");
        const hasAC = attached.some((x) => x.script_id === "community-auto-cards" || x.script_id === "community-inner-self-ac");
        const shouldCombo =
          (kind === "inner_self" && hasAC) || (kind === "auto_cards" && hasIS);
        const reqBody = shouldCombo
          ? { kind: "inner_self", include_ac: true }
          : { kind };
        const res = await api("/api/scripts/install-community", {
          method: "POST",
          body: JSON.stringify(reqBody),
        });
        await refreshScriptsList();
        const sid = res.script?.id;
        if (sid) {
          const communityIds = new Set(["community-inner-self", "community-inner-self-ac", "community-auto-cards"]);
          if (sid === "community-inner-self-ac") {
            state.currentStory.attached_scripts = state.currentStory.attached_scripts.filter(
              (x) => !communityIds.has(x.script_id)
            );
          }
          if (!state.currentStory.attached_scripts.some((x) => x.script_id === sid)) {
            state.currentStory.attached_scripts.push({ script_id: sid, enabled: true });
          }
          renderStoryScriptsPanel();
          await persistAdventureSettings();
        }
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = labelText;
      }
    };
    els.btnInstallInnerSelf.addEventListener("click", () =>
      installCommunityScriptForStory(els.btnInstallInnerSelf, "inner_self", "+ Inner Self (🎭)")
    );
    els.btnInstallAutoCards.addEventListener("click", () =>
      installCommunityScriptForStory(els.btnInstallAutoCards, "auto_cards", "+ Auto-Cards")
    );

    els.btnAttachStoryScript.addEventListener("click", () => {
      if (!state.currentStory) return;
      const scriptId = els.storyAttachScriptSelect.value;
      if (!scriptId) {
        showError("Select a script to attach.");
        return;
      }
      if (!Array.isArray(state.currentStory.attached_scripts)) state.currentStory.attached_scripts = [];
      if (state.currentStory.attached_scripts.some((x) => x.script_id === scriptId)) {
        showError("That script is already attached.");
        return;
      }
      if (state.currentStory.attached_scripts.length >= 10) {
        showError("Maximum of 10 scripts can be attached to an adventure.");
        return;
      }
      const conflicts = findEnabledConflicts(state.currentStory.attached_scripts, scriptId);
      if (conflicts.length > 0) {
        showError(
          `Cannot enable ${getScriptPillMeta(scriptId).label} while ${conflicts.map((c) => getScriptPillMeta(c.script_id).label).join(", ")} is enabled.`
        );
        return;
      }
      state.currentStory.attached_scripts.push({ script_id: scriptId, enabled: true });
      renderStoryScriptsPanel();
      renderCommunityStatusPill();
      persistAdventureSettings().catch((err) => showError(err.message));
    });

    els.btnAttachScenarioScript.addEventListener("click", () => {
      const scriptId = els.scenarioAttachScriptSelect.value;
      if (!scriptId) {
        showScenarioError("Select a script to attach.");
        return;
      }
      if (state.editingScenarioAttachedScripts.some((x) => x.script_id === scriptId)) {
        showScenarioError("That script is already attached.");
        return;
      }
      if (state.editingScenarioAttachedScripts.length >= 10) {
        showScenarioError("Maximum of 10 scripts can be attached to a scenario.");
        return;
      }
      const conflicts = findEnabledConflicts(state.editingScenarioAttachedScripts, scriptId);
      if (conflicts.length > 0) {
        showScenarioError(
          `Cannot enable ${getScriptPillMeta(scriptId).label} while ${conflicts.map((c) => getScriptPillMeta(c.script_id).label).join(", ")} is enabled.`
        );
        return;
      }
      showScenarioError("");
      state.editingScenarioAttachedScripts.push({ script_id: scriptId, enabled: true });
      state.editingScenarioScriptsOverridden = true;
      renderScenarioScriptsPanel();
    });

    els.btnClearScenarioScripts?.addEventListener("click", () => {
      state.editingScenarioAttachedScripts = [];
      state.editingScenarioScriptsOverridden = true;
      renderScenarioScriptsPanel();
    });

    els.btnRedetectScenarioScripts?.addEventListener("click", async () => {
      if (!state.editingScenarioId) return;
      const btn = els.btnRedetectScenarioScripts;
      const orig = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Detecting...";
      try {
        const data = await api(
          `/api/scenarios/${encodeURIComponent(state.editingScenarioId)}/auto-scripts`,
          { method: "POST", body: JSON.stringify({ reset: true }) }
        );
        const sc = data.scenario;
        if (sc) {
          state.editingScenarioAttachedScripts = (sc.attached_scripts || []).map((x) => ({ ...x }));
          state.editingScenarioScriptsOverridden = Boolean(sc.scripts_overridden);
          renderScenarioScriptsPanel();
          await refreshScenariosList();
        }
      } catch (err) {
        showScenarioError(err.message || "Failed to re-detect scripts.");
      } finally {
        btn.disabled = false;
        btn.textContent = orig;
      }
    });

    els.btnClearStoryLogs.addEventListener("click", async () => {
      const targetId = state.currentStory?.id;
      if (!targetId) return;
      els.btnClearStoryLogs.disabled = true;
      try {
        const data = await api(`/api/stories/${encodeURIComponent(targetId)}`, {
          method: "PATCH",
          body: JSON.stringify({ clear_logs: true }),
        });
        if (state.currentStory?.id !== targetId) return;
        state.currentStory = data.story;
        renderStoryScriptsPanel();
      } catch (err) {
        if (state.currentStory?.id === targetId) showError(err.message);
      } finally {
        els.btnClearStoryLogs.disabled = false;
      }
    });

    els.scriptHookTabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        if (!state.scriptEditor) return;
        state.scriptEditor.draft[state.scriptEditor.hook] = els.scriptCodeEditor.value;
        const nextHook = tab.dataset.hookTab;
        state.scriptEditor.hook = nextHook;
        els.scriptHookTabs.forEach((t) => t.classList.toggle("active", t === tab));
        els.scriptCodeEditor.value = state.scriptEditor.draft[nextHook] || "";
      });
    });

    els.btnCloseScriptEditor.addEventListener("click", () => els.scriptEditorModal.classList.add("hidden"));
    els.btnCancelScriptEditor.addEventListener("click", () => els.scriptEditorModal.classList.add("hidden"));
    els.scriptEditorModal.addEventListener("click", (e) => {
      if (e.target === els.scriptEditorModal) els.scriptEditorModal.classList.add("hidden");
    });

    els.btnRunScriptTest.addEventListener("click", async () => {
      if (!state.scriptEditor) return;
      const se = state.scriptEditor;
      se.draft[se.hook] = els.scriptCodeEditor.value;
      const hook = els.scriptTestHook.value;
      const isScenarioTarget = se.target === "scenario_builtin";
      const origLabel = els.btnRunScriptTest.textContent;
      els.btnRunScriptTest.disabled = true;
      els.btnRunScriptTest.textContent = "Testing...";
      try {
        const res = await api("/api/scripts/test", {
          method: "POST",
          body: JSON.stringify({
            hook,
            code: se.draft[hook] || "",
            library: se.draft.library || "",
            text: els.scriptTestInput.value,
            state: isScenarioTarget ? {} : (state.currentStory?.script_state || {}),
            story_cards: isScenarioTarget
              ? (state.editingScenarioCards || [])
              : (state.currentStory?.story_cards || []),
            quests: isScenarioTarget ? [] : (state.currentStory?.quests || []),
          }),
        });
        els.scriptTestOutput.textContent = JSON.stringify(res, null, 2);
        els.scriptTestOutput.classList.remove("hidden");
      } catch (err) {
        showError(err.message);
      } finally {
        els.btnRunScriptTest.disabled = false;
        els.btnRunScriptTest.textContent = origLabel;
      }
    });

    els.btnSaveScriptEditor.addEventListener("click", async () => {
      const se = state.scriptEditor;
      if (!se) return;
      se.draft[se.hook] = els.scriptCodeEditor.value;
      if (se.target === "scenario_builtin") {
        state.editingScenarioBuiltinScript = { ...se.draft };
        renderScenarioScriptsPanel();
        els.scriptEditorModal.classList.add("hidden");
        return;
      }
      const origLabel = els.btnSaveScriptEditor.textContent;
      els.btnSaveScriptEditor.disabled = true;
      els.btnSaveScriptEditor.textContent = "Saving...";
      try {
        if (se.target === "story_builtin" && state.currentStory) {
          const targetId = state.currentStory.id;
          const nextBuiltin = { ...se.draft };
          const data = await api(`/api/stories/${encodeURIComponent(targetId)}`, {
            method: "PATCH",
            body: JSON.stringify({ builtin_script: nextBuiltin }),
          });
          if (state.currentStory?.id === targetId) {
            state.currentStory = data.story;
            renderStoryScriptsPanel();
            flashSavedStatus();
          }
          els.scriptEditorModal.classList.add("hidden");
          return;
        }
        const payload = {
          name: els.scriptMetaName.value.trim() || "Untitled Script",
          version: els.scriptMetaVersion.value.trim() || "1.0",
          description: els.scriptMetaDesc.value.trim(),
          library: se.draft.library || "",
          input: se.draft.input || "",
          context: se.draft.context || "",
          output: se.draft.output || "",
        };
        if (se.target === "new_reusable") {
          const res = await api("/api/scripts", { method: "POST", body: JSON.stringify(payload) });
          if (state.currentStory) {
            if (!Array.isArray(state.currentStory.attached_scripts)) state.currentStory.attached_scripts = [];
            if (state.currentStory.attached_scripts.length < 10) {
              state.currentStory.attached_scripts.push({ script_id: res.script.id, enabled: true });
            }
            await persistAdventureSettings();
          }
        } else if (se.target === "reusable" && se.draft.id) {
          await api(`/api/scripts/${encodeURIComponent(se.draft.id)}`, {
            method: "PATCH",
            body: JSON.stringify(payload),
          });
        }
        if (se.target === "new_reusable" || (se.target === "reusable" && se.draft.id)) {
          const scriptsRes = await api("/api/scripts");
          state.scripts = scriptsRes.scripts || [];
        }
        renderStoryScriptsPanel();
        renderScenarioScriptsPanel();
        renderCommunityStatusPill();
        els.scriptEditorModal.classList.add("hidden");
      } catch (err) {
        showError(err.message);
      } finally {
        els.btnSaveScriptEditor.disabled = false;
        els.btnSaveScriptEditor.textContent = origLabel;
      }
    });

    if (els.communityStatusPill) {
      els.communityStatusPill.addEventListener("click", () => {
        if (!state.currentStory) return;
        els.drawerSettings.classList.remove("hidden");
        const scriptsTab = document.querySelector('.drawer-tab[data-drawer-tab="scripts"]');
        if (scriptsTab) scriptsTab.click();
      });
    }

    async function applyImportedScenarioToEditor(sc) {
      await refreshScenariosList();
      els.importModal.classList.add("hidden");
      if (!sc) return;
      loadScenarioIntoEditor(sc);
      els.scenarioFormHeading.textContent = `Edit Imported Scenario (${(sc.story_cards || []).length} Cards)`;
      openScenarioModal();
    }

    els.btnCloseImport.addEventListener("click", () => els.importModal.classList.add("hidden"));
    els.importModal.addEventListener("click", (e) => {
      if (e.target === els.importModal) els.importModal.classList.add("hidden");
    });
    els.importFileInput.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) {
        if (els.importFileName) els.importFileName.textContent = "No file chosen";
        return;
      }
      if (els.importFileName) els.importFileName.textContent = file.name;
      els.importJsonInput.value = await file.text();
    });
    els.btnImportUrl.addEventListener("click", async () => {
      els.importError.classList.add("hidden");
      const url = els.importUrlInput.value.trim();
      if (!url) {
        els.importError.textContent = "Paste an AI Dungeon scenario URL (e.g., https://play.aidungeon.com/scenario/...).";
        els.importError.classList.remove("hidden");
        return;
      }
      const prevText = els.btnImportUrl.textContent;
      els.btnImportUrl.disabled = true;
      els.btnConfirmImport.disabled = true;
      els.btnImportUrl.textContent = "Fetching...";
      try {
        const res = await api("/api/scenarios/import-url", {
          method: "POST",
          body: JSON.stringify({ url }),
        });
        await applyImportedScenarioToEditor(res.scenario);
      } catch (err) {
        els.importError.textContent = err.message;
        els.importError.classList.remove("hidden");
      } finally {
        els.btnImportUrl.disabled = false;
        els.btnConfirmImport.disabled = false;
        els.btnImportUrl.textContent = prevText;
      }
    });
    els.btnConfirmImport.addEventListener("click", async () => {
      els.importError.classList.add("hidden");
      let parsed;
      try {
        parsed = JSON.parse(els.importJsonInput.value);
      } catch (err) {
        els.importError.textContent = `Invalid JSON: ${err.message}`;
        els.importError.classList.remove("hidden");
        return;
      }
      els.btnConfirmImport.disabled = true;
      const prevText = els.btnConfirmImport.textContent;
      els.btnConfirmImport.textContent = "Importing...";
      try {
        const res = await api("/api/scenarios/import", {
          method: "POST",
          body: JSON.stringify({ data: parsed }),
        });
        await applyImportedScenarioToEditor(res.scenario);
      } catch (err) {
        els.importError.textContent = err.message;
        els.importError.classList.remove("hidden");
      } finally {
        els.btnConfirmImport.disabled = false;
        els.btnConfirmImport.textContent = prevText;
      }
    });

    els.btnAddStoryCard.addEventListener("click", () => {
      if (!state.currentStory) return;
      if (!Array.isArray(state.currentStory.story_cards)) {
        state.currentStory.story_cards = [];
      }
      state.currentStory.story_cards.push({
        id: Math.random().toString(16).slice(2, 10),
        title: "",
        card_type: "Custom",
        keys: "",
        entry: "",
      });
      renderStoryCardsList();
      persistAdventureSettings().catch((err) => showError(err.message));
    });

    els.btnContext.addEventListener("click", () => openContextViewer("next"));
    els.btnCloseContext.addEventListener("click", () => {
      els.contextModal.classList.add("hidden");
    });
    els.contextModal.addEventListener("click", (e) => {
      if (e.target === els.contextModal) {
        els.contextModal.classList.add("hidden");
      }
    });

    els.btnAutoSummarize.addEventListener("click", async () => {
      if (!state.currentStory || state.isGenerating) return;
      const targetId = state.currentStory.id;
      els.btnAutoSummarize.disabled = true;
      const oldText = els.btnAutoSummarize.textContent;
      els.btnAutoSummarize.textContent = "Summarizing...";
      showError("");
      try {
        const data = await api(
          `/api/stories/${encodeURIComponent(targetId)}/summarize`,
          { method: "POST", body: "{}" }
        );
        if (state.currentStory?.id !== targetId) return;
        state.currentStory = data.story;
        els.storySummaryInput.value = data.story_summary || "";
      } catch (err) {
        showError(err.message);
      } finally {
        els.btnAutoSummarize.disabled = false;
        els.btnAutoSummarize.textContent = oldText;
      }
    });

    els.scenarioOpeningInput.addEventListener("input", updateScenarioOpeningCounter);
    els.scenarioThirdPerson.addEventListener("change", updateScenarioThirdPersonUI);
    els.storyThirdPerson.addEventListener("change", () => {
      updateStoryThirdPersonUI();
      if (els.storyThirdPerson.checked && !els.storyCharacterName.value.trim()) {
        els.storyCharacterName.focus();
      }
      persistAdventureSettings().catch((err) => showError(err.message));
    });

    els.btnInsertDefaultScenarioInstructions.addEventListener("click", () => {
      els.scenarioAiInstructions.value = state.defaultAiInstructions;
    });
    els.btnInsertDefaultStoryInstructions.addEventListener("click", () => {
      els.storyAiInstructions.value = state.defaultAiInstructions;
      persistAdventureSettings().catch((err) => showError(err.message));
    });

    document.querySelectorAll(".clear-card-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = document.getElementById(btn.dataset.clearTarget);
        if (target) {
          target.value = "";
          target.dispatchEvent(new Event("input", { bubbles: true }));
          target.dispatchEvent(new Event("change", { bubbles: true }));
        }
      });
    });

    if (els.settingContextLengthSlider) {
      els.settingContextLengthSlider.addEventListener("input", () => {
        const clamped = clampContextLength(els.settingContextLengthSlider.value);
        els.settingContextLengthSlider.value = String(clamped);
        els.settingContextLength.value = String(clamped);
      });
    }

    if (els.settingContextLength) {
      els.settingContextLength.addEventListener("input", () => {
        const parsed = Number(els.settingContextLength.value);
        if (Number.isFinite(parsed) && parsed > 0 && els.settingContextLengthSlider) {
          els.settingContextLengthSlider.value = String(clampContextLength(parsed));
        }
      });
      const clampInputField = () => {
        const clamped = clampContextLength(els.settingContextLength.value);
        els.settingContextLength.value = String(clamped);
        if (els.settingContextLengthSlider) {
          els.settingContextLengthSlider.value = String(clamped);
        }
      };
      els.settingContextLength.addEventListener("change", clampInputField);
      els.settingContextLength.addEventListener("blur", clampInputField);
    }

    if (els.settingThinkingLimitSlider) {
      els.settingThinkingLimitSlider.addEventListener("input", () => {
        const raw = Number(els.settingThinkingLimitSlider.value);
        const val = raw >= THINKING_LIMIT_INF_SENTINEL ? null : raw;
        syncThinkingLimitControls(val, true);
      });
    }

    if (els.settingThinkingLimit) {
      els.settingThinkingLimit.addEventListener("input", () => {
        syncThinkingLimitControls(els.settingThinkingLimit.value, false);
      });
      const normalizeThinkingLimitInput = () => {
        syncThinkingLimitControls(els.settingThinkingLimit.value, true);
      };
      els.settingThinkingLimit.addEventListener("change", normalizeThinkingLimitInput);
      els.settingThinkingLimit.addEventListener("blur", normalizeThinkingLimitInput);
    }

    if (els.settingThinking) {
      els.settingThinking.addEventListener("change", () => {
        syncReasoningEffortUI(els.settingThinking.checked ? "medium" : "off");
      });
    }

    if (els.settingReasoningEffort) {
      els.settingReasoningEffort.addEventListener("input", () => {
        const efforts = getActiveReasoningEfforts();
        const idx = Number(els.settingReasoningEffort.value);
        const item = efforts[idx] || efforts[0];
        syncReasoningEffortUI(item.key);
      });
    }

    renderEffortStops();

    els.settingsPaneAi.querySelectorAll("input").forEach((inp) => {
      inp.addEventListener("change", () => {
        persistAiSettingsOnly().catch((err) => showError(err.message));
      });
    });

    [
      els.storyDetailsTitle,
      els.storyDetailsDesc,
      els.storyDetailsTags,
      els.storyAiInstructions,
      els.storySummaryInput,
      els.plotEssentialsInput,
      els.authorsNoteInput,
      els.storyCharacterName,
    ].forEach((el) => {
      if (!el) return;
      el.addEventListener("input", scheduleAdventureSave);
      el.addEventListener("change", () => {
        persistAdventureSettings().catch((err) => showError(err.message));
      });
    });

    els.btnEndpoint.addEventListener("click", openEndpointModal);
    els.llmPill.addEventListener("click", openEndpointModal);
    els.btnCloseEndpoint.addEventListener("click", () => els.endpointModal.classList.add("hidden"));
    els.btnCancelEndpoint.addEventListener("click", () => els.endpointModal.classList.add("hidden"));
    els.endpointModal.addEventListener("click", (e) => {
      if (e.target === els.endpointModal) els.endpointModal.classList.add("hidden");
    });
    els.btnEpClearKey.addEventListener("click", () => {
      epClearKeyFlag = true;
      els.epKeyInput.value = "";
      els.epKeyInput.placeholder = "Key will be cleared on Save";
      els.btnEpClearKey.classList.add("hidden");
    });
    els.epKeyInput.addEventListener("input", () => {
      if (els.epKeyInput.value.trim()) {
        epClearKeyFlag = false;
      }
    });
    els.epUrlInput.addEventListener("input", () => {
      els.epModelInput.value = "";
      populateEndpointModels([], "");
    });
    els.epModelSelect.addEventListener("change", () => {
      if (els.epModelSelect.value) {
        els.epModelInput.value = els.epModelSelect.value;
      }
    });
    els.btnEpRefreshModels.addEventListener("click", async () => {
      const llm_url = els.epUrlInput.value.trim();
      if (!llm_url) {
        showEndpointMsg("Enter a Base URI first.");
        return;
      }
      showEndpointMsg("");
      const prev = els.btnEpRefreshModels.textContent;
      els.btnEpRefreshModels.disabled = true;
      els.btnEpRefreshModels.textContent = "Fetching...";
      try {
        const res = await api("/api/llm/models", {
          method: "POST",
          body: JSON.stringify({
            llm_url,
            api_key: els.epKeyInput.value.trim(),
            clear_api_key: epClearKeyFlag,
          }),
        });
        const models = res.models || [];
        populateEndpointModels(models);
        if (models.length === 1) {
          showEndpointMsg(`Found 1 model — selected "${models[0]}" automatically.`, true);
        } else if (models.length > 1) {
          showEndpointMsg(`Found ${models.length} models. Select one above.`, true);
        } else {
          showEndpointMsg("Endpoint reachable, but no models were listed.");
        }
      } catch (err) {
        showEndpointMsg(err.message);
      } finally {
        els.btnEpRefreshModels.disabled = false;
        els.btnEpRefreshModels.textContent = prev;
      }
    });
    els.btnSaveEndpoint.addEventListener("click", async () => {
      const llm_url = els.epUrlInput.value.trim();
      if (!llm_url) {
        showEndpointMsg("Please enter a Base URI.");
        return;
      }
      showEndpointMsg("");
      const prev = els.btnSaveEndpoint.textContent;
      els.btnSaveEndpoint.disabled = true;
      els.btnSaveEndpoint.textContent = "Connecting...";
      try {
        const payload = {
          llm_url,
          model: els.epModelInput.value.trim(),
          clear_api_key: epClearKeyFlag,
        };
        if (els.epKeyInput.value.trim()) {
          payload.api_key = els.epKeyInput.value.trim();
        }
        const res = await api("/api/llm/config", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        const st = res.status || {};
        const models = st.available_models || [];
        if (!payload.model && models.length === 1) {
          // Persist auto-selected single model cleanly
          await api("/api/llm/config", {
            method: "POST",
            body: JSON.stringify({ llm_url, model: models[0] }),
          });
          st.model = models[0];
        }
        applyLlmStatusUI(st);
        const embEnEl = document.getElementById("ep-rpg-emb-enabled");
        if (embEnEl) {
          const embUrlEl = document.getElementById("ep-rpg-emb-url");
          const embModelEl = document.getElementById("ep-rpg-emb-model");
          const embKeyEl = document.getElementById("ep-rpg-emb-key");
          const embOvEl = document.getElementById("ep-rpg-emb-override");
          const rpgPatch = {
            embedding_enabled: Boolean(embEnEl?.checked),
            embedding_url: (embUrlEl?.value || "").trim(),
            embedding_model: (embModelEl?.value || "").trim(),
          };
          const newEmbKey = (embKeyEl?.value || "").trim();
          if (newEmbKey) rpgPatch.embedding_api_key = newEmbKey;
          await api("/api/settings", {
            method: "PATCH",
            body: JSON.stringify({ rpg_rag: rpgPatch }),
          }).catch(() => {});
          if (state.currentStory && embOvEl && state.currentStory.settings) {
            const ov = embOvEl.value || "inherit";
            if (state.currentStory.settings.embedding_override !== ov) {
              state.currentStory.settings.embedding_override = ov;
              persistAdventureSettings().catch(() => {});
            }
          }
        }
        if (st.state === "ready" || st.state === "loading") {
          els.endpointModal.classList.add("hidden");
        } else {
          showEndpointMsg(`Saved, but could not connect: ${st.detail || st.state}`);
        }
      } catch (err) {
        showEndpointMsg(err.message);
      } finally {
        els.btnSaveEndpoint.disabled = false;
        els.btnSaveEndpoint.textContent = prev;
      }
    });

    const handleReconnectOrResume = async () => {
      wakeReconnectWait();
      if (document.visibilityState === "hidden") {
        return;
      }
      pollLlmStatus({ force: true }).catch(() => {});
      if (
        state.activeView !== "play" ||
        !state.currentStory ||
        state.isGenerating ||
        state.isMutating
      ) {
        return;
      }
      const targetId = state.currentStory.id;
      try {
        const data = await api(`/api/stories/${encodeURIComponent(targetId)}`);
        if (state.currentStory?.id !== targetId || state.isGenerating || state.isMutating) {
          return;
        }
        if (data.generating) {
          if (data.story && !state.editingSegmentId) {
            state.currentStory = data.story;
            renderStoryFeed();
          }
          if (!state.editingSegmentId) {
            attachToGenerationStream(targetId);
          }
          return;
        }
        if (data.story && !state.editingSegmentId) {
          const curSegs = state.currentStory.segments || [];
          const nextSegs = data.story.segments || [];
          const curLast = curSegs[curSegs.length - 1];
          const nextLast = nextSegs[nextSegs.length - 1];
          const changed =
            curSegs.length !== nextSegs.length ||
            curLast?.id !== nextLast?.id ||
            curLast?.text !== nextLast?.text;
          if (changed) {
            state.currentStory = data.story;
            populateSettingsPanel();
            renderStoryFeed();
            scrollFeedToBottom();
            refreshStoriesList();
          }
        }
        if (isChronicleAttachedToStory(state.currentStory)) {
          if (data.chronicle_updating) {
            watchChronicleUpdate(targetId);
          } else {
            refreshChronicle({ storyId: targetId }).catch(() => {});
          }
        }
      } catch {
        // ignore transient offline probes on wake
      }
    };
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") {
        handleReconnectOrResume();
      }
    });
    window.addEventListener("online", handleReconnectOrResume);
  }

  function setupModalFocusManagement() {
    const focusableSel =
      'button:not([disabled]):not([tabindex="-1"]), [href], input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    const stack = [];
    const containers = Array.from(
      document.querySelectorAll(".modal-backdrop, #drawer-settings, #drawer-chronicle")
    );

    const getFocusable = (el) =>
      Array.from(el.querySelectorAll(focusableSel)).filter((n) => n.offsetParent !== null);

    document.addEventListener("keydown", (e) => {
      if (e.key !== "Tab" || !stack.length) return;
      const active = stack[stack.length - 1].el;
      if (!active || active.classList.contains("hidden")) return;
      const items = getFocusable(active);
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && (document.activeElement === first || !active.contains(document.activeElement))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (document.activeElement === last || !active.contains(document.activeElement))) {
        e.preventDefault();
        first.focus();
      }
    });

    const obs = new MutationObserver((mutations) => {
      for (const m of mutations) {
        const el = m.target;
        const isOpen = !el.classList.contains("hidden");
        const idx = stack.findIndex((entry) => entry.el === el);
        if (isOpen && idx === -1) {
          const prev = document.activeElement instanceof HTMLElement ? document.activeElement : null;
          stack.push({ el, prev });
          requestAnimationFrame(() => {
            if (el.classList.contains("hidden")) return;
            if (stack[stack.length - 1]?.el !== el) return;
            const items = getFocusable(el);
            if (items.length) items[0].focus();
          });
        } else if (!isOpen && idx !== -1) {
          const [removed] = stack.splice(idx, 1);
          if (removed?.prev && document.contains(removed.prev)) {
            removed.prev.focus();
          }
        }
      }
    });
    containers.forEach((el) => obs.observe(el, { attributes: true, attributeFilter: ["class"] }));
  }

  async function init() {
    setupModalFocusManagement();
    wireEvents();
    updateModeUI();

    const [scenData, storiesData, scriptsData] = await Promise.all([
      api("/api/scenarios"),
      api("/api/stories"),
      api("/api/scripts"),
    ]);

    state.scripts = scriptsData.scripts || [];
    state.scenarios = scenData.scenarios || [];
    state.defaultAiInstructions = scenData.default_ai_instructions || "";
    state.stories = storiesData.stories || [];
    setActiveView("home");
    setHomeTab(state.stories.length > 0 ? "adventures" : "scenarios");
    renderStoriesList();
    renderScenariosGrid();
    renderScenarioScriptsPanel();

    await pollLlmStatus();
    setInterval(pollLlmStatus, 4000);
  }

  function isChronicleAttachedToStory(story) {
    if (!story || !Array.isArray(story.attached_scripts)) return false;
    return story.attached_scripts.some((x) => x && x.script_id === "native-chronicle" && x.enabled !== false);
  }

  function makeEl(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined && text !== null) el.textContent = String(text);
    return el;
  }

  function syncChroniclePill() {
    const btn = els.btnChronicle;
    const lbl = els.chroniclePillLabel;
    if (!btn || !lbl) return;
    const story = state.currentStory;
    const visible = state.activeView === "play" && Boolean(story) && isChronicleAttachedToStory(story);
    btn.classList.toggle("hidden", !visible);
    if (!visible) return;

    const ch = state.chronicleData;
    const obs = Array.isArray(ch?.obligations) ? ch.obligations : [];
    const alertCount = obs.filter((o) => o.status === "due_now" || o.status === "late").length;
    const hasErr = Boolean(state.chronicleError) && !state.chronicleUpdating;
    btn.classList.toggle("updating", Boolean(state.chronicleUpdating));
    btn.classList.toggle("has-error", hasErr);
    btn.classList.toggle("has-alert", alertCount > 0 && !state.chronicleUpdating && !hasErr);

    if (state.chronicleUpdating) {
      lbl.textContent = "⏳ Updating…";
      btn.title = "Chronicle background updater is running";
    } else if (hasErr) {
      lbl.textContent = "⚠️ Retry";
      btn.title = `Chronicle error: ${state.chronicleError}`;
    } else if (ch && ch.initialized && ch.clock) {
      const prefix = ch.clock.date_label ? ch.clock.date_label : `D${ch.clock.day}`;
      const base = `✓ ${prefix} ${ch.clock.hhmm}`;
      lbl.textContent = alertCount > 0 ? `${base} · ${alertCount}!` : base;
      btn.title = `${ch.clock.formatted || base}${ch.clock.location ? " @ " + ch.clock.location : ""}`;
    } else {
      lbl.textContent = "⏳ Chronicle";
      btn.title = "Open Chronicle drawer";
    }
  }

  function setChronicleTab(tabName) {
    const next = ["clock", "npcs", "world", "cards"].includes(tabName) ? tabName : "clock";
    state.chronicleTab = next;
    els.chronicleTabs.forEach((t) => {
      const active = t.dataset.chronicleTab === next;
      t.classList.toggle("active", active);
      t.setAttribute("aria-selected", String(active));
    });
    els.chroniclePaneClock?.classList.toggle("hidden", next !== "clock");
    els.chroniclePaneNpcs?.classList.toggle("hidden", next !== "npcs");
    els.chroniclePaneWorld?.classList.toggle("hidden", next !== "world");
    els.chroniclePaneCards?.classList.toggle("hidden", next !== "cards");
  }

  async function refreshChronicle({ storyId, wait = false } = {}) {
    const sid = storyId || state.currentStory?.id;
    if (!sid) return null;
    const qs = wait ? "?wait=1" : "";
    const data = await api(`/api/stories/${encodeURIComponent(sid)}/chronicle${qs}`);
    if (state.currentStory?.id !== sid) return null;
    state.chronicleData = data.chronicle || null;
    state.chronicleUpdating = Boolean(data.updating);
    state.chronicleError = data.last_error || "";
    state.chronicleLastMeta = data.last_meta || data.chronicle?.last_update_meta || null;
    state.chronicleAuxActive = Boolean(data.aux_endpoint_active);
    syncChroniclePill();
    if (els.drawerChronicle && !els.drawerChronicle.classList.contains("hidden")) {
      renderChronicleDrawer();
    }
    return data;
  }

  async function watchChronicleUpdate(storyId) {
    const token = ++state.chronicleWatchToken;
    state.chronicleUpdating = true;
    state.chronicleError = "";
    syncChroniclePill();
    if (els.drawerChronicle && !els.drawerChronicle.classList.contains("hidden")) {
      renderChronicleDrawer();
    }
    try {
      const res = await refreshChronicle({ storyId, wait: true });
      if (token !== state.chronicleWatchToken || state.currentStory?.id !== storyId) return;
      if (res && !res.updating) {
        // Reload story lightly so newly generated Auto-Cards reflect in Story Cards list
        const fresh = await api(`/api/stories/${encodeURIComponent(storyId)}`);
        if (token === state.chronicleWatchToken && state.currentStory?.id === storyId && fresh.story) {
          state.currentStory = fresh.story;
          populateSettingsPanel();
        }
      }
    } catch (err) {
      if (token === state.chronicleWatchToken && state.currentStory?.id === storyId) {
        state.chronicleUpdating = false;
        state.chronicleError = err.message || "Chronicle update check failed";
        syncChroniclePill();
        if (els.drawerChronicle && !els.drawerChronicle.classList.contains("hidden")) {
          renderChronicleDrawer();
        }
      }
    }
  }

  let chroniclePatchQueue = Promise.resolve();
  let chroniclePatchSeq = 0;

  function patchChronicle(patch) {
    const sid = state.currentStory?.id;
    if (!sid) return Promise.resolve();
    const seq = ++chroniclePatchSeq;
    const run = async () => {
      if (state.currentStory?.id !== sid) return;
      state.chronicleError = "";
      try {
        const data = await api(`/api/stories/${encodeURIComponent(sid)}/chronicle`, {
          method: "PATCH",
          body: JSON.stringify(patch),
        });
        if (state.currentStory?.id !== sid || seq !== chroniclePatchSeq) return;
        state.chronicleData = data.chronicle || state.chronicleData;
        state.chronicleUpdating = Boolean(data.updating);
        if (data.story) {
          state.currentStory = data.story;
        }
        syncChroniclePill();
        renderChronicleDrawer();
      } catch (err) {
        if (state.currentStory?.id !== sid) return;
        state.chronicleError = err.message || "Could not save Chronicle change";
        renderChronicleDrawer();
      }
    };
    chroniclePatchQueue = chroniclePatchQueue.then(run, run);
    return chroniclePatchQueue;
  }

  function _parseHHMMToMinutes(val) {
    const m = String(val || "").trim().match(/^(\d{1,2})(?::(\d{2}))?$/);
    if (!m) return null;
    const h = Number(m[1]);
    const min = m[2] !== undefined ? Number(m[2]) : 0;
    if (!Number.isInteger(h) || !Number.isInteger(min) || h < 0 || h > 23 || min < 0 || min > 59) return null;
    return h * 60 + min;
  }

  function _formatMinutesToHHMM(mins) {
    if (typeof mins !== "number" || !Number.isInteger(mins) || mins < 0 || mins > 1439) return "";
    return `${String(Math.floor(mins / 60)).padStart(2, "0")}:${String(mins % 60).padStart(2, "0")}`;
  }

  async function triggerChronicleRetry() {
    const sid = state.currentStory?.id;
    if (!sid || state.chronicleUpdating) return;
    state.chronicleError = "";
    syncChroniclePill();
    try {
      await api(`/api/stories/${encodeURIComponent(sid)}/chronicle/update`, { method: "POST", body: "{}" });
      if (state.currentStory?.id !== sid) return;
      watchChronicleUpdate(sid);
    } catch (err) {
      if (state.currentStory?.id !== sid) return;
      state.chronicleError = err.message || "Could not trigger update";
      syncChroniclePill();
      renderChronicleDrawer();
    }
  }

  function renderChronicleDrawer() {
    if (!els.drawerChronicle) return;
    const ch = state.chronicleData;
    const statusBar = els.chronicleStatusBar;
    if (statusBar) {
      statusBar.className = "chronicle-status-bar";
      statusBar.innerHTML = "";
      if (state.chronicleUpdating) {
        statusBar.textContent = "⏳ Chronicle updater running…";
        statusBar.classList.add("updating");
      } else if (state.chronicleError) {
        statusBar.classList.add("error");
        const row = makeEl("div", "chronicle-card-head");
        row.appendChild(makeEl("span", "", `⚠️ ${state.chronicleError}`));
        const retryBtn = makeEl("button", "secondary-btn small-btn", "Retry");
        retryBtn.type = "button";
        retryBtn.addEventListener("click", () => triggerChronicleRetry());
        row.appendChild(retryBtn);
        statusBar.appendChild(row);
      } else if (ch?.config?.paused) {
        statusBar.textContent = "Chronicle is paused.";
      } else if (state.chronicleLastMeta && (state.chronicleLastMeta.elapsed_ms || state.chronicleLastMeta.changes?.length)) {
        const m = state.chronicleLastMeta;
        const det = document.createElement("details");
        det.className = "chronicle-diff-details";
        const sum = document.createElement("summary");
        const tokPart = m.prompt_tokens || m.completion_tokens ? `${m.prompt_tokens || 0}→${m.completion_tokens || 0} tok` : "";
        const timePart = m.elapsed_ms ? `${(m.elapsed_ms / 1000).toFixed(1)}s` : "";
        const modePart = m.used_schema ? "schema" : "prefill";
        const repPart = m.repaired ? ` · repaired:${m.repaired}` : "";
        const auxPart = state.chronicleAuxActive ? " · aux" : "";
        sum.textContent = `Last update: ${[tokPart, timePart, modePart].filter(Boolean).join(" · ")}${repPart}${auxPart}`;
        det.appendChild(sum);
        const body = makeEl("div", "chronicle-log-line", (m.changes && m.changes.length) ? m.changes.join(", ") : "No state deltas");
        det.appendChild(body);
        statusBar.appendChild(det);
      } else {
        statusBar.classList.add("hidden");
      }
    }
    if (els.btnChronicleRefresh) {
      els.btnChronicleRefresh.disabled = Boolean(state.chronicleUpdating || !ch?.active);
    }

    const panes = [els.chroniclePaneClock, els.chroniclePaneNpcs, els.chroniclePaneWorld, els.chroniclePaneCards];
    if (!ch) {
      panes.forEach((p) => {
        if (!p) return;
        p.innerHTML = "";
        p.appendChild(makeEl("div", "chronicle-muted", "Loading Chronicle state…"));
      });
      return;
    }

    // --- CLOCK TAB ---
    if (els.chroniclePaneClock) {
      const pane = els.chroniclePaneClock;
      pane.innerHTML = "";
      const clk = ch.clock || {};
      const clkCard = makeEl("div", "chronicle-card");
      const head = makeEl("div", "chronicle-card-head");
      head.appendChild(makeEl("span", "chronicle-clock-big", clk.formatted || "Not initialized yet"));
      if (ch.director?.tempo) head.appendChild(makeEl("span", "chronicle-badge", ch.director.tempo));
      clkCard.appendChild(head);
      const metaBits = [
        clk.location ? `📍 ${clk.location}` : "",
        clk.weather ? `☁ ${clk.weather}` : "",
        clk.last_delta_minutes ? `+${clk.last_delta_minutes}m${clk.last_delta_reason ? " (" + clk.last_delta_reason + ")" : ""}` : "",
      ].filter(Boolean);
      if (metaBits.length) clkCard.appendChild(makeEl("div", "chronicle-muted", metaBits.join(" · ")));
      if (clk.world_note) clkCard.appendChild(makeEl("div", "chronicle-muted", `World: ${clk.world_note}`));
      if (ch.director?.nudge) clkCard.appendChild(makeEl("div", "chronicle-thought", `Cue: ${ch.director.nudge}`));

      const skipRow = makeEl("div", "chronicle-row");
      const wantOffscreen = ch.config?.offscreen_tick !== false;
      for (const [label, mins] of [["+15m", 15], ["+1h", 60], ["+3h", 180]]) {
        const b = makeEl("button", "chip-btn", label);
        b.type = "button";
        b.addEventListener("click", () => {
          const p = { advance_minutes: mins, reason: `skipped ${label}` };
          if (mins >= 60 && wantOffscreen) p.trigger_offscreen_tick = true;
          patchChronicle(p).then(() => {
            if (p.trigger_offscreen_tick && state.currentStory?.id) watchChronicleUpdate(state.currentStory.id);
          });
        });
        skipRow.appendChild(b);
      }
      const nextMornBtn = makeEl("button", "chip-btn", "Next Morning");
      nextMornBtn.type = "button";
      nextMornBtn.title = "Skip to next morning 08:00";
      nextMornBtn.addEventListener("click", () => {
        const p = { next_morning: true, reason: "skipped to next morning" };
        if (wantOffscreen) p.trigger_offscreen_tick = true;
        patchChronicle(p).then(() => {
          if (p.trigger_offscreen_tick && state.currentStory?.id) watchChronicleUpdate(state.currentStory.id);
        });
      });
      skipRow.appendChild(nextMornBtn);
      clkCard.appendChild(skipRow);

      const editGrid = makeEl("div", "chronicle-grid-2");
      const dayInp = document.createElement("input");
      dayInp.type = "number"; dayInp.min = "1"; dayInp.value = String(clk.day || 1);
      const timeInp = document.createElement("input");
      timeInp.type = "text"; timeInp.placeholder = "HH:MM"; timeInp.value = clk.hhmm || "09:00";
      timeInp.addEventListener("input", () => timeInp.setCustomValidity(""));
      const lblInp = document.createElement("input");
      lblInp.type = "text"; lblInp.placeholder = "e.g. Mon, Oct 14"; lblInp.value = clk.date_label || "";
      const wxInp = document.createElement("input");
      wxInp.type = "text"; wxInp.placeholder = "Weather"; wxInp.value = clk.weather || "";
      const locInp = document.createElement("input");
      locInp.type = "text"; locInp.placeholder = "Location"; locInp.value = clk.location || "";
      const mkField = (label, inp) => {
        const w = makeEl("label", "chronicle-field", label);
        w.appendChild(inp);
        return w;
      };
      editGrid.append(mkField("Day", dayInp), mkField("Time (24h)", timeInp), mkField("Date Label", lblInp), mkField("Weather", wxInp));
      clkCard.appendChild(editGrid);
      clkCard.appendChild(mkField("Location", locInp));
      const saveClk = makeEl("button", "secondary-btn small-btn", "Save Clock");
      saveClk.type = "button";
      saveClk.addEventListener("click", () => {
        const mins = _parseHHMMToMinutes(timeInp.value);
        if (mins === null) {
          state.chronicleError = "Invalid time format. Use 24-hour HH:MM (00:00–23:59).";
          timeInp.setCustomValidity("Use 24-hour HH:MM (00:00–23:59)");
          timeInp.reportValidity();
          if (els.chronicleStatusBar) {
            els.chronicleStatusBar.className = "chronicle-status-bar error";
            els.chronicleStatusBar.textContent = state.chronicleError;
          }
          return;
        }
        timeInp.setCustomValidity("");
        const clockPatch = {
          day: Math.max(1, parseInt(dayInp.value, 10) || 1),
          minutes: mins,
          date_label: lblInp.value.trim(),
          weather: wxInp.value.trim(),
          location: locInp.value.trim(),
        };
        patchChronicle({ clock: clockPatch });
      });
      clkCard.appendChild(saveClk);
      pane.appendChild(clkCard);

      // Obligations
      const obCard = makeEl("div", "chronicle-card");
      obCard.appendChild(makeEl("div", "chronicle-card-title", "Obligations & Routines"));
      const obs = Array.isArray(ch.obligations) ? ch.obligations : [];
      const editingOb = state.chronicleEditingObId
        ? obs.find((o) => o.id === state.chronicleEditingObId) || null
        : null;
      if (state.chronicleEditingObId && !editingOb) state.chronicleEditingObId = null;
      if (!obs.length) {
        obCard.appendChild(makeEl("div", "chronicle-muted", "No active obligations yet."));
      } else {
        const list = makeEl("div", "chronicle-list");
        for (const ob of obs) {
          const item = makeEl("div", "chronicle-item");
          const h = makeEl("div", "chronicle-card-head");
          h.appendChild(makeEl("span", "", ob.title));
          h.appendChild(makeEl("span", `chronicle-badge ${ob.status || ""}`, (ob.status || "upcoming").replace("_", " ")));
          item.appendChild(h);
          const sub = [
            ob.kind,
            ob.repeat === "daily" ? "daily" : "",
            ob.time_range || "",
            ob.status === "done" && ob.next_label ? ob.next_label : ob.relative,
          ].filter(Boolean).join(" · ");
          if (sub) item.appendChild(makeEl("div", "chronicle-muted", sub));
          if (ob.note) item.appendChild(makeEl("div", "chronicle-muted", ob.note));
          const acts = makeEl("div", "chronicle-row");
          if (ob.status !== "done" && ob.status !== "cancelled") {
            const doneBtn = makeEl("button", "ghost-btn small-btn", "Done");
            doneBtn.type = "button";
            doneBtn.addEventListener("click", () => patchChronicle({ obligation_status: { id: ob.id, status: "done" } }));
            acts.appendChild(doneBtn);
          } else if (ob.status === "done" && ob.repeat === "daily") {
            const reopenBtn = makeEl("button", "ghost-btn small-btn", "Reopen");
            reopenBtn.type = "button";
            reopenBtn.addEventListener("click", () => patchChronicle({ obligation_status: { id: ob.id, status: "upcoming" } }));
            acts.appendChild(reopenBtn);
          }
          const editBtn = makeEl("button", "ghost-btn small-btn", "Edit");
          editBtn.type = "button";
          editBtn.addEventListener("click", () => {
            state.chronicleEditingObId = ob.id;
            renderChronicleDrawer();
          });
          acts.appendChild(editBtn);
          const delBtn = makeEl("button", "ghost-btn small-btn", "Delete");
          delBtn.type = "button";
          delBtn.addEventListener("click", () => {
            if (state.chronicleEditingObId === ob.id) state.chronicleEditingObId = null;
            patchChronicle({ obligation_delete: ob.id });
          });
          acts.appendChild(delBtn);
          item.appendChild(acts);
          list.appendChild(item);
        }
        obCard.appendChild(list);
      }
      const addTitle = document.createElement("input");
      addTitle.type = "text";
      addTitle.placeholder = "Add obligation (e.g. Work)";
      addTitle.value = editingOb ? (editingOb.title || "") : "";
      const metaGrid = makeEl("div", "chronicle-grid-2");
      const addDay = document.createElement("input");
      addDay.type = "number";
      addDay.min = "1";
      addDay.value = String(editingOb?.due_day || clk.day || 1);
      const addRepeat = document.createElement("select");
      for (const [val, label] of [["", "Once"], ["daily", "Every day"]]) {
        const opt = document.createElement("option");
        opt.value = val;
        opt.textContent = label;
        addRepeat.appendChild(opt);
      }
      addRepeat.value = editingOb?.repeat === "daily" ? "daily" : "";
      metaGrid.append(mkField("Due Day", addDay), mkField("Repeat", addRepeat));
      const timeGrid = makeEl("div", "chronicle-grid-2");
      const addTime = document.createElement("input");
      addTime.type = "text";
      addTime.placeholder = "09:00 or 9-17";
      addTime.value = editingOb ? _formatMinutesToHHMM(editingOb.due_minutes) : "09:00";
      const addEndTime = document.createElement("input");
      addEndTime.type = "text";
      addEndTime.placeholder = "17:00 (optional)";
      addEndTime.value = editingOb ? _formatMinutesToHHMM(editingOb.end_minutes) : "";
      timeGrid.append(mkField("Start", addTime), mkField("End", addEndTime));
      const addNote = document.createElement("input");
      addNote.type = "text";
      addNote.maxLength = 140;
      addNote.placeholder = "Short description (optional)";
      addNote.value = editingOb ? (editingOb.note || "") : "";
      obCard.append(mkField(editingOb ? "Edit Obligation" : "New Obligation", addTitle), metaGrid, timeGrid, mkField("Description", addNote));
      const obBtnRow = makeEl("div", "chronicle-row");
      const addObBtn = makeEl("button", "secondary-btn small-btn", editingOb ? "Save Obligation" : "Add Obligation");
      addObBtn.type = "button";
      addObBtn.addEventListener("click", () => {
        const title = addTitle.value.trim();
        if (!title) return;
        let rawStart = addTime.value.trim();
        let rawEnd = addEndTime.value.trim();
        if (!rawEnd && /[-–]/.test(rawStart)) {
          const parts = rawStart.split(/\s*[-–]\s*/);
          if (parts.length === 2) {
            rawStart = parts[0];
            rawEnd = parts[1];
          }
        }
        const mins = rawStart ? _parseHHMMToMinutes(rawStart) : null;
        const endMins = rawEnd ? _parseHHMMToMinutes(rawEnd) : null;
        const ob = {
          title,
          kind: editingOb?.kind || "routine",
          due_day: Math.max(1, parseInt(addDay.value, 10) || 1),
          repeat: addRepeat.value,
          due_minutes: mins,
          end_minutes: endMins,
          note: addNote.value.trim(),
        };
        if (editingOb) {
          ob.id = editingOb.id;
          state.chronicleEditingObId = null;
          patchChronicle({ obligation_update: ob });
        } else {
          patchChronicle({ obligation_add: ob });
        }
      });
      obBtnRow.appendChild(addObBtn);
      if (editingOb) {
        const cancelObBtn = makeEl("button", "ghost-btn small-btn", "Cancel");
        cancelObBtn.type = "button";
        cancelObBtn.addEventListener("click", () => {
          state.chronicleEditingObId = null;
          renderChronicleDrawer();
        });
        obBtnRow.appendChild(cancelObBtn);
      }
      obCard.appendChild(obBtnRow);
      pane.appendChild(obCard);

      // Protagonist snapshot (only if populated)
      const p = ch.player || {};
      const pLines = [
        p.attire ? `Wearing: ${p.attire}` : "",
        p.condition ? `State: ${p.condition}` : "",
        Array.isArray(p.carrying) && p.carrying.length ? `Carrying: ${p.carrying.join(", ")}` : "",
        p.focus ? `Focus: ${p.focus}` : "",
      ].filter(Boolean);
      if (pLines.length) {
        const pCard = makeEl("div", "chronicle-card");
        pCard.appendChild(makeEl("div", "chronicle-card-title", "Protagonist Snapshot"));
        for (const line of pLines) pCard.appendChild(makeEl("div", "chronicle-muted", line));
        pane.appendChild(pCard);
      }
    }

    // --- NPCs TAB ---
    if (els.chroniclePaneNpcs) {
      const pane = els.chroniclePaneNpcs;
      pane.innerHTML = "";
      const togCard = makeEl("div", "chronicle-card");
      const togRow = makeEl("label", "chronicle-check");
      togRow.appendChild(makeEl("span", "", "Show NPC thoughts (spoilers)"));
      const togInp = document.createElement("input");
      togInp.type = "checkbox";
      togInp.checked = Boolean(ch.config?.show_thoughts_in_ui);
      togInp.addEventListener("change", () => patchChronicle({ config: { show_thoughts_in_ui: togInp.checked } }));
      togRow.appendChild(togInp);
      togCard.appendChild(togRow);
      pane.appendChild(togCard);

      const chars = Array.isArray(ch.characters) ? ch.characters : [];
      if (!chars.length) {
        pane.appendChild(makeEl("div", "chronicle-muted", "No tracked NPCs yet."));
      } else {
        for (const c of chars) {
          const card = makeEl("div", "chronicle-card");
          const head = makeEl("div", "chronicle-card-head");
          head.appendChild(makeEl("span", "chronicle-card-title", `${c.name}${c.role ? " · " + c.role : ""}`));
          head.appendChild(makeEl("span", `chronicle-badge ${c.present ? "present" : ""}`, c.present ? "present" : "offscreen"));
          card.appendChild(head);
          if (c.voice) card.appendChild(makeEl("div", "chronicle-muted", `Voice: ${c.voice}`));
          const stanceTag = c.stance ? `[${c.stance}${c.trend ? "/" + c.trend : ""}]` : "";
          const meta = [
            c.mood ? `Mood: ${c.mood}` : "",
            c.relationship || stanceTag ? `Rel: ${[c.relationship, stanceTag].filter(Boolean).join(" ")}` : "",
          ].filter(Boolean).join(" · ");
          if (meta) card.appendChild(makeEl("div", "chronicle-muted", meta));
          if (c.goal) card.appendChild(makeEl("div", "chronicle-muted", `Goal: ${c.goal}`));
          if (Array.isArray(c.links) && c.links.length) {
            card.appendChild(makeEl("div", "chronicle-muted", `Links: ${c.links.join("; ")}`));
          }
          if (c.thought) {
            card.appendChild(makeEl("div", "chronicle-thought", `“${c.thought}”`));
          } else if (c.thought_hidden) {
            card.appendChild(makeEl("div", "chronicle-muted", "Thought hidden (enable spoilers above)."));
          }
          if (c.secret) {
            card.appendChild(makeEl("div", "chronicle-thought", `Secret: ${c.secret}`));
          } else if (c.secret_hidden) {
            card.appendChild(makeEl("div", "chronicle-muted", "Secret hidden (enable spoilers above)."));
          }
          if (Array.isArray(c.knows) && c.knows.length) {
            card.appendChild(makeEl("div", "chronicle-muted", `Knows: ${c.knows.join("; ")}`));
          }
          if (Array.isArray(c.does_not_know) && c.does_not_know.length) {
            card.appendChild(makeEl("div", "chronicle-muted", `Doesn't know: ${c.does_not_know.join("; ")}`));
          }
          if (Array.isArray(c.core_memories) && c.core_memories.length) {
            card.appendChild(makeEl("div", "chronicle-muted", `★ Core: ${c.core_memories.join(" | ")}`));
          }
          if (Array.isArray(c.memories) && c.memories.length) {
            const pinnedSet = new Set((c.pinned_memories || []).map((x) => String(x).toLowerCase()));
            const mList = makeEl("div", "chronicle-list");
            for (const m of c.memories.slice(-4)) {
              const isPinned = pinnedSet.has(String(m).toLowerCase());
              const mRow = makeEl("div", "chronicle-item chronicle-card-head");
              mRow.appendChild(makeEl("span", "chronicle-muted", m));
              const pinBtn = makeEl("button", `ghost-btn small-btn${isPinned ? " pinned" : ""}`, isPinned ? "📌" : "📍");
              pinBtn.type = "button";
              pinBtn.title = isPinned ? "Unpin memory" : "Pin memory against pruning";
              pinBtn.addEventListener("click", () => patchChronicle({ memory_pin: { character: c.name, memory: m, pinned: !isPinned } }));
              mRow.appendChild(pinBtn);
              mList.appendChild(mRow);
            }
            card.appendChild(mList);
          }
          const foot = makeEl("div", "chronicle-card-head");
          foot.appendChild(makeEl("span", "chronicle-muted", c.last_seen ? `Last seen: ${c.last_seen}` : ""));
          const del = makeEl("button", "ghost-btn small-btn", "Remove");
          del.type = "button";
          del.addEventListener("click", () => patchChronicle({ delete_character: c.name }));
          foot.appendChild(del);
          card.appendChild(foot);
          pane.appendChild(card);
        }
      }
    }

    // --- WORLD TAB ---
    if (els.chroniclePaneWorld) {
      const pane = els.chroniclePaneWorld;
      pane.innerHTML = "";

      // Open Threads / Progress Clocks
      const thCard = makeEl("div", "chronicle-card");
      thCard.appendChild(makeEl("div", "chronicle-card-title", "Open Threads & Clocks"));
      const threads = Array.isArray(ch.threads) ? ch.threads : [];
      if (!threads.length) {
        thCard.appendChild(makeEl("div", "chronicle-muted", "No active threads or progress clocks yet."));
      } else {
        const tList = makeEl("div", "chronicle-list");
        for (const th of threads) {
          const item = makeEl("div", "chronicle-item");
          const h = makeEl("div", "chronicle-card-head");
          h.appendChild(makeEl("span", "", `${th.id ? th.id + " · " : ""}${th.title}`));
          h.appendChild(makeEl("span", `chronicle-badge ${th.status || "active"}`, `${th.progress || 0}/${th.max || 4} ${th.status || "active"}`));
          item.appendChild(h);
          const bar = makeEl("div", "chronicle-clock-bar");
          const mx = Math.max(2, Number(th.max) || 4);
          const prog = Math.max(0, Math.min(mx, Number(th.progress) || 0));
          for (let i = 0; i < mx; i++) {
            bar.appendChild(makeEl("span", `chronicle-clock-seg${i < prog ? " filled" : ""}`, ""));
          }
          item.appendChild(bar);
          if (th.trigger_note) item.appendChild(makeEl("div", "chronicle-muted", `At full: ${th.trigger_note}`));
          const acts = makeEl("div", "chronicle-row");
          const minusB = makeEl("button", "ghost-btn small-btn", "-1");
          minusB.type = "button";
          minusB.addEventListener("click", () => patchChronicle({ thread_update: { id: th.id, delta: -1 } }));
          const plusB = makeEl("button", "ghost-btn small-btn", "+1");
          plusB.type = "button";
          plusB.addEventListener("click", () => patchChronicle({ thread_update: { id: th.id, delta: 1 } }));
          const resB = makeEl("button", "ghost-btn small-btn", th.status === "resolved" ? "Reopen" : "Resolve");
          resB.type = "button";
          resB.addEventListener("click", () => patchChronicle({ thread_update: { id: th.id, status: th.status === "resolved" ? "active" : "resolved" } }));
          const delB = makeEl("button", "ghost-btn small-btn", "×");
          delB.type = "button";
          delB.title = "Delete thread";
          delB.addEventListener("click", () => patchChronicle({ thread_delete: th.id }));
          acts.append(minusB, plusB, resB, delB);
          item.appendChild(acts);
          tList.appendChild(item);
        }
        thCard.appendChild(tList);
      }
      const addThTitle = document.createElement("input");
      addThTitle.type = "text"; addThTitle.placeholder = "e.g. Guard Investigation";
      const addThMax = document.createElement("input");
      addThMax.type = "number"; addThMax.min = "2"; addThMax.max = "12"; addThMax.value = "4";
      const addThNote = document.createElement("input");
      addThNote.type = "text"; addThNote.placeholder = "Trigger when full (optional)";
      const thGrid = makeEl("div", "chronicle-grid-2");
      const tw1 = makeEl("label", "chronicle-field", "New Thread"); tw1.appendChild(addThTitle);
      const tw2 = makeEl("label", "chronicle-field", "Segments"); tw2.appendChild(addThMax);
      thGrid.append(tw1, tw2);
      const tw3 = makeEl("label", "chronicle-field", "Trigger note"); tw3.appendChild(addThNote);
      const addThBtn = makeEl("button", "secondary-btn small-btn", "Add Thread");
      addThBtn.type = "button";
      addThBtn.addEventListener("click", () => {
        if (!addThTitle.value.trim()) return;
        patchChronicle({
          thread_add: {
            title: addThTitle.value.trim(),
            max: Math.max(2, Math.min(12, parseInt(addThMax.value, 10) || 4)),
            trigger_note: addThNote.value.trim(),
          },
        });
      });
      thCard.append(thGrid, tw3, addThBtn);
      pane.appendChild(thCard);

      // Established Facts (ID-based temporal ledger with Pin toggle)
      const fCard = makeEl("div", "chronicle-card");
      fCard.appendChild(makeEl("div", "chronicle-card-title", "Established Facts"));
      const ledger = Array.isArray(ch.fact_ledger) && ch.fact_ledger.length
        ? ch.fact_ledger
        : (Array.isArray(ch.facts) ? ch.facts.map((t, i) => ({ id: `F${i + 1}`, text: t, pinned: false })) : []);
      if (!ledger.length) {
        fCard.appendChild(makeEl("div", "chronicle-muted", "No settled facts recorded yet."));
      } else {
        const list = makeEl("div", "chronicle-list");
        for (const fe of ledger) {
          const item = makeEl("div", "chronicle-item chronicle-card-head");
          const txtWrap = makeEl("span", "", `${fe.id ? "[" + fe.id + "] " : ""}${fe.text}`);
          const actWrap = makeEl("span", "chronicle-header-actions");
          const pin = makeEl("button", `ghost-btn small-btn${fe.pinned ? " pinned" : ""}`, fe.pinned ? "📌" : "📍");
          pin.type = "button";
          pin.title = fe.pinned ? "Unpin fact" : "Pin fact (protect from pruning/overwrite)";
          pin.addEventListener("click", () => patchChronicle({ fact_pin: { id: fe.id, text: fe.text, pinned: !fe.pinned } }));
          const rm = makeEl("button", "ghost-btn small-btn", "×");
          rm.type = "button";
          rm.title = "Remove fact";
          rm.addEventListener("click", () => patchChronicle({ fact_remove: fe.id || fe.text }));
          actWrap.append(pin, rm);
          item.append(txtWrap, actWrap);
          list.appendChild(item);
        }
        fCard.appendChild(list);
      }
      const addF = document.createElement("input");
      addF.type = "text"; addF.placeholder = "Add hard fact…";
      const addFBtn = makeEl("button", "secondary-btn small-btn", "Add Fact");
      addFBtn.type = "button";
      addFBtn.addEventListener("click", () => {
        if (addF.value.trim()) patchChronicle({ fact_add: addF.value.trim() });
      });
      const fw = makeEl("label", "chronicle-field", "New Fact");
      fw.appendChild(addF);
      fCard.append(fw, addFBtn);
      pane.appendChild(fCard);

      const tlCard = makeEl("div", "chronicle-card");
      tlCard.appendChild(makeEl("div", "chronicle-card-title", "Timeline"));
      const chapters = Array.isArray(ch.chapter_summaries) ? ch.chapter_summaries : [];
      const tl = Array.isArray(ch.timeline) ? [...ch.timeline].reverse() : [];
      if (!tl.length && !chapters.length) {
        tlCard.appendChild(makeEl("div", "chronicle-muted", "No timeline entries yet."));
      } else {
        const list = makeEl("div", "chronicle-list");
        for (const e of tl) {
          const it = makeEl("div", "chronicle-item");
          it.appendChild(makeEl("div", "chronicle-muted", `[${e.stamp || ""}${e.location ? " @ " + e.location : ""}]`));
          it.appendChild(makeEl("div", "", e.summary || ""));
          list.appendChild(it);
        }
        for (const chap of [...chapters].reverse()) {
          const it = makeEl("div", "chronicle-item");
          it.appendChild(makeEl("div", "chronicle-muted", `Chapter ${chap.range || "Earlier"} (compressed)`));
          it.appendChild(makeEl("div", "", chap.summary || ""));
          list.appendChild(it);
        }
        tlCard.appendChild(list);
      }
      pane.appendChild(tlCard);

      if (Array.isArray(ch.last_echoes) && ch.last_echoes.length) {
        const eCard = makeEl("div", "chronicle-card");
        eCard.appendChild(makeEl("div", "chronicle-card-title", "Soft Echo Hints"));
        eCard.appendChild(makeEl("div", "chronicle-muted", ch.last_echoes.map((x) => `"${x}"`).join(", ")));
        pane.appendChild(eCard);
      }
    }

    // --- CARDS & SETTINGS TAB ---
    if (els.chroniclePaneCards) {
      const pane = els.chroniclePaneCards;
      pane.innerHTML = "";
      const cfg = ch.config || {};
      const sCard = makeEl("div", "chronicle-card");
      sCard.appendChild(makeEl("div", "chronicle-card-title", "Auto-Cards & Settings"));
      sCard.appendChild(
        makeEl("div", "chronicle-muted", `Turns since last auto-card: ${ch.turns_since_card || 0} / ${cfg.card_cooldown || 10} (total turns: ${ch.turn_count || 0})`)
      );
      const mkCheck = (label, checked) => {
        const row = makeEl("label", "chronicle-check");
        row.appendChild(makeEl("span", "", label));
        const inp = document.createElement("input");
        inp.type = "checkbox";
        inp.checked = Boolean(checked);
        row.appendChild(inp);
        return { row, inp };
      };
      const pauseC = mkCheck("Paused", cfg.paused);
      const echoC = mkCheck("Soft echo guard", cfg.echo_guard);
      const slopC = mkCheck("RPG cliché / slop guard", cfg.slop_guard);
      const tickC = mkCheck("Offscreen tick on time skips", cfg.offscreen_tick !== false);
      const inpC = mkCheck("Scan player inputs for cards", cfg.detect_from_inputs);
      const openC = mkCheck("Ban opening words", cfg.ban_opening_titles);
      const cdInp = document.createElement("input");
      cdInp.type = "number"; cdInp.min = "1"; cdInp.max = "200"; cdInp.value = String(cfg.card_cooldown || 10);
      const cadInp = document.createElement("input");
      cadInp.type = "number"; cadInp.min = "1"; cadInp.max = "10"; cadInp.value = String(cfg.update_every_n_turns || 1);
      const tsSel = document.createElement("select");
      for (const opt of ["auto", "clock", "period"]) {
        const o = document.createElement("option");
        o.value = opt; o.textContent = opt;
        if ((cfg.time_style || "auto") === opt) o.selected = true;
        tsSel.appendChild(o);
      }
      const grid = makeEl("div", "chronicle-grid-2");
      const cdW = makeEl("label", "chronicle-field", "Card cooldown");
      cdW.appendChild(cdInp);
      const cadW = makeEl("label", "chronicle-field", "Update every N turns");
      cadW.appendChild(cadInp);
      const tsW = makeEl("label", "chronicle-field", "Time style");
      tsW.appendChild(tsSel);
      grid.append(cdW, cadW);
      const saveCfg = makeEl("button", "secondary-btn small-btn", "Save Settings");
      saveCfg.type = "button";
      saveCfg.addEventListener("click", () => {
        patchChronicle({
          config: {
            paused: pauseC.inp.checked,
            echo_guard: echoC.inp.checked,
            slop_guard: slopC.inp.checked,
            offscreen_tick: tickC.inp.checked,
            detect_from_inputs: inpC.inp.checked,
            ban_opening_titles: openC.inp.checked,
            card_cooldown: Math.max(1, Math.min(200, parseInt(cdInp.value, 10) || 10)),
            update_every_n_turns: Math.max(1, Math.min(10, parseInt(cadInp.value, 10) || 1)),
            time_style: tsSel.value,
          },
        });
      });
      sCard.append(pauseC.row, echoC.row, slopC.row, tickC.row, inpC.row, openC.row, grid, tsW, saveCfg);
      pane.appendChild(sCard);

      // Auxiliary Chronicle LLM Endpoint (optional dedicated model/server)
      const auxCard = makeEl("div", "chronicle-card");
      auxCard.appendChild(makeEl("div", "chronicle-card-title", "Dedicated Chronicle Model (Optional)"));
      auxCard.appendChild(
        makeEl("div", "chronicle-muted", "Leave blank to inherit main LLM endpoint. Avoids KV-cache eviction on -np 1 or routes to a fast helper model.")
      );
      const auxUrlInp = document.createElement("input");
      auxUrlInp.type = "text"; auxUrlInp.placeholder = "http://127.0.0.1:8081 or https://.../v1";
      const auxModelInp = document.createElement("input");
      auxModelInp.type = "text"; auxModelInp.placeholder = "Model ID (optional)";
      const auxKeyInp = document.createElement("input");
      auxKeyInp.type = "password"; auxKeyInp.placeholder = "API Key (leave blank to keep)";
      const auxMsg = makeEl("div", "chronicle-muted", "");
      const auxGrid = makeEl("div", "chronicle-grid-2");
      const aw1 = makeEl("label", "chronicle-field", "Base URL"); aw1.appendChild(auxUrlInp);
      const aw2 = makeEl("label", "chronicle-field", "Model"); aw2.appendChild(auxModelInp);
      auxGrid.append(aw1, aw2);
      const aw3 = makeEl("label", "chronicle-field", "API Key"); aw3.appendChild(auxKeyInp);
      const auxRow = makeEl("div", "chronicle-row");
      const auxSave = makeEl("button", "secondary-btn small-btn", "Save Endpoint");
      auxSave.type = "button";
      const auxClear = makeEl("button", "ghost-btn small-btn", "Inherit Main");
      auxClear.type = "button";
      api("/api/llm/config").then((res) => {
        const ep = res?.config || {};
        auxUrlInp.value = ep.chronicle_llm_url || "";
        auxModelInp.value = ep.chronicle_model || "";
        if (ep.chronicle_has_api_key) auxKeyInp.placeholder = `Saved (${ep.chronicle_api_key_preview || "••••"})`;
      }).catch(() => {});
      auxSave.addEventListener("click", async () => {
        auxMsg.textContent = "Saving…";
        try {
          const payload = {
            chronicle_llm_url: auxUrlInp.value.trim(),
            chronicle_model: auxModelInp.value.trim(),
          };
          if (auxKeyInp.value.trim()) payload.chronicle_api_key = auxKeyInp.value.trim();
          await api("/api/llm/config", { method: "POST", body: JSON.stringify(payload) });
          auxKeyInp.value = "";
          auxMsg.textContent = payload.chronicle_llm_url || payload.chronicle_model ? "Saved auxiliary Chronicle endpoint." : "Inheriting main LLM endpoint.";
        } catch (err) {
          auxMsg.textContent = err.message || "Could not save endpoint";
        }
      });
      auxClear.addEventListener("click", async () => {
        auxMsg.textContent = "Resetting…";
        try {
          await api("/api/llm/config", {
            method: "POST",
            body: JSON.stringify({ chronicle_llm_url: "", chronicle_model: "", clear_chronicle_api_key: true }),
          });
          auxUrlInp.value = ""; auxModelInp.value = ""; auxKeyInp.value = "";
          auxKeyInp.placeholder = "API Key (leave blank to keep)";
          auxMsg.textContent = "Now inheriting main LLM endpoint.";
        } catch (err) {
          auxMsg.textContent = err.message || "Could not reset endpoint";
        }
      });
      auxRow.append(auxSave, auxClear);
      auxCard.append(auxGrid, aw3, auxRow, auxMsg);
      pane.appendChild(auxCard);

      const lockCard = makeEl("div", "chronicle-card");
      lockCard.appendChild(makeEl("div", "chronicle-card-title", "Story Card Locks"));
      const lockedSet = new Set(cfg.locked_card_ids || []);
      const storyCards = Array.isArray(state.currentStory?.story_cards) ? state.currentStory.story_cards : [];
      if (!storyCards.length) {
        lockCard.appendChild(makeEl("div", "chronicle-muted", "No Story Cards yet."));
      } else {
        const list = makeEl("div", "chronicle-list");
        for (const sc of storyCards) {
          const isLocked = lockedSet.has(sc.id);
          const row = makeEl("div", "chronicle-item chronicle-card-head");
          const info = makeEl("div", "");
          info.appendChild(makeEl("div", "", sc.title));
          const memInfo = ch.card_memories?.[sc.id];
          if (memInfo?.memory) {
            info.appendChild(makeEl("div", "chronicle-muted", `${memInfo.memory.length} chars memory`));
          }
          const btn = makeEl("button", "ghost-btn small-btn", isLocked ? "🔒 Locked" : "🔓 Auto");
          btn.type = "button";
          btn.addEventListener("click", () => patchChronicle({ toggle_card_lock: { card_id: sc.id, locked: !isLocked } }));
          row.append(info, btn);
          list.appendChild(row);
        }
        lockCard.appendChild(list);
      }
      pane.appendChild(lockCard);

      const logs = Array.isArray(ch.last_update_log) ? [...ch.last_update_log].reverse() : [];
      if (logs.length) {
        const logCard = makeEl("div", "chronicle-card");
        logCard.appendChild(makeEl("div", "chronicle-card-title", "Recent Update Log"));
        for (const entry of logs.slice(0, 10)) {
          logCard.appendChild(makeEl("div", "chronicle-log-line", `[${entry.stamp || ""}] ${entry.message || ""}`));
        }
        pane.appendChild(logCard);
      }
    }
  }

  function escapeHtmlMd(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeMdUrl(url) {
    const u = String(url || "").trim();
    if (/^(https?:\/\/|\/)/i.test(u)) return u;
    return "";
  }

  function renderInlineMd(escapedLine) {
    const tokens = [];
    const stash = (html) => {
      const idx = tokens.length;
      tokens.push(html);
      return `\u0000TOK${idx}\u0000`;
    };
    let s = escapedLine.replace(/`([^`\n]+)`/g, (_, code) =>
      stash(`<code class="chat-md-inline-code">${code}</code>`)
    );
    s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (full, label, href) => {
      const safe = safeMdUrl(href.replace(/&amp;/g, "&"));
      if (!safe) return label;
      return stash(`<a href="${escapeHtmlMd(safe)}" target="_blank" rel="noopener noreferrer">${label}</a>`);
    });
    s = s.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");
    s = s.replace(/(^|[^\*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
    s = s.replace(/\u0000TOK(\d+)\u0000/g, (_, idx) => tokens[Number(idx)] || "");
    return s;
  }

  function renderChatMarkdown(raw) {
    const src = String(raw || "").replace(/\r\n/g, "\n").replace(/\u0000/g, "");
    const blocks = [];
    // Extract fenced code blocks first so their contents stay untouched
    const withPlaceholders = src.replace(/```([a-zA-Z0-9_+-]*)\n?([\s\S]*?)```/g, (_, lang, code) => {
      const idx = blocks.length;
      const langLbl = lang ? `<span class="chat-md-lang">${escapeHtmlMd(lang)}</span>` : "";
      const safeCode = escapeHtmlMd(code.replace(/\n$/, ""));
      blocks.push(
        `<div class="chat-md-codeblock">${langLbl}<button type="button" class="chat-md-copy-btn" data-copy-code="1">Copy</button><pre><code>${safeCode}</code></pre></div>`
      );
      return `\n\u0000BLOCK${idx}\u0000\n`;
    });

    const lines = withPlaceholders.split("\n");
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();
      if (!trimmed) {
        i += 1;
        continue;
      }

      const bMatch = trimmed.match(/^\u0000BLOCK(\d+)\u0000$/);
      if (bMatch) {
        out.push(blocks[Number(bMatch[1])] || "");
        i += 1;
        continue;
      }

      if (/^(\*\*\*|---|___)\s*$/.test(trimmed)) {
        out.push("<hr>");
        i += 1;
        continue;
      }

      const hMatch = line.match(/^(#{1,4})\s+(.*)$/);
      if (hMatch) {
        const lvl = hMatch[1].length;
        out.push(`<h${lvl}>${renderInlineMd(escapeHtmlMd(hMatch[2]))}</h${lvl}>`);
        i += 1;
        continue;
      }

      if (trimmed.startsWith(">")) {
        const qLines = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          qLines.push(lines[i].trim().replace(/^>\s?/, ""));
          i += 1;
        }
        out.push(`<blockquote>${renderInlineMd(escapeHtmlMd(qLines.join("\n"))).replace(/\n/g, "<br>")}</blockquote>`);
        continue;
      }

      // Markdown table detection
      if (
        trimmed.includes("|") &&
        i + 1 < lines.length &&
        /^\s*\|?(?:\s*:?-+:?\s*\|)+(?:\s*:?-+:?\s*)?$/.test(lines[i + 1]) &&
        lines[i + 1].includes("-")
      ) {
        const splitRow = (r) =>
          r.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
        const headers = splitRow(line);
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].trim().includes("|") && lines[i].trim() !== "") {
          rows.push(splitRow(lines[i]));
          i += 1;
        }
        const thead = `<thead><tr>${headers.map((h) => `<th>${renderInlineMd(escapeHtmlMd(h))}</th>`).join("")}</tr></thead>`;
        const tbody = `<tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${renderInlineMd(escapeHtmlMd(c))}</td>`).join("")}</tr>`).join("")}</tbody>`;
        out.push(`<div class="chat-md-table-wrap"><table>${thead}${tbody}</table></div>`);
        continue;
      }

      // Unordered list
      if (/^\s*[-*+]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
          items.push(renderInlineMd(escapeHtmlMd(lines[i].replace(/^\s*[-*+]\s+/, ""))));
          i += 1;
        }
        out.push(`<ul>${items.map((it) => `<li>${it}</li>`).join("")}</ul>`);
        continue;
      }

      // Ordered list
      if (/^\s*\d+\.\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
          items.push(renderInlineMd(escapeHtmlMd(lines[i].replace(/^\s*\d+\.\s+/, ""))));
          i += 1;
        }
        out.push(`<ol>${items.map((it) => `<li>${it}</li>`).join("")}</ol>`);
        continue;
      }

      // Paragraph (stop before blank line, block placeholder, heading, list, quote, hr, or table)
      const pLines = [];
      while (i < lines.length) {
        const l = lines[i];
        const t = l.trim();
        if (
          !t ||
          /^\u0000BLOCK\d+\u0000$/.test(t) ||
          /^(#{1,4})\s+/.test(l) ||
          /^(\*\*\*|---|___)\s*$/.test(t) ||
          t.startsWith(">") ||
          /^\s*[-*+]\s+/.test(l) ||
          /^\s*\d+\.\s+/.test(l)
        ) {
          break;
        }
        pLines.push(renderInlineMd(escapeHtmlMd(l)));
        i += 1;
      }
      if (pLines.length) {
        out.push(`<p>${pLines.join("<br>")}</p>`);
      } else {
        i += 1;
      }
    }

    return out.join("\n");
  }

  function setChatSearchStatus(text) {
    const pill = document.getElementById("chat-search-status");
    if (!pill) return;
    if (!text) {
      pill.textContent = "";
      pill.classList.add("hidden");
    } else {
      pill.textContent = text;
      pill.classList.remove("hidden");
    }
  }

  function renderChatPendingFiles() {
    const box = document.getElementById("chat-pending-files");
    if (!box) return;
    box.innerHTML = "";
    const files = state.chatPendingFiles || [];
    files.forEach((f, idx) => {
      const chip = document.createElement("span");
      chip.className = "chat-att-chip";
      const lbl = document.createElement("span");
      lbl.textContent = f.name || "file";
      const rm = document.createElement("button");
      rm.type = "button";
      rm.textContent = "×";
      rm.title = "Remove attachment";
      rm.addEventListener("click", () => {
        state.chatPendingFiles.splice(idx, 1);
        renderChatPendingFiles();
      });
      chip.append(lbl, rm);
      box.appendChild(chip);
    });
  }

  function syncChatToolsBar() {
    const bar = document.getElementById("chat-tools-bar");
    const modeSwitcher = document.getElementById("mode-switcher");
    const isChat = state.currentStory?.mode === "chat";
    if (bar) bar.classList.toggle("hidden", !isChat);
    if (modeSwitcher) modeSwitcher.classList.toggle("hidden", isChat);
    if (isChat && els.playerInput && /What do you do/i.test(els.playerInput.placeholder || "")) {
      els.playerInput.placeholder = "Message...";
    }
    const sBtn = document.getElementById("btn-chat-search");
    if (sBtn) {
      const on = Boolean(state.chatSearchEnabled);
      sBtn.classList.toggle("active", on);
      sBtn.setAttribute("aria-pressed", on ? "true" : "false");
    }
    const dBtn = document.getElementById("btn-chat-deep-recall");
    if (dBtn) {
      const on = Boolean(state.chatDeepRecall);
      dBtn.classList.toggle("active", on);
      dBtn.setAttribute("aria-pressed", on ? "true" : "false");
    }
  }

  function appendChatExtras(container, seg) {
    if (Array.isArray(seg.attachments) && seg.attachments.length) {
      const attRow = document.createElement("div");
      attRow.className = "chat-att-row";
      for (const a of seg.attachments) {
        const safeUploadUrl = typeof a.url === "string" && /^\/api\/uploads\/[^/\\]+$/.test(a.url) ? a.url : "";
        if (a.kind === "image" && safeUploadUrl && !a.missing) {
          const link = document.createElement("a");
          link.href = safeUploadUrl;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          const img = document.createElement("img");
          img.src = safeUploadUrl;
          img.alt = a.name || "image";
          img.loading = "lazy";
          img.className = "chat-att-thumb";
          link.appendChild(img);
          attRow.appendChild(link);
        } else {
          const chip = document.createElement("span");
          chip.className = "chat-att-chip" + (a.missing ? " missing" : "");
          chip.textContent = a.missing ? `${a.name || "doc"} (not in export)` : (a.name || "file");
          attRow.appendChild(chip);
        }
      }
      container.appendChild(attRow);
    }

    const meta = seg.meta;
    if (!meta || typeof meta !== "object") return;
    if (Array.isArray(meta.sources) && meta.sources.length) {
      const det = document.createElement("details");
      det.className = "chat-meta-details";
      const sum = document.createElement("summary");
      const qCount = Array.isArray(meta.search_queries) ? meta.search_queries.length : 0;
      sum.textContent = qCount
        ? `Searched ${qCount} quer${qCount === 1 ? "y" : "ies"} · ${meta.sources.length} sources`
        : `${meta.sources.length} web sources`;
      det.appendChild(sum);
      const list = document.createElement("div");
      list.className = "chat-meta-list";
      meta.sources.forEach((src, i) => {
        const item = document.createElement("div");
        item.className = "chat-meta-item";
        const rawUrl = typeof src.url === "string" ? src.url.trim() : "";
        if (/^https?:\/\//i.test(rawUrl)) {
          const a = document.createElement("a");
          a.href = rawUrl;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          a.textContent = `[${i + 1}] ${src.title || rawUrl}`;
          item.appendChild(a);
        } else {
          const span = document.createElement("span");
          span.textContent = `[${i + 1}] ${src.title || "Source"}`;
          item.appendChild(span);
        }
        list.appendChild(item);
      });
      det.appendChild(list);
      container.appendChild(det);
    }
    if (Array.isArray(meta.recalled) && meta.recalled.length) {
      const det = document.createElement("details");
      det.className = "chat-meta-details";
      const sum = document.createElement("summary");
      sum.textContent = `Recalled ${meta.recalled.length} memor${meta.recalled.length === 1 ? "y" : "ies"}`;
      det.appendChild(sum);
      const list = document.createElement("div");
      list.className = "chat-meta-list";
      for (const r of meta.recalled) {
        const item = document.createElement("div");
        item.className = "chat-meta-item";
        const span = document.createElement("span");
        span.textContent = `[${r.date_label || ""} ${r.msg_ref || ""}] ${r.snippet || ""}`;
        const muteBtn = document.createElement("button");
        muteBtn.type = "button";
        muteBtn.className = "ghost-btn small-btn";
        muteBtn.textContent = r.muted ? "Unmute" : "Mute";
        muteBtn.addEventListener("click", async () => {
          const nextMuted = !r.muted;
          await api(`/api/stories/${encodeURIComponent(state.currentStory.id)}/rag-mute`, {
            method: "POST",
            body: JSON.stringify({ chunk_id: r.id, muted: nextMuted }),
          });
          r.muted = nextMuted;
          muteBtn.textContent = nextMuted ? "Unmute" : "Mute";
        });
        item.append(span, muteBtn);
        list.appendChild(item);
      }
      det.appendChild(list);
      container.appendChild(det);
    }
  }

  async function uploadChatFiles(fileList) {
    if (!state.currentStory?.id || !fileList?.length) return;
    if (!Array.isArray(state.chatPendingFiles)) state.chatPendingFiles = [];
    for (const file of Array.from(fileList)) {
      if (file.size > 15 * 1024 * 1024) {
        showError(`File too large (max 15 MB): ${file.name}`);
        continue;
      }
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error(`Failed to read ${file.name}`));
        reader.readAsDataURL(file);
      });
      try {
        const resp = await api(`/api/stories/${encodeURIComponent(state.currentStory.id)}/uploads`, {
          method: "POST",
          body: JSON.stringify({ name: file.name, mime: file.type || "", data_b64: dataUrl }),
        });
        if (resp?.attachment) {
          state.chatPendingFiles.push(resp.attachment);
          renderChatPendingFiles();
        }
      } catch (err) {
        showError(err.message || `Upload failed: ${file.name}`);
      }
    }
  }

  function bindChatControls() {
    const sBtn = document.getElementById("btn-chat-search");
    const dBtn = document.getElementById("btn-chat-deep-recall");
    const aBtn = document.getElementById("btn-chat-attach");
    const fInput = document.getElementById("chat-file-input");
    if (sBtn) {
      sBtn.addEventListener("click", () => {
        state.chatSearchEnabled = !state.chatSearchEnabled;
        syncChatToolsBar();
      });
    }
    if (dBtn) {
      dBtn.addEventListener("click", () => {
        state.chatDeepRecall = !state.chatDeepRecall;
        syncChatToolsBar();
      });
    }
    if (aBtn && fInput) {
      aBtn.addEventListener("click", () => fInput.click());
      fInput.addEventListener("change", async () => {
        await uploadChatFiles(fInput.files);
        fInput.value = "";
      });
    }
    if (els.playerInput) {
      els.playerInput.addEventListener("paste", async (e) => {
        if (state.currentStory?.mode !== "chat") return;
        const items = Array.from(e.clipboardData?.items || []);
        const files = items.filter((it) => it.kind === "file").map((it) => it.getAsFile()).filter(Boolean);
        if (files.length) {
          await uploadChatFiles(files);
        }
      });
    }
    if (els.storyFeed) {
      els.storyFeed.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-copy-code]");
        if (!btn) return;
        e.stopPropagation();
        const codeEl = btn.parentElement?.querySelector("code");
        if (!codeEl) return;
        navigator.clipboard?.writeText(codeEl.textContent || "").then(() => {
          btn.textContent = "Copied";
          setTimeout(() => { btn.textContent = "Copy"; }, 1200);
        }).catch(() => {});
      });
    }
  }

  function bindSettingsDrawerResize() {
    const handle = document.getElementById("settings-resize-handle");
    const drawer = document.getElementById("drawer-settings");
    if (!handle || !drawer) return;

    const STORAGE_KEY = "ai_rpg_settings_drawer_width";
    const mqDesktop = window.matchMedia("(min-width: 901px)");

    const clampWidth = (w) => {
      const maxW = Math.min(920, Math.round(window.innerWidth * 0.75));
      return Math.max(320, Math.min(maxW, Math.round(w)));
    };

    const applySavedWidth = () => {
      if (!mqDesktop.matches) {
        drawer.style.removeProperty("--settings-drawer-width");
        return;
      }
      const saved = Number(localStorage.getItem(STORAGE_KEY));
      if (Number.isFinite(saved) && saved >= 320) {
        drawer.style.setProperty("--settings-drawer-width", `${clampWidth(saved)}px`);
      }
    };

    applySavedWidth();
    window.addEventListener("resize", applySavedWidth);
    if (mqDesktop.addEventListener) {
      mqDesktop.addEventListener("change", applySavedWidth);
    }

    let dragging = false;
    handle.addEventListener("pointerdown", (e) => {
      if (!mqDesktop.matches || e.button !== 0) return;
      dragging = true;
      document.body.classList.add("is-resizing-drawer");
      handle.setPointerCapture?.(e.pointerId);
      e.preventDefault();
    });

    window.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      const w = clampWidth(window.innerWidth - e.clientX);
      drawer.style.setProperty("--settings-drawer-width", `${w}px`);
    });

    const endDrag = () => {
      if (!dragging) return;
      dragging = false;
      document.body.classList.remove("is-resizing-drawer");
      const cur = parseInt(drawer.style.getPropertyValue("--settings-drawer-width"), 10);
      if (Number.isFinite(cur) && cur >= 320) {
        localStorage.setItem(STORAGE_KEY, String(cur));
      }
    };
    window.addEventListener("pointerup", endDrag);
    window.addEventListener("pointercancel", endDrag);

    handle.addEventListener("dblclick", () => {
      localStorage.removeItem(STORAGE_KEY);
      drawer.style.removeProperty("--settings-drawer-width");
    });
  }

  bindSettingsDrawerResize();

  bindChatControls();

  init().catch((err) => {
    showError(err.message);
  });
})();
