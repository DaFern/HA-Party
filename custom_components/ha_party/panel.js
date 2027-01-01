// HA Party host panel. No bundler, external assets or client-side storage.
const escapeText = value => String(value).replace(/[&<>"']/g, ch => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[ch]);
const icon = name => `<ha-icon icon="mdi:${name}" aria-hidden="true"></ha-icon>`;
const button = (action, title, style = "", params = "") =>
  `<button type="button" class="${style}" data-action="${action}" ${params}>${title}</button>`;
const activity = (name = "", minutes = 20, short = 10, priority = "optional") =>
  ({ name, minutes, short, priority });
const defaults = { minutes: 20, short: 10, priority: "optional", gap: 5 };
const catalogue = [
  [activity("Food break", 30, 15), "Catch up over food", "Everyone", "Snacks"],
  [activity("Charades"), "Act out a secret word", "4+", "Word slips"],
  [activity("Team quiz", 40, 20), "Run your own question rounds", "2+", "Questions, paper and pens"],
  [activity("Music round", 25, 15), "Guess the title and artist", "2+", "Player and song list"],
  [activity("Puzzle race", 25, 10), "Race to finish first", "2+", "Matching puzzles"],
  [activity("Scavenger hunt", 15, 10), "Find the items on a list", "2+", "Clues"],
  [activity("Karaoke", 45, 20), "Take turns singing", "1+", "Karaoke setup"],
  [activity("Dance break", 20, 10), "Get everyone moving", "Everyone", "Music"],
  [activity("Awards", 15, 5), "Celebrate memorable moments", "Everyone", "Award list"],
  [activity("Predictions", 15, 10), "Seal guesses for next time", "Everyone", "Paper and envelope"],
];
function uniqueName(name, rows) {
  const taken = new Set(rows.map(row => row.name.trim().toLowerCase()));
  let copy = name;
  for (let n = 2; taken.has(copy.toLowerCase()); n++) {
    const suffix = ` (${n})`;
    copy = name.slice(0, 64 - suffix.length) + suffix;
  }
  return copy;
}

function totals(rows, pace, gap) {
  const minutes = row => (pace === "short" ? row.short : row.minutes) || 0;
  const must = rows.filter(row => row.priority === "must");
  const required = must.reduce((sum, row) => sum + minutes(row), 0) +
    Math.max(0, must.length - 1) * gap;
  const all = rows.reduce((sum, row) => sum + minutes(row), 0) +
    Math.max(0, rows.length - 1) * gap;
  return { count: must.length, required, extra: all - required };
}
const example = type => {
  switch (type) {
    case "Birthday":
      return { name: type, activities: [activity("Party games"), activity("Cake", 15, 10, "must"),
        activity("Dancing", 45, 20)], moments: [{ name: "Light the candles", time: "19:00" }] };
    case "Games night":
      return { name: type, activities: [activity("Team quiz", 40, 20, "must"),
        activity("Snack break"), activity("Board games", 60, 30)], moments: [] };
    case "New Year’s Eve":
      return { name: type, activities: [activity("Buffet", 30, 20), activity("Karaoke", 45, 20),
        activity("Predictions", 15, 10)], moments: [
        { name: "Gather for the countdown", time: "23:55" }, { name: "Happy New Year!", time: "00:00" },
      ] };
    default:
      return { name: "", activities: [], moments: [] };
  }
};

const css = `
  :host { display:block; height:100%; background:var(--primary-background-color);
    color:var(--primary-text-color); font: 15px/1.45 var(--paper-font-body1_-_font-family, system-ui, sans-serif);
    --card:var(--card-background-color, #fff); --border:var(--divider-color, #8884);
    --quiet:var(--secondary-text-color); --accent:var(--primary-color); }
  * { box-sizing:border-box; min-width:0; }
  .shell { height:100%; overflow:auto; }
  header { display:flex; align-items:center; background:var(--app-header-background-color, var(--accent));
    color:var(--app-header-text-color, white); padding:4px 12px; height:56px; gap:12px; font-size:19px; }
  main { width:min(100%, 700px); margin:auto; padding:20px 14px 80px; }
  section, details { border:1px solid var(--border); border-radius:18px; padding:16px;
    margin:0 0 16px; background:var(--card); }
  h1,h2,h3,p { margin:0; overflow-wrap:anywhere; }
  h1 { font-size:clamp(23px,5vw,30px); line-height:1.2; letter-spacing:-.6px; }
  h2,summary { font-size:17px; font-weight:650; }
  h3 { font-size:19px; }
  summary { cursor:pointer; }
  small,.hint { color:var(--quiet); font-size:13px; }
  .eyebrow { font-size:11px; font-weight:750; letter-spacing:1.6px; text-transform:uppercase; }
  .hero { background:radial-gradient(circle at 110% -40%,#a052cd 0,transparent 55%),
    linear-gradient(125deg,#16244e,#372064); color:white; border:none; padding:20px; }
  .hero .eyebrow,.hero .hint { color:#d7d8ff; }
  .hero h1 { margin:6px 0; }
  .hero button { background:#ffffff20; border-color:#ffffff45; color:#fff; }
  .hero .primary { background:#a7f3df; color:#102e38; border-color:transparent; }
  .row { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
  .spread { justify-content:space-between; }
  .grow { flex:1 1 130px; }
  .space { margin-top:12px; }
  .grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; }
  .list { padding:12px 0; border-bottom:1px solid var(--border); }
  .list:last-child { border:0; padding-bottom:0; }
  .list > span { flex:1; overflow-wrap:anywhere; }
  button,select,input { border:1px solid var(--border); border-radius:12px; color:inherit;
    font:inherit; background:var(--card); padding:10px 12px; min-height:44px; max-width:100%; }
  button { cursor:pointer; font-size:14px; font-weight:600; overflow-wrap:anywhere; }
  button:hover { filter:brightness(.95); }
  button:disabled { opacity:.6; cursor:default; }
  button:focus-visible,summary:focus-visible { outline:3px solid var(--accent); }
  button.primary { background:var(--accent); color:var(--text-primary-color,white); border-color:transparent; }
  button.danger { color:var(--error-color,#bb3131); }
  button.plain { border-color:transparent; background:transparent; }
  button.tile { text-align:left; min-height:76px; }
  .tile small { display:block; margin-top:4px; font-weight:450; }
  .tile.must { border-left:4px solid var(--accent); }
  .tile.playing { border-color:var(--accent); }
  .tile.done,.tile.skipped { color:var(--quiet); }
  ha-icon { --mdc-icon-size:20px; vertical-align:middle; }
  .timer { font-size:26px; font-variant-numeric:tabular-nums; font-weight:650; }
  .warning { background:#ffe8ae; color:#503000; padding:10px; border-radius:10px; overflow-wrap:anywhere; }
  #error:not(:empty) { padding:12px; background:#ffded7; color:#6f1710; margin-bottom:12px;
    border-radius:10px; position:sticky; top:4px; z-index:1; }
  label { display:flex; flex-direction:column; font-size:13px; gap:4px; flex:1; }
  label input,label select { width:100%; font-size:16px; padding:8px; }
  .editRow { padding:14px 0; border-bottom:1px solid var(--border); }
  .tools button { padding:6px; min-width:40px; }
  .tools { gap:4px; }
  .handle { cursor:grab; padding:8px 2px; }
  .drop { outline:2px dashed var(--accent); }
  .picker button { width:100%; margin-top:7px; text-align:left; }
  .picker small { display:block; font-weight:400; }
  .estimate { padding-top:8px; }
  .editRow input { scroll-margin:100px; }
  .defaults { margin:12px 0 0; padding:10px; }
  .defaults summary { font-size:14px; }
  .footer button { flex:1 1 auto; }
  [hidden] { display:none !important; }
  .footer { position:sticky; bottom:0; background:var(--primary-background-color);
    padding:12px 0 max(12px,env(safe-area-inset-bottom)); }
  @media(max-width:440px) {
    main { padding:12px 10px 64px; } section,details,.hero { padding:13px; }
    button,select { padding:9px; } .row { gap:6px; } .row > .priority { flex-basis:100%; }
  }
`;

class PartyPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `<style>${css}</style><div class="shell">
      <header><ha-menu-button></ha-menu-button>HA Party</header>
      <main><div id="error" role="alert"></div><div id="body">Connecting…</div></main></div>`;
    this.body = this.shadowRoot.querySelector("#body");
    this.menu = this.shadowRoot.querySelector("ha-menu-button");
    this.body.addEventListener("click", event => {
      const target = event.target.closest("button[data-action]");
      if (target && !this.busy) this.clickAction(target.dataset);
    });
    this.body.addEventListener("input", event => this.updateDraft(event.target));
    this.body.addEventListener("invalid", event => {
      const options = event.target.closest(".options");
      if (options) {
        options.hidden = false;
        const row = options.closest(".editRow");
        this.openRow = Number(row.dataset.index);
        row.querySelector(".info").hidden = true;
        row.querySelector("[data-action=settings]").setAttribute("aria-expanded", "true");
      }
      const settings = event.target.closest(".defaults");
      if (settings) settings.open = true;
    }, true);
    this.body.addEventListener("focusin", () => { this.editing = null; });
    this.body.addEventListener("dragstart", event => {
      const handle = event.target.closest(".handle");
      if (!handle) return;
      this.drag = Number(handle.dataset.index);
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", String(this.drag));
    });
    this.body.addEventListener("dragover", event => {
      const row = event.target.closest('.editRow[data-section="activities"]');
      if (row && this.drag != null) {
        event.preventDefault();
        row.classList.add("drop");
      }
    });
    this.body.addEventListener("dragleave", event => event.target.closest(".drop")?.classList.remove("drop"));
    this.body.addEventListener("dragend", () => { this.drag = null; });
    this.body.addEventListener("drop", event => {
      const row = event.target.closest('.editRow[data-section="activities"]');
      if (this.drag == null) return;
      event.preventDefault();
      if (row) this.move(this.drag, Number(row.dataset.index));
      this.drag = null;
    });
    this.body.addEventListener("change", event => {
      const field = event.target;
      if (field.dataset.priority !== undefined && !this.busy) {
        this.send({ op: "priority", activity_id: field.dataset.priority, value: field.value });
      }
    });
    this.pace = "normal";
  }

  set narrow(value) { this.menu.narrow = value; }
  set hass(value) {
    this.menu.hass = value;
    this.ha = value;
    if (this.isConnected && this.connection !== value.connection) this.connect();
  }
  connectedCallback() {
    if (this.ha) this.connect();
    this.clock = setInterval(() => this.updateTime(), 1000);
  }
  disconnectedCallback() {
    clearInterval(this.clock);
    this.disconnect();
  }
  disconnect() {
    this.session = null;
    this.connection = null;
    this.unsubscribe?.().catch(() => {});
    this.unsubscribe = null;
  }
  async connect() {
    this.disconnect();
    const session = this.session = Symbol();
    this.connection = this.ha.connection;
    try {
      const release = await this.connection.subscribeMessage(state => {
        if (this.session !== session) return;
        this.receive(state);
      }, { type: "ha_party/subscribe" });
      if (this.session === session) this.unsubscribe = release;
      else await release();
    } catch {
      if (this.session === session) this.error("Can’t connect. Check administrator access and refresh.");
    }
  }
  receive(state) {
    const before = this.state?.live;
    const previousRevision = this.state?.revision;
    this.state = state;
    if (state) this.offset = state.now - Date.now() / 1000;
    if (this.draft && !this.busy && state && this.draftRevision !== state.revision) {
      // Timer and moment updates don't invalidate an activity-only draft.
      const live = state.live;
      if (this.tonight && this.tonight === live?.session && before?.session === live.session &&
          this.draftRevision === previousRevision &&
          JSON.stringify([before.activities, before.status]) === JSON.stringify([live.activities, live.status])) {
        this.draftRevision = state.revision;
        const estimate = this.body.querySelector(".estimate");
        if (estimate) estimate.textContent = this.summary();
        this.updateTime();
        return;
      }
      this.error("The party changed elsewhere. Cancel this edit to see the latest version.");
      if (this.body.querySelector("form")) return;
    }
    this.render();
  }
  error(message) {
    this.shadowRoot.querySelector("#error").textContent = message;
  }
  async send(command) {
    if (!this.state || this.busy) return;
    this.busy = true;
    this.error("");
    const revision = this.draft ? this.draftRevision : this.state.revision;
    this.body.inert = true;
    try {
      const state = await this.ha.callWS({ type: "ha_party/command", command: { ...command, revision } });
      this.draft = null;
      this.tonight = null;
      this.preview = false;
      this.error("");
      if (!this.state || state.revision >= this.state.revision) this.receive(state);
      else this.render();
      if (["save", "start", "end", "play", "edit_tonight", "undo_lineup"].includes(command.op)) this.top();
      if (command.op === "save_as" && this.body.querySelector(".saveResult")) {
        this.body.querySelector(".saveResult").textContent = `Saved as “${command.name.trim()}”.`;
      }
    } catch (err) {
      this.error(err.message || "Connection lost. Check the party before retrying.");
      this.render();
    } finally {
      this.busy = false;
      this.body.inert = false;
    }
  }
  top() { this.shadowRoot.querySelector(".shell").scrollTop = 0; }
  remember() {
    this.history.push(structuredClone(this.draft));
    if (this.history.length > 30) this.history.shift();
    const undo = this.body.querySelector("[data-action=undo]");
    if (undo) undo.disabled = false;
  }
  focusRow(section, index) {
    const row = this.body.querySelector(`.editRow[data-section="${section}"][data-index="${index}"]`);
    row?.scrollIntoView({ block: "nearest" });
    row?.querySelector("input:not(:disabled),button:not(:disabled)")?.focus();
  }
  move(from, to) {
    const rows = this.draft.activities;
    if (from !== to && to >= 0 && to < rows.length) {
      this.remember();
      rows.splice(to, 0, rows.splice(from, 1)[0]);
    }
    this.openRow = null;
    this.render();
    this.focusRow("activities", to);
  }
  addActivity(source, at = this.draft.activities.length) {
    const rows = this.draft.activities;
    this.remember();
    const { minutes, short, priority } = this.draft.defaults;
    const row = source ? { ...source, name: uniqueName(source.name, rows) } :
      activity("", minutes, short, priority);
    delete row.id;
    rows.splice(at, 0, row);
    this.picking = false;
    this.openRow = at;
    this.render();
    this.focusRow("activities", at);
  }
  clickAction({ action, id, index, section, template }) {
    const plan = this.state.plans[id];
    const live = this.state.live;
    const i = Number(index);
    switch (action) {
      case "edit":
      case "duplicate":
      case "tonight":
      case "new":
        this.tonight = action === "tonight" ? live.session : null;
        this.lockedId = live?.current?.id;
        this.draft = this.tonight ? structuredClone({
          ...this.state.plans[live.plan], activities: live.activities,
        }) : plan ? structuredClone(plan) : example(template);
        this.draft.defaults ??= { ...defaults };
        if (action === "edit") this.draft.id = id;
        if (action === "duplicate") {
          this.draft.name = uniqueName(plan.name, Object.values(this.state.plans));
          this.draft.activities.forEach(row => delete row.id);
        }
        this.history = [];
        this.openRow = null;
        this.picking = this.preview = false;
        this.draftRevision = this.state.revision;
        this.top();
        break;
      case "cancel":
        this.draft = null;
        this.tonight = null;
        this.preview = false;
        this.top();
        break;
      case "undo":
        this.draft = this.history.pop();
        this.openRow = null;
        break;
      case "preview":
        if (!this.preview && !this.body.querySelector("form").reportValidity()) return;
        this.preview = !this.preview;
        this.top();
        break;
      case "settings":
        this.openRow = this.openRow === i ? null : i;
        break;
      case "reset": {
        this.remember();
        const { minutes, short, priority } = this.draft.defaults;
        Object.assign(this.draft.activities[i], { minutes, short, priority });
        break;
      }
      case "up":
      case "down":
        return this.move(i, i + (action === "up" ? -1 : 1));
      case "copy":
        return this.addActivity(this.draft.activities[i], i + 1);
      case "pick":
        return this.addActivity(catalogue[i]?.[0]);
      case "back":
        this.picking = false;
        this.render();
        this.body.querySelector('[data-action="add"][data-section="activities"]').focus();
        return;
      case "add":
        if (section === "activities") {
          this.picking = true;
          this.render();
          this.top();
          this.body.querySelector("[type=search]").focus();
          return;
        }
        this.remember();
        this.draft.moments.push({ name: "", time: "" });
        this.render();
        this.focusRow("moments", this.draft.moments.length - 1);
        return;
      case "remove":
        this.remember();
        this.draft[section].splice(i, 1);
        this.openRow = null;
        break;
      case "save":
        if (!this.body.querySelector("form").reportValidity()) return;
        if (this.tonight) return this.send({
          op: "edit_tonight", session: this.tonight, activities: this.draft.activities,
        });
        if (this.draft.id && !confirm(`Update saved plan “${this.draft.name}”?\n${this.draft.activities.length} activities · ${this.draft.moments.length} moments\n${this.summary()}`)) return;
        return this.send({ ...this.draft, op: "save" });
      case "undo_lineup":
        return this.send({ op: action, session: live.session });
      case "save_as": {
        const name = prompt("Name for a new saved party", uniqueName(
          this.state.plans[live.plan].name, Object.values(this.state.plans)));
        if (name) return this.send({ op: action, session: live.session, name });
        return;
      }
      case "delete":
        if (confirm(`Delete the saved party “${plan.name}”?`)) this.send({ op: "delete", id });
        return;
      case "start":
        if (confirm(`Start “${plan.name}” now?`)) this.send({ op: "start", id, pace: this.pace });
        return;
      case "pace":
        if (live) return this.send({ op: "pace" });
        this.pace = this.pace === "short" ? "normal" : "short";
        break;
      case "end":
        if (confirm("End this party and cancel remaining timers? Your saved plan stays available.")) {
          this.send({ op: "end" });
        }
        return;
      case "play": {
        const target = live.activities.find(row => row.id === id).name;
        if (live.current && !confirm(`Finish ${live.current.name} and start ${target}?`)) return;
        return this.send({ op: "play", activity_id: id });
      }
      default:
        return this.send({ op: action });
    }
    if (!this.draft || this.draftRevision === this.state.revision) this.error("");
    this.render();
  }
  updateDraft(field) {
    if (field.type === "search") {
      const query = field.value.toLowerCase().trim();
      for (const option of this.body.querySelectorAll(".choice")) {
        option.hidden = !option.textContent.toLowerCase().includes(query);
      }
      return;
    }
    if (!this.draft || !field.name) return;
    if (this.editing !== field) this.remember();
    this.editing = field;
    const row = field.closest(".editRow")?.dataset;
    const item = row ? this.draft[row.section][Number(row.index)] :
      field.closest(".defaults") ? this.draft.defaults : this.draft;
    item[field.name] = field.type === "number" ? field.valueAsNumber : field.value;
    this.body.querySelector(".estimate").textContent = this.summary();
    if (["short", "minutes"].includes(field.name)) {
      this.validateDurations(field.closest(".lengths"));
    }
  }
  render() {
    const expanded = this.body.querySelector("details:not(.defaults)")?.open;
    const settings = this.body.querySelector(".defaults")?.open;
    if (!this.state) {
      this.body.textContent = "HA Party is offline.";
      return;
    }
    this.body.innerHTML = this.draft ? this.picking ? this.picker() :
      this.preview ? this.previewPlan() : this.editor() :
      this.state.live ? this.host(this.state.live) : this.library();
    if (expanded && this.body.querySelector("details:not(.defaults)")) this.body.querySelector("details:not(.defaults)").open = true;
    if (settings && this.body.querySelector(".defaults")) this.body.querySelector(".defaults").open = true;
    this.body.querySelectorAll(".lengths").forEach(row => this.validateDurations(row));
    this.body.querySelector("form")?.addEventListener("submit", e => {
      e.preventDefault();
      this.clickAction({ action: "save" });
    });
    this.updateTime();
  }
  paceButton(pace) {
    return button("pace", `${icon("speedometer")} Pace: ${pace === "short" ? "Short" : "Normal"}`);
  }
  library() {
    const plans = Object.entries(this.state.plans);
    return `<section class="hero"><div class="eyebrow">Standby</div>
      <h1>What’s the occasion?</h1><p class="hint">Pick a starting point, then make it yours.</p>
      <div class="grid space">${["Birthday", "Games night", "New Year’s Eve", "Blank party"]
        .map(name => button("new", name, name === "Blank party" ? "primary" : "", `data-template="${name}"`)).join("")}</div>
      </section><div class="row spread"><h2>Saved parties</h2>${this.paceButton(this.pace)}</div>
      ${plans.map(([id, plan]) => {
        const param = `data-id="${id}"`;
        return `<section class="space"><h3>${escapeText(plan.name)}</h3>
          <p class="hint">${plan.activities.length} activities · ${plan.moments.length} scheduled moments</p>
          <div class="row space">${button("start", "Start party", "primary grow", param)}
          ${button("edit", "Edit", "", param)}${button("duplicate", "Duplicate", "", param)}
          ${button("delete", "Delete", "plain danger", param)}</div></section>`;
      }).join("") || '<p class="hint space">Save a party above to host it as often as you like.</p>'}`;
  }
  picker() {
    return `<section class="picker"><h1>Add activity</h1>
      <p class="hint">Choose a ready-made timer or create your own. You run the game.</p>
      <label class="space">Find by name or equipment<input type="search" placeholder="Try puzzle or paper"></label>
      ${button("pick", "+ Custom activity<small>Just enter a name</small>", "primary")}
      ${catalogue.map(([row, blurb, players, kit], i) => button("pick",
        `${row.name} · ${row.minutes} min<small>${blurb} · ${players} · ${kit}</small>`,
        "choice", `data-index="${i}"`)).join("")}</section>
      <div class="row footer">${button("back", "Back to line-up")}</div>`;
  }
  validateDurations(row) {
    const short = row.querySelector("[name=short]");
    const normal = row.querySelector("[name=minutes]");
    short.setCustomValidity(short.valueAsNumber > normal.valueAsNumber ?
      "Short cannot be longer than Normal." : "");
  }
  summary() {
    const gap = this.draft.defaults.gap || 0;
    const live = this.tonight ? this.state.live : null;
    const rows = this.draft.activities.filter(row =>
      !["playing", "done", "skipped"].includes(live?.status[row.id]));
    const { count, required, extra } = totals(rows, live?.pace || this.pace, gap);
    return `${live ? "Remaining: " : ""}${count} must-play · ${required} min + ${extra} min optional, including ${gap} min between activities.`;
  }
  previewPlan() {
    const plan = this.draft;
    const pace = this.pace;
    const time = new Intl.DateTimeFormat("en-GB", {
      timeZone: this.ha.config.time_zone, hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).format(new Date((Date.now() / 1000 + this.offset) * 1000));
    const minutes = clock => Number(clock.slice(0, 2)) * 60 + Number(clock.slice(3, 5));
    const moments = plan.moments.map(m => ({
      ...m, inMinutes: (minutes(m.time) - minutes(time) + 1440) % 1440, status: "pending",
    })).sort((a, b) => a.inMinutes - b.inMinutes);
    const { required, extra } = totals(plan.activities, pace, plan.defaults.gap);
    const clashes = moments.filter(m => m.inMinutes < required + extra);
    const rows = plan.activities.map((row, i) => ({ ...row, id: String(i) }));
    return `<section><h2>Preview · ${pace === "short" ? "Short" : "Normal"} pace</h2>
      <p class="space">${this.summary()}</p>
      <p class="hint">If you start now at ${time} (${escapeText(this.ha.config.time_zone)}). Approximate clock times; controls are inactive.</p>
      ${clashes.map(m => `<p class="warning space">${m.time} · ${escapeText(m.name)} falls within
        ${m.inMinutes < required ? "must-play time. Try a shorter line-up or take a break for this moment." :
          "the full line-up. Consider moving an optional game until afterwards."}</p>`).join("")}</section>
      <div inert>${this.host({ activities: rows, status: rows.map(row => row.priority), moments, pace }, plan)}</div>
      <div class="row footer">${button("preview", "Back to editor", "primary")}</div>`;
  }
  lengths(item) {
    return `<div class="row lengths space">
      <label>Normal (min)<input required type="number" name="minutes" min="1" max="720" value="${item.minutes ?? ""}"></label>
      <label>Short (min)<input required type="number" name="short" min="1" max="720" value="${item.short ?? ""}"></label>
      <label class="priority">Priority<select name="priority">
      <option value="optional">Optional</option><option value="must" ${item.priority === "must" ? "selected" : ""}>Must play</option>
      </select></label></div>`;
  }
  editor() {
    const edit = this.draft;
    const rows = section => edit[section].map((item, i) => {
      const attr = `data-section="${section}" data-index="${i}"`;
      const isActivity = section === "activities";
      const locked = item.id && item.id === this.lockedId;
      const label = isActivity ? "Activity" : "Moment";
      const tool = (op, glyph, title, disabled) => button(op, icon(glyph), "plain",
        `${attr} aria-label="${title} ${label} ${i + 1}" title="${title}" ${disabled ? "disabled" : ""}`);
      return `<div class="editRow" ${attr}><div class="row">
        ${isActivity ? `<span draggable="true" class="handle" ${attr} title="Drag to move">${icon("drag")}</span>` : ""}
        <label>${label} ${i + 1}<input required maxlength="64" name="name" value="${escapeText(item.name)}" ${locked ? "disabled" : ""}></label>
        ${tool("remove", "close", "Remove", locked)}</div>
        ${isActivity ? `<div class="row tools">
          ${tool("up", "arrow-up", "Move up", i === 0)}
          ${tool("down", "arrow-down", "Move down", i === edit.activities.length - 1)}
          ${tool("copy", "content-copy", "Duplicate", edit.activities.length >= 40)}
          ${locked ? "" : button("settings", "Settings", "plain", `${attr} aria-expanded="${this.openRow === i}"`)}
          </div>
          ${locked ? '<p class="hint">Playing · Finish before changing or removing this activity.</p>' :
            `<p class="hint info" ${this.openRow === i ? "hidden" : ""}>${item.minutes || "–"} / ${item.short || "–"} min · ${item.priority === "must" ? "Must play" : "Optional"}</p>
            <div class="options" ${this.openRow === i ? "" : "hidden"}>${this.lengths(item)}
            ${button("reset", "Use party defaults", "plain", attr)}</div>`}` :
          `<label class="space">Local time<input required type="time" name="time" value="${escapeText(item.time)}"></label>`}
        </div>`;
    }).join("");
    return `<form><section><h1>${this.tonight ? "Edit tonight" : edit.id ? "Edit party" : "New party"}</h1>
      ${this.tonight ? `<p class="hint">This run only. The timer and scheduled moments continue.</p>
        <div class="timer"></div>` :
        `<label class="space">Party name<input name="name" maxlength="64" required value="${escapeText(edit.name)}"></label>
        <details class="defaults"><summary>Party defaults</summary>
          <p class="hint">For new custom timers and “Use party defaults”.</p>${this.lengths(edit.defaults)}
          <label class="space">Changeover (min, for planning)<input required type="number" name="gap" min="0" max="60" value="${edit.defaults.gap}"></label>
        </details>`}
      <p class="hint estimate">${this.summary()}</p></section>
      <section><div class="row spread"><h2>Activities</h2>
      ${button("add", "+ Add activity", "", `data-section="activities" ${edit.activities.length >= 40 ? "disabled" : ""}`)}</div>
      <p class="hint">Drag or use the arrows. Times show Normal / Short.</p>
      ${rows("activities")}</section>
      ${this.tonight ? "" : `<section><h2>Scheduled moments</h2>
      <p class="hint">Panel reminders and Home Assistant events, once at the next occurrence. The current minute counts. Times use ${escapeText(this.ha.config.time_zone)}, including after midnight.</p>
      ${rows("moments")}${button("add", "+ Add moment", "space", `data-section="moments" ${edit.moments.length >= 40 ? "disabled" : ""}`)}</section>`}
      <div class="row footer">${button("cancel", "Cancel")}
        ${button("undo", "Undo", "", this.history.length ? "" : "disabled")}
        ${this.tonight ? "" : button("preview", "Preview")}
        ${button("save", this.tonight ? "Apply tonight" : "Save party", "primary")}</div></form>`;
  }
  host(live, previewPlan = null) {
    const plan = previewPlan || this.state.plans[live.plan];
    if (!live.activities) return "<p>Preparing the line-up…</p>";
    const current = live.current;
    const minutes = row => live.pace === "short" ? row.short : row.minutes;
    const labels = { playing: "Playing", must: "Must play", optional: "Optional", skipped: "Skipped", done: "Done" };
    const remaining = live.activities.filter(row => ["optional", "must"].includes(live.status[row.id]));
    const { count, required } = totals(remaining, live.pace, plan.defaults.gap);
    const next = live.moments.find(m => m.status === "pending");
    const last = live.moments.filter(m => m.status === "fired").at(-1);
    const notice = current?.over ? "Time’s up. Keep playing or finish?" :
      current?.warned && current.due ? "Less than five minutes left" : "";
    return `<section class="hero"><div class="eyebrow">${previewPlan ? "Preview" : "Live"} · ${escapeText(plan.name)}</div>
      <h1>${escapeText(current?.name || "Socialising")}</h1>
      ${current ? `<div class="timer"></div>${notice ? `<p class="warning space" role="status">${notice}</p>` : ""}
        <div class="row space">${button("finish", "Finish", "primary grow")}${button("extend", "+10 min")}
        ${button("skip", "Skip")}${current.over ? button("keep", "Keep playing") : ""}</div>` :
        `<p class="hint">Choose an activity when you’re ready.</p>`}
      ${next ? `<p class="space">Next · ${next.time} · ${escapeText(next.name)}</p>` : ""}
      </section>
      ${last ? `<section class="warning" role="status">Latest moment · ${last.time} · ${escapeText(last.name)}</section>` : ""}
      <div class="row spread"><h2>Activities</h2>${this.paceButton(live.pace)}</div>
      <p class="hint space">${count} must-play left · ${required} min planned. Pace applies to the next activity.</p>
      <div class="grid space">${live.activities.map((row, i) => {
        const status = live.status[row.id];
        return button("play", `${escapeText(row.name)}<small>${labels[status]}${status === "playing" ? "" : ` · ${minutes(row)} min`}</small>`,
          `tile ${status}`, `data-id="${row.id}" data-index="${i}" ${status === "playing" ? "disabled" : ""}`);
      }).join("")}</div>
      ${previewPlan ? "" : `<div class="row space">${button("tonight", "Edit tonight")}
        ${live.undo ? button("undo_lineup", "Undo line-up edit") : ""}</div>`}
      <details class="space"><summary>Schedule & priorities</summary>
      ${live.moments.map(m => `<div class="list row"><b>${m.time}</b><span>${escapeText(m.name)}</span>
        <small>${({ pending: "Upcoming", fired: "Called", missed: "Missed" })[m.status]}</small></div>`).join("")}
      ${live.activities.map(row => `<div class="row list"><span>${escapeText(row.name)}</span>
        ${["done","playing"].includes(live.status[row.id]) ? labels[live.status[row.id]] :
          `<select aria-label="Priority for ${escapeText(row.name)}" data-priority="${row.id}">
          ${["must","optional","skipped"].map(v => `<option value="${v}" ${live.status[row.id] === v ? "selected" : ""}>${labels[v]}</option>`).join("")}</select>`}</div>`).join("")}
      <p class="hint space">Changes here apply to this session only.</p>
      ${previewPlan ? "" : `${button("save_as", "Save as new party", "space")}<p role="status" class="saveResult"></p>`}</details>
      ${previewPlan ? "" : button("end", "End party", "danger")}`;
  }
  updateTime() {
    const timer = this.body.querySelector(".timer");
    if (!timer || !this.state?.live?.current) return;
    const due = this.state.live.current.due;
    const left = due - Math.floor(Date.now() / 1000 + this.offset);
    const seconds = Math.abs(left);
    timer.textContent = !due ? "No timer" :
      `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")} ${left < 0 ? "over" : "left"}`;
  }
}

if (!customElements.get("ha-party-panel")) customElements.define("ha-party-panel", PartyPanel);
