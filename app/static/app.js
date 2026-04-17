// Frontend for What-If Scenarios.
// Home: experiences table. Dropdown selects an experience, showing its
// details and related scenarios. Picking a scenario loads every related
// table (holdings, benchmarks, tcosts, risk_exposures, optimization_inputs,
// cov_matrix).

const SCENARIO_TABLE_ORDER = [
  "holdings",
  "benchmarks",
  "tcosts",
  "risk_exposures",
  "optimization_inputs",
  "cov_matrix",
];

const state = {
  experiences: [],
  selectedExperienceId: null,
  scenarios: [],
  selectedScenarioId: null,
  // Changes keyed by table; { [table]: { [column]: newValue } }
  scenarioEdits: {},
  // True while the current scenario was freshly cloned so the Save button is
  // shown and the scenario tables are rendered editable.
  scenarioEditable: false,
};

async function fetchJson(url, options = {}) {
  const r = await fetch(url, options);
  if (!r.ok) {
    const text = await r.text().catch(() => "");
    throw new Error(`${r.status} ${r.statusText} – ${text}`);
  }
  if (r.status === 204) return null;
  return r.json();
}

function postJson(url, body) {
  return fetchJson(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function putJson(url, body) {
  return fetchJson(url, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function renderTable(rows, containerEl, options = {}) {
  containerEl.innerHTML = "";
  if (!rows || rows.length === 0) {
    containerEl.innerHTML = '<div class="empty">No rows.</div>';
    return;
  }
  const allCols = Object.keys(rows[0]);
  const cols = options.editable
    ? allCols.filter((c) => c !== "scenario_id")
    : allCols;
  const table = document.createElement("table");
  const thead = document.createElement("thead");
  const trh = document.createElement("tr");
  for (const c of cols) {
    const th = document.createElement("th");
    th.textContent = c;
    trh.appendChild(th);
  }
  thead.appendChild(trh);
  table.appendChild(thead);

  const actions = Array.isArray(options.rowActions) ? options.rowActions : [];
  if (actions.length) {
    const th = document.createElement("th");
    th.textContent = "";
    th.className = "actions-col";
    trh.appendChild(th);
  }

  const tbody = document.createElement("tbody");
  for (const row of rows) {
    const tr = document.createElement("tr");
    if (options.selectable) {
      tr.classList.add("selectable");
      tr.dataset.key = String(row[options.idCol]);
      if (options.activeKey != null && row[options.idCol] == options.activeKey) {
        tr.classList.add("active");
      }
      tr.addEventListener("click", () => options.onSelect(row));
    }
    for (const c of cols) {
      const td = document.createElement("td");
      const v = row[c];
      const displayText = v === null || v === undefined ? "" : String(v);
      if (options.editable && c !== "scenario_id") {
        td.classList.add("editable-cell");
        const input = document.createElement("input");
        input.type = "text";
        input.value = displayText;
        input.dataset.col = c;
        input.addEventListener("input", () => {
          td.classList.add("dirty");
          options.onEdit && options.onEdit(c, input.value);
        });
        td.appendChild(input);
      } else {
        td.textContent = displayText;
      }
      tr.appendChild(td);
    }
    if (actions.length) {
      const td = document.createElement("td");
      td.className = "actions-cell";
      for (const act of actions) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `btn btn-secondary btn-sm${act.className ? " " + act.className : ""}`;
        btn.textContent = act.label;
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          act.onClick(row);
        });
        td.appendChild(btn);
      }
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  containerEl.appendChild(table);
}

function renderError(el, err) {
  el.innerHTML = "";
  const box = document.createElement("div");
  box.className = "error";
  box.textContent = `Error: ${err.message || err}`;
  el.appendChild(box);
}

function renderExperienceDetails(exp) {
  const el = document.getElementById("experience-details");
  el.innerHTML = "";
  const entries = Object.entries(exp);
  for (const [k, v] of entries) {
    const keyEl = document.createElement("div");
    keyEl.className = "k";
    keyEl.textContent = k;
    const valEl = document.createElement("div");
    valEl.className = "v";
    valEl.textContent = v === null || v === undefined ? "—" : String(v);
    el.appendChild(keyEl);
    el.appendChild(valEl);
  }
}

function populateExperienceDropdown() {
  const select = document.getElementById("experience-select");
  // Keep the first placeholder option, rebuild the rest.
  const placeholder = select.querySelector("option[value='']");
  select.innerHTML = "";
  if (placeholder) select.appendChild(placeholder);
  for (const exp of state.experiences) {
    const opt = document.createElement("option");
    opt.value = exp.experience_id;
    opt.textContent = exp.experience_name;
    select.appendChild(opt);
  }
}

async function loadExperiences() {
  try {
    state.experiences = await fetchJson("/api/experiences");
    populateExperienceDropdown();
  } catch (err) {
    const section = document.getElementById("selector-section");
    const box = document.createElement("div");
    box.className = "error";
    box.textContent = `Error loading experiences: ${err.message || err}`;
    section.appendChild(box);
  }
}

async function loadCurrentUser() {
  const el = document.getElementById("header-user");
  try {
    const { user } = await fetchJson("/api/user");
    el.textContent = user || "";
  } catch {
    el.textContent = "";
  }
}

async function loadScenarios(experienceId) {
  const wrap = document.getElementById("scenarios-table-wrap");
  wrap.innerHTML = '<div class="empty">Loading scenarios&hellip;</div>';
  document.getElementById("scenarios-section").hidden = false;
  try {
    const rows = await fetchJson(`/api/experiences/${experienceId}/scenarios`);
    state.scenarios = rows;
    if (rows.length === 0) {
      wrap.innerHTML = '<div class="empty">No scenarios for this experience.</div>';
      return;
    }
    renderTable(rows, wrap, {
      selectable: true,
      idCol: "scenario_id",
      activeKey: state.selectedScenarioId,
      onSelect: (row) => selectScenario(row.scenario_id, false),
      rowActions: [
        {
          label: "Clone",
          onClick: (row) => openCloneForScenario(row),
        },
      ],
    });
  } catch (err) {
    renderError(wrap, err);
  }
}

async function selectExperience(experienceId) {
  state.selectedExperienceId = experienceId;
  state.selectedScenarioId = null;
  state.scenarioEdits = {};
  state.scenarioEditable = false;

  // Reset downstream sections.
  document.getElementById("scenario-details-section").hidden = true;
  document.getElementById("scenario-tables").innerHTML = "";
  document.getElementById("save-scenario-btn").hidden = true;
  document.getElementById("save-status").textContent = "";

  const detailsSection = document.getElementById("experience-details-section");
  if (!experienceId) {
    detailsSection.hidden = true;
    document.getElementById("scenarios-section").hidden = true;
    return;
  }

  try {
    const exp = await fetchJson(`/api/experiences/${experienceId}`);
    renderExperienceDetails(exp);
    detailsSection.hidden = false;
    await loadScenarios(experienceId);
  } catch (err) {
    renderError(document.getElementById("experience-details"), err);
    detailsSection.hidden = false;
  }
}

async function selectScenario(scenarioId, editable = false) {
  state.selectedScenarioId = scenarioId;
  state.scenarioEdits = {};
  state.scenarioEditable = !!editable;
  document.getElementById("save-status").textContent = "";
  document.getElementById("save-scenario-btn").hidden = !editable;

  // Re-render scenarios table to update highlight.
  const wrap = document.getElementById("scenarios-table-wrap");
  renderTable(state.scenarios, wrap, {
    selectable: true,
    idCol: "scenario_id",
    activeKey: scenarioId,
    onSelect: (row) => selectScenario(row.scenario_id, false),
    rowActions: [
      {
        label: "Clone",
        onClick: (row) => openCloneForScenario(row),
      },
    ],
  });

  const section = document.getElementById("scenario-details-section");
  const container = document.getElementById("scenario-tables");
  section.hidden = false;
  container.innerHTML = '<div class="empty">Loading scenario tables&hellip;</div>';
  try {
    const data = await fetchJson(`/api/scenarios/${scenarioId}`);
    container.innerHTML = "";
    for (const name of SCENARIO_TABLE_ORDER) {
      const rows = data[name] || [];
      const block = document.createElement("div");
      block.className = "scenario-table-block";
      if (editable) block.classList.add("editable");
      const h = document.createElement("h3");
      h.textContent = name;
      const count = document.createElement("span");
      count.className = "row-count";
      count.textContent = `${rows.length} row${rows.length === 1 ? "" : "s"}`;
      h.appendChild(count);
      block.appendChild(h);

      const tblWrap = document.createElement("div");
      tblWrap.className = "table-wrap";
      block.appendChild(tblWrap);
      renderTable(rows, tblWrap, {
        editable: editable,
        onEdit: (col, val) => {
          if (!state.scenarioEdits[name]) state.scenarioEdits[name] = {};
          state.scenarioEdits[name][col] = val;
        },
      });
      container.appendChild(block);
    }
  } catch (err) {
    renderError(container, err);
  }
}

// ----- Modals -----

function openModal(id) {
  const el = document.getElementById(id);
  el.hidden = false;
  const firstInput = el.querySelector("input, select, textarea");
  if (firstInput) setTimeout(() => firstInput.focus(), 0);
}

function closeModal(id) {
  const el = document.getElementById(id);
  el.hidden = true;
  const form = el.querySelector("form");
  if (form) form.reset();
  const errBox = el.querySelector(".modal-error");
  if (errBox) {
    errBox.hidden = true;
    errBox.textContent = "";
  }
}

function wireModalDismiss() {
  document.querySelectorAll("[data-close]").forEach((el) => {
    el.addEventListener("click", () => closeModal(el.dataset.close));
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    document.querySelectorAll(".modal:not([hidden])").forEach((m) => closeModal(m.id));
  });
}

function showModalError(modalId, msg) {
  const el = document.getElementById(`${modalId}-error`);
  el.textContent = msg;
  el.hidden = false;
}

async function handleCreateExperience(e) {
  e.preventDefault();
  const form = e.currentTarget;
  const data = new FormData(form);
  const payload = {
    experience_name: String(data.get("experience_name") || "").trim(),
    description: String(data.get("description") || "").trim(),
  };
  if (!payload.experience_name) {
    showModalError("experience-modal", "Experience name is required.");
    return;
  }
  const submitBtn = form.querySelector("button[type=submit]");
  submitBtn.disabled = true;
  try {
    const created = await postJson("/api/experiences", payload);
    closeModal("experience-modal");
    // Reload list, select the new one, show details.
    await loadExperiences();
    const select = document.getElementById("experience-select");
    select.value = String(created.experience_id);
    await selectExperience(created.experience_id);
    // Prompt clone flow immediately.
    openScenarioModal();
  } catch (err) {
    showModalError("experience-modal", err.message || String(err));
  } finally {
    submitBtn.disabled = false;
  }
}

function resetScenarioModal() {
  // Restore the source dropdown (in case the prior invocation hid it).
  const select = document.getElementById("source-scenario-select");
  const selectLabel = select.closest("label");
  if (selectLabel) selectLabel.hidden = false;
  // When the dropdown is visible it participates in validation and submission.
  select.disabled = false;
  const info = document.getElementById("scenario-source-info");
  if (info) info.remove();
  const form = document.getElementById("scenario-form");
  delete form.dataset.sourceScenarioId;
}

async function openScenarioModal() {
  if (!state.selectedExperienceId) {
    alert("Select or create an experience first.");
    return;
  }
  resetScenarioModal();
  // Populate the source-scenario dropdown with every scenario in the system.
  const select = document.getElementById("source-scenario-select");
  select.innerHTML = '<option value="">-- loading scenarios --</option>';
  openModal("scenario-modal");
  try {
    const scenarios = await fetchJson("/api/scenarios");
    select.innerHTML = '<option value="">-- choose a scenario --</option>';
    for (const s of scenarios) {
      const opt = document.createElement("option");
      opt.value = s.scenario_id;
      const desc = s.description || `(no description) · ${s.scenario_id}`;
      opt.textContent = desc;
      select.appendChild(opt);
    }
    if (scenarios.length === 0) {
      select.innerHTML = '<option value="">-- no scenarios to clone from --</option>';
    }
  } catch (err) {
    showModalError("scenario-modal", `Could not load scenarios: ${err.message || err}`);
  }
}

function openCloneForScenario(row) {
  resetScenarioModal();
  const form = document.getElementById("scenario-form");
  form.dataset.sourceScenarioId = String(row.scenario_id);
  // Hide the source dropdown — the source is fixed by the row button. The
  // select has `required`, so disable it too or browser form validation will
  // silently block submission on the hidden control.
  const sourceSelect = document.getElementById("source-scenario-select");
  const selectLabel = sourceSelect.closest("label");
  if (selectLabel) selectLabel.hidden = true;
  sourceSelect.disabled = true;
  // Insert a read-only banner that names the scenario being cloned.
  const info = document.createElement("div");
  info.id = "scenario-source-info";
  info.className = "source-info";
  const desc = row.description || `(no description)`;
  info.textContent = `Cloning scenario: ${desc} · ${row.scenario_id}`;
  const body = form;
  body.insertBefore(info, body.firstChild);
  openModal("scenario-modal");
}

async function handleCloneScenario(e) {
  e.preventDefault();
  const form = e.currentTarget;
  const data = new FormData(form);
  const sourceId = String(
    form.dataset.sourceScenarioId || data.get("source_scenario_id") || ""
  ).trim();
  const description = String(data.get("description") || "").trim();
  if (!sourceId) {
    showModalError("scenario-modal", "Please pick a scenario to clone.");
    return;
  }
  if (!description) {
    showModalError("scenario-modal", "Description is required.");
    return;
  }
  const payload = {
    source_scenario_id: parseInt(sourceId, 10),
    experience_id: state.selectedExperienceId,
    description,
  };
  const submitBtn = form.querySelector("button[type=submit]");
  submitBtn.disabled = true;
  try {
    const created = await postJson("/api/scenarios", payload);
    closeModal("scenario-modal");
    // Refresh scenarios list for this experience, then open the new scenario
    // in edit mode.
    await loadScenarios(state.selectedExperienceId);
    await selectScenario(created.scenario_id, true);
  } catch (err) {
    showModalError("scenario-modal", err.message || String(err));
  } finally {
    submitBtn.disabled = false;
  }
}

async function handleSaveScenario() {
  const scenarioId = state.selectedScenarioId;
  if (!scenarioId) return;
  const statusEl = document.getElementById("save-status");
  const btn = document.getElementById("save-scenario-btn");
  const edits = state.scenarioEdits;
  const hasEdits = Object.keys(edits).some((k) => Object.keys(edits[k] || {}).length > 0);
  if (!hasEdits) {
    statusEl.className = "save-status";
    statusEl.textContent = "No changes to save.";
    return;
  }
  btn.disabled = true;
  statusEl.className = "save-status";
  statusEl.textContent = "Saving…";
  try {
    const res = await putJson(`/api/scenarios/${scenarioId}`, edits);
    const parts = Object.entries(res.rows_updated || {}).map(
      ([t, n]) => `${t}: ${n}`
    );
    // Reload the page view: same experience + scenario already selected,
    // read-only mode (Save button hidden, scenario_id column restored).
    await selectScenario(scenarioId, false);
    statusEl.className = "save-status ok";
    statusEl.textContent = `Saved. ${parts.join(", ") || "No rows updated."}`;
  } catch (err) {
    statusEl.className = "save-status err";
    statusEl.textContent = `Save failed: ${err.message || err}`;
  } finally {
    btn.disabled = false;
  }
}

function init() {
  document.getElementById("experience-select").addEventListener("change", (e) => {
    const v = e.target.value;
    selectExperience(v ? parseInt(v, 10) : null);
  });
  document
    .getElementById("new-experience-btn")
    .addEventListener("click", () => openModal("experience-modal"));
  document
    .getElementById("experience-form")
    .addEventListener("submit", handleCreateExperience);
  document
    .getElementById("scenario-form")
    .addEventListener("submit", handleCloneScenario);
  document
    .getElementById("save-scenario-btn")
    .addEventListener("click", handleSaveScenario);
  wireModalDismiss();
  loadExperiences();
  loadCurrentUser();
}

document.addEventListener("DOMContentLoaded", init);
