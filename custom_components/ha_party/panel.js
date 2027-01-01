// HA Party host panel. No bundler, external assets or client-side storage.
const escapeText = value => String(value).replace(/[&<>"']/g, ch => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[ch]);
const icon = name => `<ha-icon icon="mdi:${name}" aria-hidden="true"></ha-icon>`;
const button = (action, title, style = "", params = "") =>
  `<button type="button" class="${style}" data-action="${action}" ${params}>${title}</button>`;
const activity = (name = "", minutes = 20, short = 10, priority = "optional") =>
  ({ name, minutes, short, priority });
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
    this.body.addEventListener("change", event => {
      const field = event.target;
      if (field.dataset.priority !== undefined && !this.busy) {
        this.send({ op: "priority", index: Number(field.dataset.priority), value: field.value });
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
    this.state = state;
    if (state) this.offset = state.now - Date.now() / 1000;
    if (this.draft && !this.busy && state && this.draftRevision !== state.revision) {
      this.error("The party changed elsewhere. Cancel this edit to see the latest version.");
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
      this.error("");
      if (!this.state || state.revision >= this.state.revision) this.receive(state);
      else this.render();
      if (["save", "start", "end", "play"].includes(command.op)) this.top();
    } catch (err) {
      this.error(err.message || "Connection lost. Check the party before retrying.");
      this.render();
    } finally {
      this.busy = false;
      this.body.inert = false;
    }
  }
  top() { this.shadowRoot.querySelector(".shell").scrollTop = 0; }
  clickAction({ action, id, index, section, template }) {
    const plan = this.state.plans[id];
    const live = this.state.live;
    switch (action) {
      case "edit":
      case "new":
        this.draft = plan ? { ...structuredClone(plan), id } : example(template);
        this.draftRevision = this.state.revision;
        this.top();
        break;
      case "cancel":
        this.draft = null;
        this.top();
        break;
      case "add":
        this.draft[section].push(section === "activities" ? activity() : { name: "", time: "" });
        this.render();
        this.body.querySelector(`[data-section="${section}"][data-index="${this.draft[section].length - 1}"] input`).focus();
        return;
      case "remove":
        this.draft[section].splice(Number(index), 1);
        break;
      case "save":
        if (!this.body.querySelector("form").reportValidity()) return;
        return this.send({ ...this.draft, op: "save" });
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
        const target = this.state.plans[live.plan].activities[index].name;
        if (live.current && !confirm(`Finish ${live.current.name} and start ${target}?`)) return;
        return this.send({ op: "play", index: Number(index) });
      }
      default:
        return this.send({ op: action });
    }
    this.error("");
    this.render();
  }
  updateDraft(field) {
    if (!this.draft || !field.name) return;
    const row = field.closest(".editRow")?.dataset;
    const item = row ? this.draft[row.section][Number(row.index)] : this.draft;
    item[field.name] = field.type === "number" ? field.valueAsNumber : field.value;
  }
  render() {
    const expanded = this.body.querySelector("details")?.open;
    if (!this.state) {
      this.body.textContent = "HA Party is offline.";
      return;
    }
    this.body.innerHTML = this.draft ? this.editor() :
      this.state.live ? this.host(this.state.live) : this.library();
    if (expanded && this.body.querySelector("details")) this.body.querySelector("details").open = true;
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
          ${button("edit", "Edit", "", param)}${button("delete", "Delete", "plain danger", param)}</div></section>`;
      }).join("") || '<p class="hint space">Save a party above to host it as often as you like.</p>'}`;
  }
  editor() {
    const edit = this.draft;
    const rows = section => edit[section].map((item, i) => {
      const attr = `data-section="${section}" data-index="${i}"`;
      const label = section === "activities" ? "Activity" : "Moment";
      return `<div class="editRow" ${attr}><div class="row">
        <label>${label} ${i + 1}<input required maxlength="64" name="name" value="${escapeText(item.name)}"></label>
        ${button("remove", icon("close"), "plain", `${attr} aria-label="Remove ${label} ${i + 1}"`)}</div>
        ${section === "activities" ? `<div class="row space">
          <label>Normal (min)<input required type="number" name="minutes" min="1" max="720" value="${item.minutes || ""}"></label>
          <label>Short (min)<input required type="number" name="short" min="1" max="720" value="${item.short || ""}"></label>
          <label class="priority">Priority<select name="priority">
          <option value="optional">Optional</option><option value="must" ${item.priority === "must" ? "selected" : ""}>Must play</option>
          </select></label></div>` :
          `<label class="space">Local time<input required type="time" name="time" value="${escapeText(item.time)}"></label>`}
        </div>`;
    }).join("");
    return `<form><section><h1>${edit.id ? "Edit party" : "New party"}</h1>
      <label class="space">Party name<input name="name" maxlength="64" required value="${escapeText(edit.name)}"></label></section>
      <section><h2>Activities</h2><p class="hint">Play in any order. You decide when to finish.</p>
      ${rows("activities")}${button("add", "+ Add activity", "space", 'data-section="activities"')}</section>
      <section><h2>Scheduled moments</h2>
      <p class="hint">Panel reminders and Home Assistant events, once at the next occurrence. The current minute counts. Times use ${escapeText(this.ha.config.time_zone)}, including after midnight.</p>
      ${rows("moments")}${button("add", "+ Add moment", "space", 'data-section="moments"')}</section>
      <div class="row footer">${button("cancel", "Cancel")}${button("save", "Save party", "primary grow")}</div></form>`;
  }
  host(live) {
    const plan = this.state.plans[live.plan];
    const current = live.current;
    const minutes = row => live.pace === "short" ? row.short : row.minutes;
    const labels = { playing: "Playing", must: "Must play", optional: "Optional", skipped: "Skipped", done: "Done" };
    const must = plan.activities.filter((_, i) => live.status[i] === "must");
    const next = live.moments.find(m => m.status === "pending");
    const last = live.moments.filter(m => m.status === "fired").at(-1);
    const notice = current?.over ? "Time’s up. Keep playing or finish?" :
      current?.warned && current.due ? "Less than five minutes left" : "";
    return `<section class="hero"><div class="eyebrow">Live · ${escapeText(plan.name)}</div>
      <h1>${escapeText(current?.name || "Socialising")}</h1>
      ${current ? `<div class="timer"></div>${notice ? `<p class="warning space" role="status">${notice}</p>` : ""}
        <div class="row space">${button("finish", "Finish", "primary grow")}${button("extend", "+10 min")}
        ${button("skip", "Skip")}${current.over ? button("keep", "Keep playing") : ""}</div>` :
        `<p class="hint">Choose an activity when you’re ready.</p>`}
      ${next ? `<p class="space">Next · ${next.time} · ${escapeText(next.name)}</p>` : ""}
      </section>
      ${last ? `<section class="warning" role="status">Latest moment · ${last.time} · ${escapeText(last.name)}</section>` : ""}
      <div class="row spread"><h2>Activities</h2>${this.paceButton(live.pace)}</div>
      <p class="hint space">${must.length} must-play left · ${must.reduce((n, row) => n + minutes(row), 0)} min planned. Pace applies to the next activity.</p>
      <div class="grid space">${plan.activities.map((row, i) => {
        const status = live.status[i];
        return button("play", `${escapeText(row.name)}<small>${labels[status]}${status === "playing" ? "" : ` · ${minutes(row)} min`}</small>`,
          `tile ${status}`, `data-index="${i}" ${status === "playing" ? "disabled" : ""}`);
      }).join("")}</div>
      <details class="space"><summary>Schedule & priorities</summary>
      ${live.moments.map(m => `<div class="list row"><b>${m.time}</b><span>${escapeText(m.name)}</span>
        <small>${({ pending: "Upcoming", fired: "Called", missed: "Missed" })[m.status]}</small></div>`).join("")}
      ${plan.activities.map((row, i) => `<div class="row list"><span>${escapeText(row.name)}</span>
        ${["done","playing"].includes(live.status[i]) ? labels[live.status[i]] :
          `<select aria-label="Priority for ${escapeText(row.name)}" data-priority="${i}">
          ${["must","optional","skipped"].map(v => `<option value="${v}" ${live.status[i] === v ? "selected" : ""}>${labels[v]}</option>`).join("")}</select>`}</div>`).join("")}
      <p class="hint space">Changes here apply to this session only.</p></details>
      ${button("end", "End party", "danger")}`;
  }
  updateTime() {
    const timer = this.body.querySelector(".timer");
    if (!timer) return;
    const due = this.state.live.current.due;
    const left = due - Math.floor(Date.now() / 1000 + this.offset);
    const seconds = Math.abs(left);
    timer.textContent = !due ? "No timer" :
      `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")} ${left < 0 ? "over" : "left"}`;
  }
}

if (!customElements.get("ha-party-panel")) customElements.define("ha-party-panel", PartyPanel);
