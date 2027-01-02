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
        { name: "Happy New Year!", time: "00:00", trigger:"clock", auto:true,
          remind:5, display:10, message:"Happy New Year!", duration:30 },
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
  #music-live summary,#music summary { overflow-wrap:anywhere; }
  #music label.row { flex-direction:row; flex-wrap:nowrap; }
  #music input[type=checkbox] { width:22px; min-width:22px; min-height:22px; }
  #music-live input[type=range] { width:100%; padding:0; }
  .sound-levels { display:grid; grid-template-columns:repeat(auto-fit,minmax(78px,1fr)); gap:8px; }
  .sound-levels input { width:100%; }
  dialog { border:0; border-radius:18px; color:inherit; background:var(--card);
    width:min(360px,90%); text-align:center; }
  dialog::backdrop { background:#141427; }
  dialog img { width:100%; image-rendering:pixelated; }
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
  button,select,input,textarea { border:1px solid var(--border); border-radius:12px; color:inherit;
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
  textarea { resize:vertical; width:100%; font-size:16px; }
  .guest { padding:10px; margin:8px 0; }
  .guest summary, .roster, .decision { overflow-wrap:anywhere; }
  .guest label { margin-top:8px; }
  .guest input[type=checkbox] { width:22px; min-height:22px; }
  .guest .consent { flex-direction:row; align-items:center; }
  .studio summary,.studio label,.studio small { overflow-wrap:anywhere; }
  .studio label { margin-top:8px; }
  .studio details { margin:10px 0; padding:10px; }
  .studio .take { border-left:3px solid var(--border); padding-left:10px; }
  .studio .published { border-color:var(--accent); }
  .studio .cue summary { font-size:15px; }
  .radio button { padding:8px; }
  .radio details { margin:8px 0 0; padding:8px; }
  .decision { border-left:4px solid var(--accent); scroll-margin-top:10px; }
  .editRow { padding:14px 0; border-bottom:1px solid var(--border); }
  .tools button { padding:6px; min-width:40px; }
  .tools { gap:4px; }
  .handle { cursor:grab; padding:8px 2px; }
  .drop { outline:2px dashed var(--accent); }
  .picker button { width:100%; margin-top:7px; text-align:left; }
  .picker small { display:block; font-weight:400; }
  .estimate { padding-top:8px; }
  .game-clock { font-variant-numeric:tabular-nums; font-weight:650; margin:10px 0; }
  .game-answer { border-left:4px solid var(--accent); padding-left:12px; }
  .scores .list { display:flex; align-items:center; flex-wrap:wrap; gap:6px; }
  .scores .list span { flex:1 1 100px; }
  .game-options { margin-top:12px; }
  .game-options label,.packs label { margin-top:8px; }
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
    this.dj = new DJ(this);
    this.music = new MusicPanel(this);
    this.games = new GamePanel(this);
    this.rooms = new RoomPanel(this);
    this.menu = this.shadowRoot.querySelector("ha-menu-button");
    this.body.addEventListener("click", event => {
      const target = event.target.closest("button[data-action]");
      if (target?.dataset.action.startsWith("room_")) {
        if (!this.busy) this.rooms.action(target.dataset);
        return;
      }
      if (target?.dataset.action.startsWith("game_")) {
        if (!this.busy) this.games.action(target.dataset);
        return;
      }
      if (target?.dataset.action.startsWith("music_")) {
        if (!this.busy) this.music.action(target.dataset);
        return;
      }
      if (target?.dataset.action.startsWith("dj_")) {
        if (!this.busy) this.dj.action(target.dataset);
        return;
      }
      if (target && !this.busy) this.clickAction(target.dataset);
    });
    this.body.addEventListener("input", event => this.updateDraft(event.target));
    this.body.addEventListener("invalid", event => {
      for (let node = event.target; node; node = node.parentElement) {
        if (node.tagName === "DETAILS") node.open = true;
      }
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
      if (field.dataset.level) {
        this.music.action({ action: "music_level", id: field.dataset.level, level: Number(field.value) });
      }
      if (field.dataset.dj) this.dj.changed(field);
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
    this.onNavigate = () => { if (this.state && !this.draft) this.render(); };
    window.addEventListener("location-changed", this.onNavigate);
  }
  disconnectedCallback() {
    window.removeEventListener("location-changed", this.onNavigate);
    clearInterval(this.clock);
    this.disconnect();
  }
  disconnect() {
    this.connection?.removeEventListener?.("disconnected", this.onLost);
    this.dj.reset();
    this.session = null;
    this.connection = null;
    this.unsubscribe?.().catch(() => {});
    this.unsubscribe = null;
    this.link = null;
    this.error("");
    this.resetPrivate();
    this.state = null;
    this.body.textContent = "Connecting…";
  }
  resetPrivate() {
    this.music.reset();
    this.games.reset();
    this.rooms.reset();
    this.draft = this.tonight = this.directory = this.editing = null;
    this.history = [];
    this.names = this.group = "";
    this.preview = this.picking = false;
  }
  async connect() {
    this.disconnect();
    const session = this.session = Symbol();
    this.connection = this.ha.connection;
    this.onLost = () => { this.dj.reset(); this.receive(null); };
    this.connection.addEventListener?.("disconnected", this.onLost);
    try {
      const release = await this.connection.subscribeMessage(state => {
        if (this.session !== session) return;
        this.receive(state);
      }, { type: "ha_party/subscribe" });
      if (this.session === session) this.unsubscribe = release;
      else await release();
    } catch {
      if (this.session === session) {
        this.body.textContent = "";
        this.error("HA Party requires a host invitation or administrator access.");
      }
    }
  }
  receive(state) {
    const before = this.state?.live;
    const previousRevision = this.state?.revision;
    if (!state || state.admin === false) this.resetPrivate();
    if (before?.session !== state?.live?.session) {
      this.directory = null;
      this.music.reset();
      this.rooms.reset();
    }
    this.state = state;
    this.games.receive(state);
    if (state) this.offset = state.now - Date.now() / 1000;
    this.dj.receive(before, state);
    if (state?.admin && before?.music && state.live?.music &&
        previousRevision === state.revision && before.session === state.live.session && !this.busy &&
        JSON.stringify(this.rooms.lastEffects) === JSON.stringify(state.effects)) {
      if (!this.draft) this.music.refresh();
      return;
    }
    this.rooms.lastEffects = state?.effects;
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
    const connection = this.session;
    this.body.inert = true;
    try {
      const state = await this.ha.callWS({ type: "ha_party/command", command: { ...command, revision } });
      if (connection !== this.session || !this.state || !state) return;
      this.draft = null;
      this.history = [];
      this.names = this.group = "";
      this.tonight = null;
      this.preview = false;
      this.error("");
      if (!this.state || state.revision >= this.state.revision) this.receive(state);
      else this.render();
      if (["save", "start", "end", "play", "edit_tonight", "undo_lineup"].includes(command.op)) this.top();
      if (command.op === "save_as" && this.body.querySelector(".saveResult")) {
        this.body.querySelector(".saveResult").textContent = `Saved as “${command.name.trim()}”.`;
      }
      if (["test_host", "set_host"].includes(command.op)) {
        const result = this.body.querySelector(".hostResult");
        if (result) result.textContent = command.op === "test_host" ? "Test sent." : "Host list updated.";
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
    const row = source ? { ...structuredClone(source), name: uniqueName(source.name, rows) } :
      activity("", minutes, short, priority);
    delete row.id;
    row.ref = `new-${++this.rooms.serial}`;
    rows.splice(at, 0, row);
    this.picking = false;
    this.openRow = at;
    this.render();
    this.focusRow("activities", at);
  }
  async openHosts() {
    const session = this.session;
    try {
      const users = await this.ha.callWS({ type: "ha_party/directory" });
      if (this.session !== session || !this.state?.admin || this.draft) return;
      this.directory = users;
      this.render();
      this.body.querySelector(".hosts")?.scrollIntoView({ block: "start" });
    } catch {
      this.error("Unable to list host accounts.");
    }
  }
  clickAction({ action, id, index, section, template, choice }) {
    const plan = this.state.plans[id];
    const live = this.state.live;
    const i = Number(index);
    switch (action) {
      case "hosts":
        if (!this.directory) return this.openHosts();
        this.directory = null;
        break;
      case "set_host": {
        const row = this.body.querySelector(`[data-host="${i}"]`);
        return this.send({ op: action, user: id, mode: row.querySelector(".mode").value,
          target: row.querySelector(".target").value });
      }
      case "remove_host":
        return this.send({ op: "set_host", user: id, mode: "remove" });
      case "test_host":
        return this.send({ op: action, user: id });
      case "add_guests": {
        const names = this.names.split(/[\n,]+/).map(s => s.trim()).filter(Boolean);
        if (!names.length || this.draft.guests.length + names.length > 200) {
          return this.error("Enter names for up to 200 guests.");
        }
        this.remember();
        this.draft.guests.push(...names.map(name => ({ name, group: this.group.trim() })));
        this.names = this.group = "";
        break;
      }
      case "walk_in": {
        const name = prompt("Name for tonight’s guest (generic welcome)");
        if (name?.trim()) return this.send({ op: action, session: live.session, name });
        return;
      }
      case "check_in":
      case "leave":
      case "cancel_welcome":
        return this.send({ op: action, ids: id.split(","), session: live.session });
      case "undo_guest":
        return this.send({ op: action, session: live.session });
      case "answer": {
        const decision = live.prompts.find(p => p.id === id);
        if (!decision) return this.error("Already handled.");
        return this.send({ op: action, prompt: id, choice, session: decision.session,
          activity: decision.activity });
      }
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
        this.draft.guests ??= [];
        this.draft.music ??= { mode: "off" };
        this.draft.activities.forEach(a => a.ref = a.id || `new-${++this.rooms.serial}`);
        this.music.reset();
        this.names = this.group = "";
        this.directory = null;
        if (action === "edit") this.draft.id = id;
        if (action === "duplicate") {
          this.draft.copy_from = id;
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
        this.resetPrivate();
        this.top();
        break;
      case "undo":
        this.draft = this.history.pop();
        this.openRow = null;
        break;
      case "preview":
        if (!this.preview && !this.body.querySelector("form").reportValidity()) return;
        if (!this.preview) return this.rooms.checkDraft();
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
        this.draft.moments.push({ name: "", time: "", trigger:"tap", duration:30 });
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
        if (this.names.trim()) return this.error("Tap Add guests or clear the names before saving.");
        if (this.tonight) return this.send({
          op: "edit_tonight", session: this.tonight, activities: this.draft.activities,
        });
        if (this.draft.id && !confirm(`Update saved plan “${this.draft.name}”?\n${this.draft.activities.length} activities · ${this.draft.moments.length} moments\n${this.summary()}`)) return;
        return this.send({ ...this.draft, op: "save", moments:this.rooms.moments() });
      case "undo_lineup":
        return this.send({ op: action, session: live.session });
      case "save_as": {
        const name = prompt("Name for a new saved party", uniqueName(
          this.state.plans[live.plan].name, Object.values(this.state.plans)));
        if (name) return this.send({ op: action, session: live.session, name });
        return;
      }
      case "delete":
        if (confirm(`Delete the saved party “${plan.name}” and all its recordings?`)) this.send({ op: "delete", id });
        return;
      case "start":
        return this.rooms.start(id, plan);
      case "pace":
        if (live) return this.send({ op: "pace" });
        this.pace = this.pace === "short" ? "normal" : "short";
        break;
      case "end":
        if (confirm(`End this party and cancel remaining timers?\n${this.music.ending(this.state.plans[live.plan])}`)) {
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
    if (field.dataset.fx) return this.rooms.edit(field);
    if (field.dataset.game) return this.games.edit(field);
    if (field.dataset.music) return this.music.edit(field);
    if (field.dataset.level || field.dataset.joinLevel) {
      if (field.dataset.joinLevel) this.music.joinLevels[field.dataset.joinLevel] = Number(field.value);
      field.closest("label").querySelector("output").textContent = `${field.value}%`;
      return;
    }
    if (field.id === "names" || field.id === "group") {
      this[field.id] = field.value;
      return;
    }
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
    item[field.name] = field.type === "number" ? field.valueAsNumber :
      field.type === "checkbox" ? field.checked : field.value;
    if (row?.section === "guests") {
      field.closest(".editRow").querySelector("summary").textContent = this.guestLabel(item);
    }
    this.body.querySelector(".estimate").textContent = this.summary();
    if (["short", "minutes"].includes(field.name)) {
      this.validateDurations(field.closest(".lengths"));
    }
  }
  render() {
    const expanded = [...this.body.querySelectorAll("details[open][id]")].map(d => d.id);
    if (!this.state) {
      this.body.textContent = "HA Party is offline or host access has ended.";
      return;
    }
    const live = this.state.live;
    const cohost = this.state.admin === false;
    this.body.innerHTML = this.rooms.draft ? this.rooms.editor() : this.dj.sheet ? this.dj.studio() : this.draft ? this.picking ? this.picker() :
      this.preview ? this.previewPlan() : this.editor() :
      (live ? this.host(live) : cohost ? "<section>Waiting for the party to start.</section>" : this.library()) +
      (cohost ? "" : this.hostSettings());
    for (const id of expanded) {
      const details = this.shadowRoot.getElementById(id);
      if (details) details.open = true;
    }
    const key = new URL(location.href).searchParams.get("decision");
    if (key && this.link !== key && !this.draft) {
      this.link = key;
      const card = this.shadowRoot.getElementById(`decision-${key}`);
      if (card) {
        card.focus();
        card.scrollIntoView({ block: "center" });
      } else this.error("Already handled or expired.");
    }
    this.body.querySelectorAll(".lengths").forEach(row => this.validateDurations(row));
    this.games.capacity();
    this.body.querySelector("form")?.addEventListener("submit", e => {
      e.preventDefault();
      if (this.rooms.draft) this.rooms.action({action:"room_save"});
      else this.clickAction({ action: "save" });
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
          <p class="hint">${plan.activities.length} activities · ${plan.moments.length} moments · ${plan.guests?.length || 0} guests</p>
          <p class="hint">${escapeText(this.music.summary(plan))}</p>
          <div class="row space">${button("start", "Start party", "primary grow", param)}
          ${button("edit", "Edit", "", param)}${button("duplicate", "Duplicate", "", param)}
          ${button("dj_open", `${icon("microphone")} DJ studio`, "", param)}
          ${button("delete", "Delete", "plain danger", param)}</div></section>`;
      }).join("") || '<p class="hint space">Save a party above to host it as often as you like.</p>'}
      ${this.rooms.standby()}${this.games.library()}`;
  }
  hostSettings() {
    if (!this.directory) return button("hosts", "Co-hosts & notifications", "plain space");
    const hosts = this.state.hosts || {};
    const users = [...this.directory];
    for (const id of Object.keys(hosts)) {
      if (!users.some(u => u.id === id)) users.push({ id, name: "Unavailable account", targets: {} });
    }
    return `<section class="hosts space"><div class="row spread"><h2>Adult hosts</h2>
      ${button("hosts", "Close")}</div>
      <p class="hint">Invite trusted adults only. Access covers attendance and shared decisions for every live party. Add yourself for phone alerts.</p>
      <p class="hostResult" role="status"></p>
      ${users.map(({ id, name, targets }, i) => {
        const saved = hosts[id];
        const attr = `data-id="${escapeText(id)}" data-index="${i}"`;
        return `<div class="list" data-host="${i}"><b>${escapeText(name)}</b> · ${saved ? "Host" : "Not invited"}
          <label class="space">Notify<select class="mode">${[["panel","Panel only"],
            ["important","Important decisions"],["all","All prompts"]].map(([mode, label]) =>
              `<option value="${mode}" ${saved?.mode === mode ? "selected" : ""}>${label}</option>`).join("")}</select></label>
          <label class="space">Companion App<select class="target"><option value="">Choose phone</option>
          ${Object.entries(targets).map(([value, label]) => `<option value="${escapeText(value)}"
            ${saved?.target === value ? "selected" : ""}>${escapeText(label)}</option>`).join("")}</select></label>
          ${saved?.target && !targets[saved.target] ? "<p class='warning'>Phone unavailable. Choose again.</p>" : ""}
          <div class="row space">${button("set_host", saved ? "Save host" : "Invite host", "", attr)}
          ${saved?.target ? button("test_host", "Test saved phone", "", attr) : ""}
          ${saved ? button("remove_host", "Remove", "danger plain", attr) : ""}</div></div>`;
      }).join("")}</section>`;
  }
  guestLabel(guest) {
    return `${guest.name}${guest.group ? ` · ${guest.group}` : ""} · ${guest.on_air ? "Personal" : "Generic"}`;
  }
  guestEditor() {
    const sources = Object.keys(this.ha.states || {}).filter(id =>
      /^(person|device_tracker|binary_sensor)\./.test(id));
    return `<details id="guests"><summary>Guests · ${this.draft.guests.length} (optional)</summary>
      <label class="space">One name per line or comma-separated<textarea id="names" rows="3">${escapeText(this.names)}</textarea></label>
      <label>Group (optional)<input id="group" maxlength="64" value="${escapeText(this.group)}"></label>
      ${button("add_guests", "Add guests", "space")}
      <p class="hint space">Tap a guest to personalise. Names, pronunciation and welcome lines are shared in welcome events only with permission. Presence only suggests arrivals.</p>
      <datalist id="sources">${sources.map(id => `<option value="${escapeText(id)}"></option>`).join("")}</datalist>
      ${this.draft.guests.map((g, i) => {
        const attr = `data-section="guests" data-index="${i}"`;
        const input = (field, label, limit, extra = "") => `<label>${label}<input name="${field}"
          maxlength="${limit}" ${extra} value="${escapeText(g[field] || "")}"></label>`;
        return `<details class="guest editRow" ${attr}><summary>${escapeText(this.guestLabel(g))}</summary>
          ${input("name", "Name", 64, "required")}${input("group", "Group", 64)}
          ${input("note", "Private note · admins only", 500)}
          ${input("source", "Presence entity · blank for manual", 255, 'list="sources"')}
          <label class="consent"><input type="checkbox" name="on_air" ${g.on_air ? "checked" : ""}>Permission to use name on air</label>
          ${input("pronunciation", "Pronunciation", 100)}${input("line", "Welcome line", 240)}
          ${button("remove", "Remove guest", "plain danger", attr)}</details>`;
      }).join("")}</details>`;
  }
  roster(live) {
    const guests = Object.entries(live.guests || {});
    const notes = new Map((this.state.plans[live.plan]?.guests || []).map(g => [g.id, g.note]));
    const groups = new Map();
    for (const [key, guest] of guests) {
      if (guest.group && guest.status === "expected") {
        if (!groups.has(guest.group)) groups.set(guest.group, []);
        groups.get(guest.group).push(key);
      }
    }
    const count = status => guests.filter(([, g]) => g.status === status).length;
    const queued = live.queued || [];
    return `<details class="roster space" id="attendance"><summary>Here ${count("here")} · Expected ${count("expected")}</summary>
      <div class="row space">${button("walk_in", "+ Walk-in", "primary")}
      ${live.undo_guest ? button("undo_guest", "Undo attendance") : ""}</div>
      <div class="row space">${[...groups].map(([label, ids]) => button("check_in",
        `Check in ${escapeText(label)} (${ids.length})`, "", `data-id="${ids.join(",")}"`)).join("")}</div>
      ${guests.map(([id, g]) => `<div class="row list"><span>${escapeText(g.name)}
        <small>${escapeText(g.group)} · ${g.status}</small>
        ${this.state.admin && notes.get(id) ? `<details class="guest"><summary>Private note</summary>${escapeText(notes.get(id))}</details>` : ""}</span>
        ${button(g.status === "here" ? "leave" : "check_in", g.status === "here" ? "Left" :
          g.status === "left" ? "Back" : "Check in", "", `data-id="${id}"`)}</div>`).join("")}</details>
      ${queued.length ? `<section><h2>Welcome after this activity</h2>
      ${queued.map(id => `<div class="row list"><span>${escapeText(live.guests[id].name)}</span>
        ${button("cancel_welcome", "Cancel welcome", "", `data-id="${id}"`)}</div>`).join("")}</section>` : ""}`;
  }
  decisions(live) {
    return (live.prompts || []).filter(p => !p.cue).map(p => {
      const who = p.ids.map(id => live.guests[id].name).join(" & ");
      const title = who ? `${who} · ${p.kind === "suggestion" ? "Here?" : "Checked in"}` :
        p.kind === "warning" ? "Five minutes left" : "Time’s up";
      return `<section class="decision" tabindex="-1" id="decision-${p.id}"><h2>${escapeText(title)}</h2>
        <div class="row space">${Object.entries(p.choices).map(([value, label]) =>
          button("answer", escapeText(label), "", `data-id="${p.id}" data-choice="${value}"`)).join("")}</div></section>`;
    }).join("");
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
    const moments = plan.moments.filter(m => m.time && (!m.trigger || m.trigger === "clock")).map(m => ({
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
      ${this.rooms.preview(plan)}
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
            ${this.games.settings(item)}
            ${this.rooms.activity(item)}
            ${edit.music?.mode !== "off" && item.game?.kind !== "music" ? `<label class="space">Sound<select name="sound">
              ${this.music.options({keep:"Keep music",speak:"Speak over music",pause:"Pause for activity"}, item.sound || "keep")}
            </select></label>` : ""}
            ${button("reset", "Use party defaults", "plain", attr)}</div>`}` :
          this.rooms.moment(item)}
        </div>`;
    }).join("");
    return `<form><section><h1>${this.tonight ? "Edit tonight" : edit.id ? "Edit party" : "New party"}</h1>
      ${this.tonight ? `<p class="hint">This run only. The timer and scheduled moments continue.</p>
        <div class="timer"></div>` :
        `<label class="space">Party name<input name="name" maxlength="64" required value="${escapeText(edit.name)}"></label>
        ${this.rooms.look(edit.look,"Party look")}
        <details id="defaults" class="defaults"><summary>Party defaults</summary>
          <p class="hint">For new custom timers and “Use party defaults”.</p>${this.lengths(edit.defaults)}
          <label class="space">Changeover (min, for planning)<input required type="number" name="gap" min="0" max="60" value="${edit.defaults.gap}"></label>
        </details>`}
      <p class="hint estimate">${this.summary()}</p></section>
      ${this.tonight ? "" : this.music.editor()}
      <section><div class="row spread"><h2>Activities</h2>
      ${button("add", "+ Add activity", "", `data-section="activities" ${edit.activities.length >= 40 ? "disabled" : ""}`)}</div>
      <p class="hint">Drag or use the arrows. Times show Normal / Short.</p>
      ${rows("activities")}</section>
      ${this.tonight ? "" : `${this.guestEditor()}<section><h2>Special moments</h2>
      <p class="hint">Run once. Clock times use ${escapeText(this.ha.config.time_zone)}. Check the actual date at Start.</p>
      <div class="row space">${["Cake","Toast","Countdown"].map(name =>
        button("room_recipe",`+ ${name}`,"",`data-id="${name}"`)).join("")}</div>
      ${rows("moments")}${button("add", "+ Add moment", "space", `data-section="moments" ${edit.moments.length >= 40 ? "disabled" : ""}`)}</section>`}
      <div class="row footer">${button("cancel", "Cancel")}
        ${button("undo", "Undo", "", this.history.length ? "" : "disabled")}
        ${this.tonight ? "" : button("preview", "Preview")}
        ${button("save", this.tonight ? "Apply tonight" : "Save party", "primary")}</div></form>`;
  }
  host(live, previewPlan = null) {
    if (this.state.admin === false) {
      return `<section class="hero"><div class="eyebrow">Co-host · ${escapeText(live.name)}</div>
        <h1>${escapeText(live.current?.name || "Socialising")}</h1>
        ${live.current ? '<div class="timer"></div>' : ""}</section>
        ${live.hint ? `<p class="warning">${escapeText(live.hint)}</p>` : ""}
        ${this.rooms.live(live)}${this.games.live(live)}${this.decisions(live)}${this.roster(live)}`;
    }
    const plan = previewPlan || this.state.plans[live.plan];
    if (!live.activities) return "<p>Preparing the line-up…</p>";
    const current = live.current;
    const timerPrompt = live.prompts?.some(p => !p.ids.length && !p.cue);
    const minutes = row => live.pace === "short" ? row.short : row.minutes;
    const labels = { playing: "Playing", must: "Must play", optional: "Optional", skipped: "Skipped", done: "Done" };
    const remaining = live.activities.filter(row => ["optional", "must"].includes(live.status[row.id]));
    const { count, required } = totals(remaining, live.pace, plan.defaults.gap);
    const next = live.moments.find(m => !m.trigger && m.status === "pending");
    const last = live.moments.filter(m => !m.trigger && m.status === "fired").at(-1);
    const notice = current?.over ? "Time’s up. Keep playing or finish?" :
      current?.warned && current.due ? "Less than five minutes left" : "";
    return `<section class="hero"><div class="eyebrow">${previewPlan ? "Preview" : "Live"} · ${escapeText(plan.name)}</div>
      <h1>${escapeText(current?.name || "Socialising")}</h1>
      ${current ? `<div class="timer"></div>${notice && !timerPrompt ? `<p class="warning space" role="status">${notice}</p>` : ""}
        <div class="row space">${timerPrompt ? "" : button("finish", "Finish", "primary grow") + button("extend", "+10 min")}
        ${button("skip", "Skip")}${current.over && !timerPrompt ? button("keep", "Keep playing") : ""}</div>` :
        `<p class="hint">Choose an activity when you’re ready.</p>`}
      ${next ? `<p class="space">Next · ${next.time} · ${escapeText(next.name)}</p>` : ""}
      </section>
      ${live.hint ? `<p class="warning">${escapeText(live.hint)}</p>` : ""}
      ${previewPlan ? "" : this.rooms.live(live)}
      ${this.decisions(live)}
      ${previewPlan ? "" : this.games.live(live)}
      ${live.music && !previewPlan ? this.music.live(live.music) : ""}
      ${live.radio ? this.dj.controls(live) : ""}
      ${last ? `<section class="warning" role="status">Latest moment · ${last.time} · ${escapeText(last.name)}</section>` : ""}
      <div class="row spread"><h2>Activities</h2>${this.paceButton(live.pace)}</div>
      <p class="hint space">${count} must-play left · ${required} min planned. Pace applies to the next activity.</p>
      <div class="grid space">${live.activities.map((row, i) => {
        const status = live.status[row.id];
        return button("play", `${escapeText(row.name)}<small>${labels[status]}${status === "playing" ? "" : ` · ${minutes(row)} min`}</small>`,
          `tile ${status}`, `data-id="${row.id}" data-index="${i}" ${status === "playing" ? "disabled" : ""}`);
      }).join("")}</div>
      ${previewPlan ? "" : this.roster(live)}
      ${previewPlan ? "" : `<div class="row space">${button("tonight", "Edit tonight")}
        ${live.undo ? button("undo_lineup", "Undo line-up edit") : ""}</div>`}
      <details id="priorities" class="space"><summary>Schedule & priorities</summary>
      ${live.moments.filter(m => !m.trigger).map(m => `<div class="list row"><b>${m.time}</b><span>${escapeText(m.name)}</span>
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
    this.rooms.clock();
    this.games.clock();
    const timer = this.body.querySelector(".timer");
    if (!timer || !this.state?.live?.current) return;
    const due = this.state.live.current.due;
    const left = due - Math.floor(Date.now() / 1000 + this.offset);
    const seconds = Math.abs(left);
    timer.textContent = !due ? "No timer" :
      `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")} ${left < 0 ? "over" : "left"}`;
  }
}

// Studio data is fetched only on demand. No audio or scripts in live snapshots.
class DJ {
  constructor(panel) {
    this.panel = panel;
    this.reset();
  }
  reset() {
    this.stopAudio();
    this.epoch = Symbol();
    this.sheet = this.plan = this.info = this.review = this.claim = null;
    this.output = this.working = this.paused = this.dirty = false;
    this.message = "";
  }
  receive(before, state) {
    const live = state?.live;
    if (!state?.admin || before?.session !== live?.session) this.reset();
    if (!state?.admin) return;
    if (this.sheet && !this.working && state.revision !== this.revision) {
      this.panel.error("Another host changed this party. Reopen the studio to review it.");
    }
    if (this.item && live?.radio?.speaking !== this.item) this.stopAudio();
    if (live?.radio?.mode === "quiet" || live?.radio?.quiet) this.stopAudio();
    this.pump();
  }
  stopAudio() {
    clearTimeout(this.cutoff);
    if (this.player) {
      this.player.onended = this.player.onerror = null;
      this.player.pause();
      URL.revokeObjectURL(this.player.src);
      this.player.removeAttribute("src");
    }
    this.player = this.item = null;
  }
  play(clip, item = null, after = null, seconds = 50) {
    this.stopAudio();
    const bytes = Uint8Array.from(atob(clip.data), c => c.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: clip.mime }));
    const player = this.player = new Audio(url);
    this.item = item;
    const finish = failed => {
      if (this.player !== player) return;
      this.stopAudio();
      if (failed) this.panel.error("Playback failed or timed out. Check browser audio permissions.");
      if (item) this.live("dj_done", { item, failed });
      else {
        if (!failed) after?.();
        this.pump();
      }
    };
    this.cutoff = setTimeout(() => finish(true), seconds * 1000);
    player.onended = () => finish(false);
    player.onerror = () => finish(true);
    player.play().catch(() => finish(true));
  }
  async live(op, data = {}) {
    const p = this.panel, state = p.state, epoch = this.epoch;
    if (!state?.live?.radio) return;
    try {
      const result = await p.ha.callWS({ type: "ha_party/command", command: {
        op, revision: state.revision, session: state.live.session, ...data,
      } });
      if (this.epoch !== epoch || !p.state?.admin) return;
      const { clip, ...snapshot } = result;
      if (snapshot.revision >= p.state.revision) p.receive(snapshot);
      return clip;
    } catch (err) {
      if (epoch === this.epoch) p.error(err.message || "Check the live DJ controls.");
    }
  }
  async pump() {
    const p = this.panel, radio = p.state?.live?.radio;
    if (!this.output || this.player || this.claim || radio?.rooms || !radio?.ready || !radio.next) return;
    const item = this.claim = radio.next.id;
    const start = performance.now();
    const clip = await this.live("dj_claim", { item });
    if (this.claim !== item) return;
    this.claim = null;
    if (!clip || p.state?.live?.radio?.speaking !== item) return;
    const remaining = 50 - (performance.now() - start) / 1000;
    if (!this.output || remaining <= 0) return this.live("dj_done", { item, failed: true });
    this.play(clip, item, null, remaining);
  }
  controls(live) {
    const r = live.radio;
    const modes = [["on", "On air"], ["essentials", "Essentials"], ["quiet", "Quiet"]];
    const disabled = r.quiet || r.mode === "quiet" ? "disabled" : "";
    return `<section class="radio">
      <div class="row">${modes.filter(([key]) => r.links || key !== "on").map(([key, name]) =>
        button("dj_mode", name, r.mode === key ? "primary" : "",
          `data-choice="${key}" aria-pressed="${r.mode === key}"`)).join("")}</div>
      <details id="dj-controls" ${!r.rooms && !this.output && r.next ? "open" : ""}>
      <summary>${escapeText(r.show)} · ${r.quiet ? "Quiet activity" : r.speaking ? "Speaking" :
        r.rooms ? "Party speakers" : this.output ? "Listening here" : "Output off here"}</summary>
      ${r.rooms ? `<p class="hint space">Music Assistant · Stop revokes the clip. Buffered speech may finish.</p>` :
        `<p class="hint space">Keep one administrator panel open for sound. Playback uses this device.</p>
        ${button("dj_output", this.output ? "Disable here" : "Listen here", "space")}`}
      ${r.next ? `<p class="space">Next · ${escapeText(r.next.label)} ${r.ready ? "" : "· Waiting for a gap"}</p>` : ""}
      <div class="row space">${button("dj_next", "Play next", "", disabled)}
      ${button("dj_skip", "Skip link", "", r.next ? "" : "disabled")}
      ${button("dj_stop", "Stop speaking", "danger")}
      ${live.current ? button("dj_tie", "Confirm tie", "", disabled) : ""}
      ${button("dj_close", "Sign off", "", disabled)}
      ${button("dj_say", "Say something", "", this.working || r.speaking ? "disabled" : disabled)}</div>
      </details>${r.notice ? `<p class="warning space">${escapeText(r.notice)}</p>` : ""}</section>`;
  }
  async call(op, params = {}) {
    const p = this.panel, live = p.state.live, epoch = this.epoch;
    const result = await p.ha.callWS({ type: "ha_party/studio", command: {
      op, plan: live?.plan || this.plan, session: live?.session,
      revision: this.sheet ? this.revision : p.state.revision, ...params,
    } });
    if (epoch !== this.epoch) throw Error("Session ended.");
    if (result.sheet) {
      this.sheet = result.sheet;
      this.revision = result.revision;
      this.review = null;
      this.dirty = false;
    }
    return result;
  }
  async options() {
    this.info = null;
    if (this.sheet.profile.engine) {
      const { engine, language } = this.sheet.profile;
      this.info = await this.call("provider", { profile: { engine, language } });
    }
  }
  changed(field) {
    if (!this.sheet || this.working) return;
    const key = field.dataset.dj, c = this.sheet.profile;
    if (key === "quiet") {
      c.quiet = [...this.panel.body.querySelectorAll("[data-dj=quiet]:checked")].map(el => el.value);
    } else c[key] = field.value;
    this.dirty = true;
    this.review = null;
    if (key === "engine" || key === "language") {
      c.voice = "";
      if (key === "engine") c.language = "";
      this.action({ action: "dj_options" });
    } else if (key === "mode") this.panel.render();
  }
  async audition(text) {
    const live = this.panel.state.live;
    const params = live ? { text } : { profile: this.sheet.profile };
    const reviewed = await this.call("quote", params);
    if (!confirm(`Generate one private preview? Provider charges may apply.\n${this.describe(reviewed)}\n\n${reviewed.text}`)) return;
    const clip = await this.call("audition", { ...params, reviewed });
    if (live && (this.claim || this.panel.state.live.radio.speaking ||
        this.panel.state.live.radio.quiet || this.panel.state.live.radio.mode === "quiet")) {
      throw Error("Another cue started. Wait for a gap.");
    }
    this.play(clip, null, live ? () => {
      if (confirm(`Send this preview to the on-air output now?\n${reviewed.text}`)) {
        this.live("dj_say", { preview: clip.preview });
      }
    } : null);
  }
  describe(spec) {
    return `${spec.engine} · ${spec.language} · ${spec.options.voice || "Default voice"}\n` +
      (spec.options.style ? `Direction only: ${spec.options.style}` : "No performance directions sent.");
  }
  async batch() {
    const entries = Object.entries(this.review);
    this.paused = false;
    this.stopAudio();
    for (const [i, [cue, reviewed]] of entries.entries()) {
      if (this.paused) break;
      this.message = `Recording ${i + 1} of ${entries.length} · ${this.sheet.cards[cue].label}`;
      this.panel.render();
      await this.call("record", { cue, reviewed });
    }
    this.message = this.paused ? "Paused. Use Prepare missing to resume." : "Ready for review.";
  }
  async action({ action, id, choice }) {
    const p = this.panel, epoch = this.epoch, live = p.state.live;
    if (action === "dj_pause") { this.paused = true; return; }
    if (live && action !== "dj_say") {
      if (action === "dj_output") {
        this.output = !this.output;
        if (!this.output && this.item) this.live("dj_stop");
        if (!this.output) this.stopAudio();
        p.render();
        return this.pump();
      }
      if (action === "dj_stop" || choice === "quiet") this.stopAudio();
      return this.live(action, { mode: choice, item: live.radio.next?.id });
    }
    if (this.working) return;
    this.working = true;
    this.message = "";
    p.error("");
    try {
      if (action === "dj_say") {
        if (!this.output && !live.radio.rooms) throw Error("Choose Listen here before previewing an on-air message.");
        const line = prompt("Private preview first. What should the presenter say?");
        if (line?.trim()) await this.audition(line);
        return;
      }
      if (action === "dj_exit") {
        if (!this.dirty || confirm("Leave without saving presenter settings?")) {
          this.reset();
          p.render();
          p.top();
        }
        return;
      }
      if (action === "dj_open") {
        this.plan = id;
        p.directory = null;
        await this.call("open");
        p.top();
        await this.options();
        return;
      }
      if (action === "dj_options") return await this.options();
      if (action === "dj_sample") return await this.audition();
      if (action === "dj_profile") {
        const old = this.sheet.cards, c = this.sheet.profile;
        if (["joke", "callback"].some(k => old[k]?.takes.length && !c[k].trim()) &&
            !confirm("Removing a running joke or callback also deletes its takes. Continue?")) return;
        await this.call("profile", { profile: this.sheet.profile });
        this.message = "Presenter saved.";
        return;
      }
      if (action === "dj_silence") { this.stopAudio(); return; }
      if (this.dirty) throw Error("Save presenter settings before editing takes.");
      if (action === "dj_review") {
        this.review = await this.call("review", { cues: id ? [id] : this.missing() });
        p.top();
      } else if (action === "dj_back") this.review = null;
      else if (action === "dj_record") await this.batch();
      else if (action === "dj_publish") {
        await this.call("publish");
        this.message = "Approved takes published.";
      } else if (action === "dj_script") {
        const text = prompt("Spoken words only", this.sheet.cards[id].text);
        if (text?.trim()) await this.call("script", { cue: id, text });
      } else if (action === "dj_upload") {
        const file = p.shadowRoot.getElementById(`file-${id}`).files[0];
        if (!file || file.size > 1500000) throw Error("Choose an audio file up to 1.5 MB.");
        const data = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result.split(",")[1]);
          reader.onerror = () => reject(Error("Could not read this file."));
          reader.readAsDataURL(file);
        });
        if (epoch === this.epoch) await this.call("upload", { cue: id, data });
      } else if (action === "dj_listen") this.play(await this.call("listen", { cue: id, take: choice }));
      else if (action === "dj_approve" || (action === "dj_discard" && confirm("Delete this unused take?"))) {
        await this.call(action.slice(3), { cue: id, take: choice });
      }
    } catch (err) {
      if (epoch === this.epoch) {
        this.review = null;
        this.message = "";
        p.error(err.message || "Reopen the studio and check saved takes.");
      }
    } finally {
      if (epoch === this.epoch) {
        this.working = false;
        p.render();
      }
    }
  }
  entries() {
    return Object.entries(this.sheet.cards).filter(([, card]) =>
      this.sheet.profile.mode === "radio" || card.group !== "Free-play link");
  }
  matches(take, card) { return take.text === card.text && take.brief === card.suggested; }
  missing() {
    return this.entries().filter(([, c]) => !c.takes.some(t => this.matches(t, c))).map(([id]) => id);
  }
  cue(id, c) {
    const param = `data-id="${id}"`;
    const status = c.review ? "Review changes" : c.approved && c.approved !== c.published ?
      "Approved" : c.published ? "Published" : c.takes.length ? "Review takes" : "Missing";
    return `<details class="cue" id="cue-${id}"><summary>${escapeText(c.label)} · ${status}</summary>
      <p class="space">${escapeText(c.text)}</p>
      <div class="row space">${button("dj_script", "Edit words", "", param)}
      ${button("dj_review", c.takes.length ? "Retake" : "Record", "", param)}</div>
      ${c.takes.map((t, i) => {
        const attr = `${param} data-choice="${t.id}"`;
        const keep = c.approved === t.id || c.published === t.id;
        return `<div class="take space ${c.published === t.id ? "published" : ""}">
          <p>Take ${i + 1} · ${escapeText(t.label)}${c.approved === t.id ? " · Approved" : ""}
          ${c.published === t.id ? " · Published" : ""}</p>
          ${this.matches(t, c) ? "" : `<small>Previous script · ${escapeText(t.text)}</small>`}
          <div class="row space">${button("dj_listen", "Listen", "", attr)}
          ${this.matches(t, c) && c.approved !== t.id ? button("dj_approve", "Approve", "", attr) : ""}
          ${keep ? "" : button("dj_discard", "Discard", "danger", attr)}</div></div>`;
      }).join("")}
      <label>Private MP3, WAV or Ogg · up to 1.5 MB<input type="file" id="file-${id}" accept="audio/mpeg,audio/wav,audio/ogg"></label>
      ${button("dj_upload", "Upload take", "space", param)}</details>`;
  }
  studio() {
    const c = this.sheet.profile, p = this.panel, info = this.info;
    const plan = p.state.plans[this.plan];
    const select = (key, label, options) => `<label>${label}<select data-dj="${key}">
      ${Object.entries(options).map(([value, title]) => `<option value="${escapeText(value)}"
        ${c[key] === value ? "selected" : ""}>${escapeText(title)}</option>`).join("")}</select></label>`;
    const input = (key, label, limit = 400) => `<label>${label}<input data-dj="${key}"
      maxlength="${limit}" value="${escapeText(c[key])}"></label>`;
    const entities = (domain, value) => Object.fromEntries([...new Set([value, ...Object.keys(p.ha.states || {})])]
      .filter(id => id.startsWith(domain + ".")).map(id => [id, id]));
    const entries = this.entries(), missing = this.missing();
    const pending = Object.values(this.sheet.cards).filter(card => card.approved && card.approved !== card.published);
    const header = `<section class="hero"><div class="eyebrow">Private DJ studio</div>
      <h1>${escapeText(plan?.name || "Party")}</h1>
      ${button("dj_exit", "Back to parties", "space")}
      ${button("dj_silence", "Stop preview", "space")}</section>`;
    if (this.working) return `<section role="status"><p>${escapeText(this.message)}</p>
      ${button("dj_pause", "Pause after this take", "space")}</section>`;
    if (this.review) {
      const specs = Object.values(this.review);
      return `<div class="studio">${header}<section><h2>Review ${specs.length} provider requests</h2>
        <p class="space">These words and settings go to your TTS provider. Cloud charges may apply.</p>
        <p class="hint space" style="white-space:pre-wrap">${escapeText(this.describe(specs[0]))}</p>
        ${specs.map(s => `<p class="list">${escapeText(s.text)}</p>`).join("")}
        <div class="row space">${button("dj_back", "Cancel")}
        ${button("dj_record", `Generate ${specs.length}`, "primary")}</div></section></div>`;
    }
    return `<div class="studio">${header}<p role="status">${escapeText(this.message)}</p>
      <section class="space">
      ${select("mode", "Presenter", { off: "No DJ", announcements: "Announcements only", radio: "Radio show" })}
      ${c.mode === "off" ? "" : `
        ${input("show", "Show name", 64)}${input("presenter", "Presenter name (optional)", 64)}
        ${select("personality", "Personality", { warm: "Warm radio host", dry: "Deadpan quizmaster", late: "Late-night banter" })}
        ${c.mode === "radio" ? select("chatter", "Chatter", { essentials: "Just the essentials", normal: "Normal", lively: "Lively" }) : ""}
        <details id="provider" ${!c.engine ? "open" : ""}><summary>Advanced · provider & timing</summary>
        ${select("engine", "Home Assistant TTS", { "": "Uploads only", ...entities("tts", c.engine) })}
        ${select("source", "Wait for track changes on", { "": "No player · use gaps", ...entities("media_player", c.source) })}
        ${input("style", "Delivery directions")}${input("pronunciation", "Pronunciation guidance")}
        <p class="hint">Only sent with supported style options.</p></details>
        ${info ? `${select("language", "Voice language", { "": `Default · ${info.language}`,
          ...Object.fromEntries(info.languages.map(k => [k, k])) })}
          ${!info.voice ? "" : Object.keys(info.voices).length ? select("voice", "Voice", { "": "Default", ...info.voices }) : input("voice", "Voice ID")}
          ${!info.style ? "<p class='hint'>This provider has no style option.</p>" : ""}
          ${button("dj_sample", "Audition here", "space")}` : ""}
        <details id="brief" class="guest"><summary>Show notes & quiet activities</summary>
          ${input("rules", "House rules · private review notes")}${input("avoid", "Topics to avoid · private review notes")}
          ${c.mode !== "radio" ? "" : input("joke", "Running joke · spoken setup") + input("callback", "Spoken callback")}
          ${plan?.activities.map(a => `<label class="consent"><input type="checkbox" data-dj="quiet"
            value="${a.id}" ${c.quiet.includes(a.id) ? "checked" : ""}>Quiet · ${escapeText(a.name)}</label>`).join("")}
        </details>`}
      ${button("dj_profile", "Save presenter", "primary space")}</section>
      ${c.mode === "off" ? "" : `<section><h2>Running order</h2>
        <p class="hint">${entries.filter(([, v]) => v.published).length} of ${entries.length} published · Listen privately before approval.</p>
        ${c.rules ? `<p>House rules · ${escapeText(c.rules)}</p>` : ""}
        ${c.avoid ? `<p>Avoid · ${escapeText(c.avoid)}</p>` : ""}
        <div class="row space">${button("dj_review", `Prepare missing (${missing.length})`, "primary", missing.length ? "" : "disabled")}
        ${button("dj_publish", `Publish approved (${pending.length})`, "", pending.length ? "" : "disabled")}</div>
        ${entries.map(([id, card], index) => (entries[index - 1]?.[1].group !== card.group ?
          `<h3 class="space">${escapeText(card.group)}</h3>` : "") + this.cue(id, card)).join("")}
      </section>`}</div>`;
  }
}

class MusicPanel {
  constructor(panel) {
    this.panel = panel;
    this.reset();
  }
  reset() {
    this.dialog?.close();
    this.epoch = Symbol();
    this.checks = {};
    this.joinLevels = {};
    this.pending = false;
  }
  name(id) {
    return this.panel.ha.states[id]?.attributes?.friendly_name || id || "Choose a player";
  }
  options(entries, selected) {
    return Object.entries(entries).map(([id, label]) =>
      `<option value="${escapeText(id)}" ${selected === id ? "selected" : ""}>${escapeText(label)}</option>`).join("");
  }
  ending(plan) {
    if (!plan.music || plan.music.mode === "off") return "No music controls";
    return plan.music.mode === "playlist" && plan.music.stop ?
      "At end: stop party-started music if still under party control." :
      "At end: leave music playing. Paused music stays paused.";
  }
  summary(plan) {
    const c = plan.music;
    if (!c || c.mode === "off") return "No music controls";
    const start = c.mode === "playlist" ? `Replace queue with ${c.playlist}` : "Use what’s playing";
    return `${start} · ${this.name(c.target)} · ${c.keep ? "Keep levels" : "Apply levels"}. ${this.ending(plan)}`;
  }
  edit(field) {
    const p = this.panel, c = p.draft.music, key = field.dataset.music, id = field.dataset.room;
    if (p.editing !== field) p.remember();
    p.editing = field;
    const value = field.type === "checkbox" ? field.checked :
      field.type === "number" ? (field.value === "" ? null : field.valueAsNumber) : field.value;
    if (id) {
      c.rooms ??= {};
      c.rooms[id] ??= {};
      c.rooms[id][key] = value;
      delete this.checks[id];
    } else if (key === "mode") {
      Object.assign(c, { mode: value, rooms: c.rooms || {}, keep: c.keep ?? true });
    } else c[key] = value;
    if (["mode", "target", "keep"].includes(key)) {
      this.checks = {};
      p.render();
    }
  }
  check(id) {
    const attr = `data-id="${escapeText(id)}"`;
    const status = this.checks[id];
    return `<div class="row space">
      ${button("music_check", "Check sound", "", `${attr} ${this.pending ? "disabled" : ""}`)}
      ${status ? ["Heard it","Silent"].map(label => button("music_confirm", label,
        status === label ? "primary" : "", `${attr} data-choice="${label}"`)).join("") : ""}
      </div>${status === "Silent" ? `<p class="hint">Check power, mute and volume. Rejoin if supported.</p>` : ""}`;
  }
  editor() {
    const p = this.panel, c = p.draft.music, states = p.ha.states;
    const players = Object.entries(states).filter(([id,s]) => id.startsWith("media_player.") &&
      ["group","player"].includes(s.attributes?.mass_player_type));
    const names = Object.fromEntries(players.map(([id]) => [id, this.name(id)]));
    if (c.target && !names[c.target]) names[c.target] = `${c.target} · unavailable`;
    const target = states[c.target]?.attributes;
    const members = new Set(target?.group_members || []);
    if (target?.mass_player_type === "player") members.add(c.target);
    const ids = [...new Set([...members, ...Object.keys(c.rooms || {})])];
    const tick = (key, label) => `<label class="row space"><input type="checkbox" data-music="${key}"
      ${c[key] ? "checked" : ""}>${label}</label>`;
    return `<details id="music"><summary>Music & rooms · ${c.mode === "off" ? "Off" : escapeText(this.name(c.target))}</summary>
      <label class="space">Music<select data-music="mode">
        ${this.options({ off: "No music", current: "Use what’s playing", playlist: "Start a playlist" }, c.mode)}
      </select></label>
      ${c.mode === "off" ? "" : `
        <label class="space">Player or group<select required data-music="target">
          ${this.options({ "": "Choose a player", ...names }, c.target || "")}
        </select></label>
        ${players.length ? "" : "<p class='hint'>Add Music Assistant in Devices & services or choose No music.</p>"}
        ${c.mode === "playlist" ? `<label class="space">Playlist name or URI
          <input required maxlength="240" data-music="playlist" value="${escapeText(c.playlist || "")}"></label>
          <p class="hint">Replaces the selected queue once at Start.</p>
          ${tick("stop", "Stop party-started music at end")}` : ""}
        <p class="hint">${escapeText(this.ending({music:c}))}</p>
        ${tick("speakers", "Send live DJ to party speakers")}
        <p class="hint">Auditions stay on this device. For checks and speech, set each player’s announcement volume strategy to None in Music Assistant.</p>
        ${tick("keep", "Keep current levels")}
        <details id="room-presets" class="space"><summary>Advanced · Room presets</summary>
        <p class="hint">Only current members get start levels. Boost is relative: +40% turns 20 into 28. Limits apply to party commands.</p>
        ${ids.map(id => {
          const row = c.rooms?.[id] || {};
          const number = (key, title, fallback) => `<label>${title}<input type="number" min="0" max="100"
            data-music="${key}" data-room="${escapeText(id)}" value="${row[key] ?? fallback}"
            ${key === "level" ? 'placeholder="As is"' : "required"}></label>`;
          return `<div class="list"><h3>${escapeText(this.name(id))}</h3><div class="sound-levels">
            ${c.keep ? "" : number("level", "Start %", "")}${number("limit", "Limit %", 100)}
            ${number("boost", "Boost %", 0)}</div>
            ${members.has(id) ? this.check(id) : "<p class='hint'>Outside this group</p>"}</div>`;
        }).join("") || "<p class='hint'>Choose a player with available rooms.</p>"}</details>
        <p class="hint">Choose Keep music, Speak over music or Pause for activity under each activity’s Settings.</p>`}
      </details>`;
  }
  live(m) {
    const control = (op, title, id) => button(`music_${op}`, title, "",
      `${id ? `data-id="${escapeText(id)}"` : ""} ${this.pending ? "disabled" : ""}`);
    const playing = m.playback === "playing";
    const members = m.rooms.filter(r => r.member);
    const available = m.rooms.filter(r => !r.member && r.toggle);
    return `<details id="music-live"><summary>Now playing · ${escapeText(m.title || m.name || "Unavailable")}
      ${m.playback ? ` · ${escapeText(m.playback)}` : ""}</summary>
      ${m.notice ? `<p role="status" class="warning space">${escapeText(m.notice)}</p>` : ""}
      ${!m.name ? "" : `<p class="hint">${escapeText(m.name)} · ${m.count == null ? "Start music in Music Assistant to use queue controls." : `${m.count} in queue`}</p>
      <div class="row space">${playing || m.playback === "paused" ?
        control(playing ? "pause" : "resume", playing ? "Pause" : "Resume") : ""}
        ${m.count != null ? control("share", "Share requests") : ""}</div>
      ${members.map(r => `<div class="list"><div class="row spread"><h3>${escapeText(r.name)}</h3>
        ${r.toggle && members.length > 1 ? control("leave", "Remove", r.id) : ""}</div>
        ${!r.online ? "<p class='warning'>Offline · Check power and connection.</p>" :
        r.level == null ? "<p class='hint'>No independent volume control.</p>" :
        `<label><span>Volume · <output>${r.level}%</output> · limit ${r.limit}%</span>
          <input type="range" min="0" max="${r.limit}" value="${Math.min(r.level,r.limit)}"
            data-level="${escapeText(r.id)}" ${this.pending ? "disabled" : ""}></label>
          ${r.check === false ? "<p class='hint'>Check this fixed speaker separately in Music Assistant.</p>" : this.check(r.id)}
          ${r.toggle && members.length > 1 ? control("rejoin", "Rejoin", r.id) : ""}`}</div>`).join("")}
      ${available.length ? `<details id="more-rooms" class="space"><summary>Add a room</summary>
        ${available.map(r => {
          const level = Math.min(this.joinLevels[r.id] ?? r.level, r.limit);
          return `<div class="list">
          ${r.level == null ? "" : `<label><span>Join at · <output>${level}%</output></span>
            <input type="range" min="0" max="${r.limit}" value="${level}"
            data-join-level="${escapeText(r.id)}"></label>`}
          ${control("join", `Add ${escapeText(r.name)}`, r.id)}</div>`;
        }).join("")}</details>` :
        `<p class="hint">${m.dynamic ? "No other free rooms. Check busy or offline players in Music Assistant." : "Membership is fixed in Music Assistant."}</p>`}`}
      </details>`;
  }
  refresh() {
    const p = this.panel, el = p.body.querySelector("#music-live");
    if (!el || !p.state?.live?.music || el.querySelector("input:active")) return;
    const open = el.open, more = el.querySelector("#more-rooms")?.open;
    el.outerHTML = this.live(p.state.live.music);
    p.body.querySelector("#music-live").open = open;
    const list = p.body.querySelector("#more-rooms");
    if (list) list.open = !!more;
  }
  share(result) {
    this.dialog?.close();
    const d = this.dialog = document.createElement("dialog");
    d.innerHTML = `<h2>Request a song</h2><img alt="Music Assistant guest request QR">
      <div class="row"><button class="grow">Copy guest link</button><button>Close</button></div>`;
    d.querySelector("img").src = result.qr;
    const [copy, close] = d.querySelectorAll("button");
    copy.onclick = async () => {
      try { await navigator.clipboard.writeText(result.link); copy.textContent = "Copied"; }
      catch { copy.textContent = "Scan the code instead"; }
    };
    close.onclick = () => d.close();
    const expiry = setTimeout(() => d.close(), 120000);
    d.onclose = () => { clearTimeout(expiry); d.remove(); };
    this.panel.shadowRoot.append(d);
    d.showModal();
  }
  async action({action, id, choice, level}) {
    const p = this.panel, op = action.slice(6), epoch = this.epoch;
    if (this.pending) return;
    if (op === "confirm") {
      this.checks[id] = choice;
      return p.render();
    }
    if (op === "check" && !confirm(`Play a brief test tone on ${this.name(id)}? Music may pause briefly.`)) return;
    if (op === "rejoin" && !confirm(`Disconnect and rejoin ${this.name(id)}?`)) return;
    this.pending = true;
    p.error("");
    const draft = p.draft;
    if (op === "join") {
      const slider = [...p.body.querySelectorAll("[data-join-level]")].find(f => f.dataset.joinLevel === id);
      if (slider && (id in this.joinLevels || p.state.live.music.rooms.find(r => r.id === id)?.level > Number(slider.max))) {
        level = Number(slider.value);
      }
    }
    const command = { op, entity: id, level, session: p.state.live?.session,
      ...(draft ? {music: draft.music, revision: p.draftRevision} : {}) };
    if (op === "check") delete this.checks[id];
    this.refresh();
    try {
      const result = await p.ha.callWS({ type: "ha_party/music", command });
      if (this.epoch !== epoch || draft !== p.draft || !p.state?.admin) return;
      if (op === "check") this.checks[id] = "Waiting";
      if (["join","leave","rejoin"].includes(op)) {
        delete this.joinLevels[id];
        delete this.checks[id];
      }
      if (op === "share") this.share(result);
    } catch (error) {
      if (this.epoch === epoch) p.error(error.message || "Check Music Assistant before trying again.");
    } finally {
      if (this.epoch === epoch) {
        this.pending = false;
        if (draft && p.draft === draft) p.render();
        else this.refresh();
      }
    }
  }
}

class GamePanel {
  constructor(panel) {
    this.panel = panel;
    this.reset();
  }
  reset() {
    this.stop();
    this.epoch = Symbol();
    this.feedback = "";
    this.pending = false;
  }
  receive(state) {
    const game = state?.live?.game;
    if (game?.phase !== "asking" || this.question !== game.question) this.stop();
    if (state?.live) this.feedback = "";
  }
  library() {
    return `<details class="packs space" id="packs"><summary>Private question packs</summary>
      <p class="hint space">Import once, then choose a pack in Activity settings. Use a neutral pack name. Only the person importing needs the source file.</p>
      <p class="hint space">JSON: name, kind (quiz or music) and an items array. Each item needs question and answer, or artist and title for music.</p>
      <label>Quiz or music pack (.json)<input id="pack-file" type="file" accept=".json"></label>
      ${button("game_import", "Import pack", "space")}
      <p role="status" class="space">${escapeText(this.feedback)}</p>
      ${Object.entries(this.panel.state.packs || {}).map(([id, pack]) => {
        const attr = `data-id="${id}"`;
        return `<div class="list"><h3>${escapeText(pack.name)}</h3>
          <p>${pack.count} ${pack.kind === "music" ? `tracks · ${pack.clips} attached` : "questions"}</p>
          ${pack.kind === "music" ? `<label>Numbered clips · 1.wav, 2.wav, …
            <input type="file" accept=".wav" multiple id="files-${id}"></label>
            <p class="hint">16-bit PCM · 30 seconds and 1.5 MB max each. Matching numbers replace existing clips.</p>
            ${button("game_upload", "Attach clips", "space", attr)}` : ""}
          <div class="row space">${button("game_check", "Check without spoilers", "", attr)}
            ${button("game_remove", "Remove pack", "plain danger", attr)}</div></div>`;
      }).join("")}</details>`;
  }
  settings(row) {
    const g = row.game;
    const select = (key, label, values, current) => `<label>${label}
      <select data-game="${key}" required>${this.panel.music.options(values, current)}</select></label>`;
    const number = (key, label, min, max) => `<label>${label}
      <input data-game="${key}" type="number" required min="${min}" max="${max}" value="${g[key] ?? ""}"></label>`;
    const kind = select("kind", "Game", {timer:"Timer only", board:"Scoreboard", quiz:"Quiz", music:"Music round"}, g?.kind || "timer");
    if (!g) return kind;
    const packs = Object.entries(this.panel.state.packs || {}).filter(([,v]) => v.kind === g.kind);
    const modes = g.kind === "board" ? {} : {none:"No scoring"};
    const scoring = select("scoring", "Scoring", {...modes, individual:"Individual", team:"Team"}, g.scoring);
    if (g.kind === "board") return kind + scoring;
    return `<div class="game-options">${kind}${select("bank","Private pack",
      {"":"Choose a pack", ...Object.fromEntries(packs.map(([id, v]) => [id, `${v.name} · ${v.count}`]))}, g.bank)}
      ${packs.length ? "" : '<p class="hint">Import a pack under Private question packs on the standby screen first.</p>'}
      <div class="grid">${number("rounds","Rounds",1,20)}${number("short","Short rounds",1,20)}
        ${number("questions","Per round",1,50)}${number("seconds","Answer (sec)",5,300)}
        ${number("writing","Writing (sec)",0,120)}</div>
      <p class="hint space" data-capacity></p>${scoring}
      ${g.kind === "music" ? `<p class="hint space">Pauses party music and keeps the DJ quiet. Play each clip on this device or party speakers.</p>
        ${g.scoring === "none" ? "" : `<div class="grid">${number("artist","Artist points",0,10)}${number("title","Title points",0,10)}</div>`}` : ""}
      </div>`;
  }
  capacity() {
    const p = this.panel;
    for (const hint of p.body.querySelectorAll("[data-capacity]")) {
      const g = p.draft.activities[hint.closest(".editRow").dataset.index].game;
      const pack = p.state.packs?.[g.bank];
      hint.textContent = `${g.questions * g.rounds || 0} needed · ${pack?.count || 0} available` +
        (pack?.kind === "music" ? ` · ${pack.clips} clips attached` : "");
      hint.closest(".game-options").querySelector('[data-game="short"]').max = g.rounds || 20;
    }
  }
  edit(field) {
    const p = this.panel, row = p.draft.activities[field.closest(".editRow").dataset.index];
    const key = field.dataset.game, value = field.value;
    if (p.editing !== field) p.remember();
    p.editing = field;
    if (key === "kind") {
      if (value === "timer") delete row.game;
      else if (value === "board") row.game = {kind:value, scoring:"team"};
      else {
        const [bank, pack] = Object.entries(p.state.packs || {}).find(([,v]) => v.kind === value) || [];
        row.game = {kind:value, bank:bank || "", scoring:"none", rounds:1, short:1,
          questions:Math.min(5, pack?.count || 5), seconds:30, writing:10};
      }
    } else {
      row.game[key] = field.type === "number" ? field.valueAsNumber : value;
      if (row.game.kind === "music" && key === "scoring") {
        row.game.artist ??= 1;
        row.game.title ??= 1;
      }
    }
    if (field.type === "number") this.capacity();
    else p.render();
  }
  clock() {
    const p = this.panel, el = p.body.querySelector(".game-clock"), g = p.state?.live?.game;
    if (!el || !g) return;
    const left = g.left ?? (g.due - Math.floor(Date.now()/1000 + p.offset));
    el.textContent = (g.phase === "paused" ? "Paused · " : "") + (left > 0 ? `Answer · ${left}s` :
      left + g.writing > 0 ? `Writing time · ${left + g.writing}s` : "Pens down");
  }
  live(live) {
    const g = live.game, admin = this.panel.state.admin;
    const b = (action, label, attrs = "", style = "") => admin ? button(`game_${action}`, label, style, attrs) : "";
    const winners = names => names.length ? `<h3>${names.length > 1 ? "Joint winners" : "Winner"} · ${names.map(escapeText).join(" &amp; ")}</h3>` : "";
    const results = live.results?.length ? `<details id="results"><summary>Results tonight</summary>
      ${live.results.map(r => `<div class="list"><p>${escapeText(r.name)}</p>${winners(r.winners)}
        <p>${Object.entries(r.scores).map(([name,n]) => `${escapeText(name)}: ${n}`).join(" · ")}</p></div>`).join("")}</details>` : "";
    if (!g) return results;
    const tie = g.finalists.length > 0;
    const end = ["final","board"].includes(g.phase);
    let prompt = "";
    if (g.phase === "ready") {
      prompt = `<h2>${g.rounds} round${g.rounds === 1 ? "" : "s"} ready</h2>
        ${b("next","First question","","primary space")}`;
    } else if (g.question) {
      const revealed = g.phase === "revealed", paused = g.phase === "paused";
      prompt = `<div class="eyebrow">${tie ? "Tiebreak" : `Round ${g.round}/${g.rounds} · Question ${g.number}/${g.count}`}</div>
        <h3 class="space">${escapeText(g.prompt)}</h3>
        ${revealed ? `<p class="game-answer space">${escapeText(g.answer)}</p>
          ${b("next",g.last ? "See results" : g.number === g.count ? "Next round" : "Next question","","primary space")}` :
        `<p class="game-clock"></p><div class="row">
          ${g.kind !== "music" || paused ? "" : g.audio ?
            b("browser","Play / replay here") + (live.music ? b("rooms","Play / replay in rooms") : "") :
            '<p class="warning">Clip missing · skip this question</p>'}
          ${b(paused ? "resume" : "pause",paused ? "Resume" : "Pause")}${b("repeat","Repeat question")}
          ${b("skip","Skip question")}${b("reveal","Reveal answers","","primary")}</div>`}`;
    } else if (g.phase === "final") {
      prompt = `<h2>Round complete</h2>${admin && Object.keys(g.points).length ?
        '<p class="hint">You can still adjust the last question’s points.</p>' : ""}`;
    }
    const names = Object.keys(g.scores);
    const board = g.scoring === "none" ? "" : `<div class="scores space">
      ${end && g.phase !== "board" ? winners(g.winners) : ""}
      ${g.phase === "board" && g.winners.length ? `<h3>Leading · ${g.winners.map(escapeText).join(" &amp; ")}</h3>` : ""}
      ${tie ? `<p>Tiebreak · ${g.finalists.map(escapeText).join(" / ")}${g.phase === "board" ? " · Ask your own question" : ""}</p>` : ""}
      ${names.map((name,i) => `<div class="list"><span>${escapeText(name)}</span><strong>${g.scores[name]}</strong>
        ${tie && !g.finalists.includes(name) ? "" : Object.entries(g.points).map(([part,n]) =>
          b("award",`${part === "point" || part === "correct" ? "" : part === "title" ? "Title " : "Artist "}+${n}`,
            `data-index="${i}" data-choice="${part}" ${Object.hasOwn(g.awards,name) && g.awards[name].includes(part) ? "disabled" : ""}`)).join("")}
        </div>`).join("")}
      <div class="row space">${tie ? "" : b("add",g.scoring === "team" ? "+ Team" : "+ Player")}
      ${g.undo ? b("undo","Undo point") : ""}
      ${end && g.winners.length > 1 && !(tie && g.phase === "board") ? b("tie","Tiebreak") : ""}</div></div>`;
    return `<section id="round">${prompt}${board}</section>${results}`;
  }
  stop() {
    if (this.player) {
      this.player.onended = this.player.onerror = null;
      this.player.pause();
      URL.revokeObjectURL(this.player.src);
    }
    this.player = this.question = null;
  }
  async action({action, id, index, choice}) {
    const p = this.panel, live = p.state.live, g = live?.game, op = action.slice(5);
    const epoch = this.epoch;
    if (!p.state.admin) return;
    const context = {session:live?.session, activity:live?.current?.id};
    if (live && !["browser","rooms"].includes(op)) {
      const cmd = {op:"game", ...context, action:op};
      if (op === "add") {
        cmd.name = prompt(g.scoring === "team" ? "Team name" : "Player name");
        if (!cmd.name?.trim()) return;
      }
      if (op === "award") Object.assign(cmd, {name:Object.keys(g.scores)[index], part:choice});
      if (op === "tie" && !confirm("Start a tiebreak for the leaders? This locks earlier points.")) return;
      if (op === "repeat") this.stop();
      return p.send(cmd);
    }
    if (this.pending) return p.error("Wait for the current clip or pack operation.");
    let revision = p.state.revision;
    const call = async command => {
      if (epoch !== this.epoch || !p.state?.admin) throw Error("Connection changed.");
      const result = await p.ha.callWS({type:"ha_party/library", command:{...command, revision}});
      if (epoch !== this.epoch || !p.state?.admin) throw Error("Connection changed.");
      revision = result.revision ?? revision;
      return result;
    };
    this.pending = true;
    p.error("");
    try {
      if (live) {
        this.stop();
        const clip = await call({op:"excerpt", ...context, question:g.question, output:op});
        const current = p.state.live?.game;
        if (op === "browser" && current?.question === g.question && current.phase === "asking") {
          const bytes = Uint8Array.from(atob(clip.data), c => c.charCodeAt(0));
          this.question = g.question;
          const player = this.player = new Audio(URL.createObjectURL(new Blob([bytes], {type:clip.mime})));
          player.onended = () => this.stop();
          player.onerror = () => { this.stop(); p.error("Check browser sound or skip this clip."); };
          await player.play();
        }
        return;
      }
      p.busy = p.body.inert = true;
      if (op === "import") {
        const file = p.body.querySelector("#pack-file").files[0];
        if (!file || file.size > 250000) throw Error("Choose a JSON pack up to 250 KB.");
        await call({op, source:await file.text()});
        this.feedback = "Pack imported. Choose it in Activity settings.";
      } else if (op === "check") {
        const {missing, count} = await call({op, bank:id});
        this.feedback = missing.length ? `Missing or unreadable clips: ${missing.join(", ")}` : `Ready · ${count} items checked`;
      } else if (op === "remove") {
        if (!confirm("Delete this pack and its clips?")) return;
        await call({op, bank:id});
        this.feedback = "Pack removed.";
      } else if (op === "upload") {
        const files = [...p.body.querySelector(`#files-${id}`).files];
        const numbers = files.map(f => Number(/^([1-9]\d*)\.wav$/i.exec(f.name)?.[1]));
        if (!files.length || numbers.some(n => !n || n > p.state.packs[id].count) ||
            new Set(numbers).size !== files.length || files.some(f => f.size > 1500000)) {
          throw Error("Choose distinct numbered WAVs within this pack, up to 1.5 MB each.");
        }
        if (!confirm(`Attach ${files.length} clips? Matching numbers will be replaced.`)) return;
        this.feedback = "Checking clips…";
        for (const [i, file] of files.entries()) {
          const bytes = new Uint8Array(await file.arrayBuffer());
          let raw = "";
          for (let n = 0; n < bytes.length; n += 16384) raw += String.fromCharCode(...bytes.subarray(n, n+16384));
          await call({op, number:numbers[i], bank:id, data:btoa(raw)});
          this.feedback = `${i+1} of ${files.length} clips saved.`;
        }
      }
    } catch (err) {
      if (epoch === this.epoch) {
        this.stop();
        p.error(err.message || "Check the pack or current question.");
      }
    } finally {
      if (!live) p.busy = p.body.inert = false;
      if (epoch === this.epoch) {
        this.pending = false;
        if (!live && p.state) p.render();
      }
    }
  }
}

class RoomPanel {
  constructor(panel) {
    this.p = panel;
    this.serial = 0;
    this.reset();
  }
  reset() {
    this.draft = this.selected = this.lastEffects = this.report = null;
    this.epoch = Symbol();
  }
  async call(op, fields = {}) {
    const p = this.p, epoch = this.epoch;
    const result = await p.ha.callWS({type:"ha_party/rooms",
      command:{op, revision:this.draft ? this.revision : p.state.revision, ...fields}});
    if (!p.state?.admin || this.epoch !== epoch) throw Error("Party changed.");
    return result;
  }
  async start(id, plan) {
    const p = this.p, revision = p.state.revision;
    try {
      const {timeline, warnings, schedule} = await this.call("check", {plan:id});
      if (p.state.revision !== revision || p.busy || p.draft) return p.error("Review the latest plan first.");
      const lines = [`Start “${plan.name}” now?`,p.music.summary(plan), ...timeline,
        ...warnings.map(w => `⚠ ${w}`)];
      if (confirm(lines.join("\n"))) return p.send({op:"start", id, pace:p.pace, schedule});
    } catch (err) { p.error(err.message || "Couldn't check the schedule."); }
  }
  moments() {
    const {activities,moments} = this.p.draft;
    return moments.map(m => ["start","finish"].includes(m.trigger) ?
      {...m, index:activities.findIndex(a => a.ref === m.activity)} : m);
  }
  async checkDraft() {
    const p = this.p, {id,name,activities} = p.draft;
    p.busy = p.body.inert = true;
    try {
      this.report = await this.call("preview", {draft:{id,name,activities,look:p.draft.look,moments:this.moments()}});
      p.preview = true;
      p.top();
      p.render();
    } catch (err) { p.error(err.message || "Check the timeline."); }
    finally { p.busy = p.body.inert = false; }
  }
  parts(item) {
    if (!Object.keys(this.p.state.rooms?.looks || {}).length) return "";
    return ["lights","inputs"].map(part => `<label class="space"><input type="checkbox" name="omit_${part}"
      ${item[`omit_${part}`] ? "checked" : ""}> Skip ${part === "lights" ? "lights" : "TV & receiver inputs"} in this look</label>`).join("");
  }
  look(value, label="Look") {
    const looks = this.p.state.rooms?.looks || {};
    if (!value && !Object.keys(looks).length) return "";
    return `<label class="space">${label}<select name="look">${this.p.music.options({
      "":"No extra changes", ...Object.fromEntries(Object.keys(looks).map(k => [k,k]))},value || "")}</select></label>`;
  }
  activity(a) {
    return `${this.look(a.look)}${this.parts(a)}<label class="space">Guest screen · optional message
      <input name="message" maxlength="160" value="${escapeText(a.message || "")}"></label>
      ${a.game && a.game.kind !== "board" ? `<label class="space"><input type="checkbox" name="question"
        ${a.question ? "checked" : ""}> Show question on guest screen</label>` : ""}`;
  }
  moment(m) {
    const p = this.p, timed = !m.trigger || m.trigger === "clock";
    const n = (key, label, max) => `<label class="space">${label}<input type="number" required min="0"
      max="${max}" name="${key}" value="${m[key] ?? 0}"></label>`;
    const tick = (key,label) => `<label class="space"><input type="checkbox" data-fx="${key}"
      ${m[key] ? "checked" : ""}> ${label}</label>`;
    return `<label class="space">When<select data-fx="trigger">${p.music.options({
      simple:"Simple scheduled reminder", tap:"When I tap",clock:"At a local time",
      start:"When an activity starts", finish:"When an activity finishes"},m.trigger || "simple")}</select></label>
      ${timed ? `<label class="space">Local time<input required type="time" name="time" value="${escapeText(m.time)}"></label>` : ""}
      ${!m.trigger ? "" : `${!timed && m.trigger !== "tap" ? `<label class="space">Activity<select required name="activity">
        ${p.music.options({"":"Choose an activity", ...Object.fromEntries(p.draft.activities.map(a => [a.ref,a.name]))},m.activity)}</select></label>` : ""}
      ${m.trigger === "tap" ? "" : `<label class="space">On cue<select data-fx="auto">${p.music.options({
        ask:"Ask me first",run:"Run on time"},m.auto ? "run" : "ask")}</select></label>`}
      ${timed ? n("remind","Remind hosts (minutes before)",120) : ""}
      ${this.look(m.look)}${this.parts(m)}<label class="space">Guest screen · optional message
        <input maxlength="160" name="message" value="${escapeText(m.message || "")}"></label>
      ${tick("speak","Cue published DJ recording")}
      ${timed && m.auto ? `<div class="grid">${n("display","Display countdown (sec before)",120)}
        ${Object.keys(p.state.rooms?.looks || {}).length ? n("route","Switch inputs (sec before countdown)",120) : ""}
        ${m.speak ? n("audio","DJ lead (sec before)",50) : ""}</div>` : ""}
      ${n("duration","Restore after (seconds · 0 for manual stop)",3600)}`}`;
  }
  preview(plan) {
    const report = this.report;
    const summary = report && (report.timeline.length || report.warnings.length) ?
      `<section><h2>Local schedule</h2>${report.timeline.map(t=>`<p>${escapeText(t)}</p>`).join("")}
       ${report.warnings.map(w=>`<p class="warning">${escapeText(w)}</p>`).join("")}</section>` : "";
    return summary + plan.moments.map(m => {
      const trigger = m.trigger === "tap" ? "When I tap" : m.time ||
        `${plan.activities.find(a => a.ref === m.activity)?.name || "Choose activity"} · ${m.trigger}`;
      const targets = Object.keys(this.p.state.rooms?.looks?.[m.look] || {});
      const lights = !m.omit_lights && targets.some(k=>k.startsWith("light."));
      const inputs = !m.omit_inputs && targets.some(k=>k.startsWith("media_player."));
      const auto = m.trigger === "clock" && m.auto;
      const early = auto && inputs && m.route;
      const before = [[m.remind * 60, "remind hosts"], [early && (m.display || 0) + early, "switch inputs"],
        [auto && m.display,"countdown"],[auto && m.speak && m.audio,"DJ"]]
        .filter(([t])=>m.trigger === "clock" && t > 0).sort(([a],[b])=>b-a)
        .map(([t,label])=>`${t%60 ? `${t}s` : `${t/60} min`} before: ${label}`);
      const steps = [...before,
        m.trigger && !m.auto && m.trigger !== "tap" && "Ask hosts",
        lights && `${m.look} lights`, inputs && !early && `${m.look} inputs`,
        m.message, m.speak && !(auto && m.audio) && "DJ",
        m.trigger && (m.duration ? `Restore after ${m.duration}s` : "Restore on stop")];
      return `<section><div class="eyebrow">${escapeText(trigger)}</div><h3>${escapeText(m.name)}</h3>
        <p class="space">${escapeText(steps.filter(Boolean).join(" → ") || "Reminder")}</p></section>`;
    }).join("");
  }
  edit(field) {
    const p = this.p, key = field.dataset.fx, id = field.dataset.id;
    if (!this.draft) {
      const m = p.draft.moments[field.closest(".editRow").dataset.index];
      p.remember();
      if (key === "trigger" && field.value === "simple") {
        const {name,time,id} = m;
        p.draft.moments[field.closest(".editRow").dataset.index] = {name,time,id};
      } else {
        m.duration ??= 30;
        m[key] = key === "auto" ? field.value === "run" : key === "speak" ? field.checked : field.value;
        if (key === "trigger" && m.trigger !== "clock") m.time = "";
      }
      return p.render();
    }
    const {devices, looks} = this.draft;
    const row = looks[this.selected];
    if (key === "select") this.selected = field.value;
    else if (key === "enabled") {
      if (field.checked) row[id] = {brightness:devices[id].limit};
      else delete row[id];
    } else if (key === "source") {
      if (field.value) row[id] = {source:field.value};
      else delete row[id];
    } else {
      const dest = ["brightness","color_temp_kelvin"].includes(key) ? row[id] : devices[id];
      if (key === "color_temp_kelvin" && !field.value) delete dest[key];
      else dest[key] = field.type === "number" ? field.valueAsNumber :
        field.type === "checkbox" ? field.checked : field.value;
      if (key !== "fixed") return;
    }
    p.render();
  }
  options(domain) {
    return this.p.music.options(Object.fromEntries(Object.entries(this.p.ha.states)
      .filter(([id,s]) => domain.includes(id.split(".")[0]) && !s.attributes?.mass_player_type)
      .map(([id,s]) => [id, `${s.attributes?.friendly_name || id} · ${id}`])), "");
  }
  editor() {
    const {devices, looks} = this.draft, look = looks[this.selected];
    const rows = Object.entries(devices);
    const label = (key, title, id, value, attrs="maxlength='64'") =>
      `<label class="space">${title}<input data-fx="${key}" data-id="${id}" value="${escapeText(value ?? "")}" ${attrs}></label>`;
    const num = 'type="number" min="1" max="255" required';
    return `<form><section><h1>Rooms & looks</h1><p class="hint space">Shared by every plan. Add individual lights and powered TVs or receivers. Leave everything else alone.</p>
      <select class="space" id="device-choice"><option value="">Choose a device</option>${this.options(["light","media_player"])}</select>
      ${button("room_add","Add device","space")}
      ${rows.map(([id,d]) => `<details class="space" id="map-${id}"><summary>${escapeText(d.name || id)}</summary>
        <p class="hint">${id}</p>${label("room","Room",id,d.room)}${label("name","Friendly name",id,d.name)}
        ${id.startsWith("light.") ? `${label("limit",d.fixed ? "Fixed level /255" : "Maximum /255",id,d.limit,num)}
          <label class="space"><input type="checkbox" data-id="${id}" data-fx="fixed" ${d.fixed ? "checked" : ""}> Always use this level</label>` : ""}
        ${button("room_unmap","Remove device","plain danger",`data-id="${id}"`)}</details>`).join("")}</section>
      <section><h2>Steady looks</h2><p class="hint">Choose a look to edit. No flashing. Fixed levels and limits take priority, including during restore.</p>
      <select class="space" data-fx="select">${this.p.music.options(Object.fromEntries(Object.keys(looks).map(k=>[k,k])),this.selected)}</select>
      <div class="row space">${button("room_new","New look")}${look ? button("room_delete","Delete look","plain danger") : ""}</div>
      ${look ? `${rows.map(([id,d]) => {
        const v = look[id], a = this.p.ha.states[id]?.attributes || {};
        const heading = escapeText([d.room,d.name || id].filter(Boolean).join(" · "));
        return `<div class="list"><h3>${heading}</h3>${id.startsWith("light.") ?
          `<label class="space"><input type="checkbox" data-fx="enabled" data-id="${id}" ${v ? "checked" : ""}> ${v ? "Apply light" : "Leave alone"}</label>
          ${v ? `${d.fixed ? `<p>Fixed · ${d.limit}/255</p>` : label("brightness","Brightness /255",id,v.brightness,num)}
          ${a.supported_color_modes?.includes("color_temp") || v.color_temp_kelvin ?
            label("color_temp_kelvin","White temperature (K, optional)",id,v.color_temp_kelvin,'type="number" min="1000" max="10000"') : ""}` : ""}` :
          `<label>Input or app<select data-fx="source" data-id="${id}">
          ${this.p.music.options({"":"Leave alone", ...Object.fromEntries([...(a.source_list || []),v?.source].filter(Boolean).map(k=>[k,k]))},v?.source || "")}</select></label>`}</div>`;
      }).join("")}
      <details id="scene"><summary>Copy steady lights from a scene</summary>
        <p class="hint">Save device mappings first. Only inspectable white lights are supported. Preview the copied values before saving.</p>
        <select id="scene-choice">${this.options(["scene"])}</select>${button("room_scene","Copy lights","space")}</details>` : ""}</section>
      <div class="row footer">${button("room_cancel","Cancel")}${button("room_save","Save rooms","primary")}</div></form>`;
  }
  status() {
    const e = this.p.state.effects;
    if (!e) return "";
    return `${e.busy ? '<p role="status">Checking room changes…</p>' : ""}
      ${e.manual?.length ? `<p class="hint">Left as adjusted: ${escapeText(e.manual.join(", "))}</p>` : ""}
      ${Object.entries(e.failures || {}).map(([id, reason]) =>
        `<section class="warning">${escapeText(id)} · ${escapeText(reason)}
        <div class="row space">${button("room_retry","Retry this device","",`data-id="${id}"`)}
        ${button("room_release","Leave alone","plain",`data-id="${id}"`)}</div></section>`).join("")}`;
  }
  standby() {
    const testing = this.p.state.effects?.testing;
    return `${this.status()}<details class="space" id="room-setup" ${testing ? "open" : ""}><summary>Rooms, looks & rehearsal</summary>
      ${testing ? `<p>Testing · restores automatically after 15 seconds</p>
        <div class="row space">${button("room_screen","Guest screen link")}${button("room_stop_test","Stop & restore","danger")}</div>` :
      `${button("room_open","Set up rooms","space")}
      <label class="space">Test a saved look and a short countdown<select id="test-look">
        ${this.p.music.options({"":"Screen only", ...Object.fromEntries(Object.keys(this.p.state.rooms?.looks || {}).map(k=>[k,k]))},"")}</select></label>
      <div class="row space">${button("room_test_screen","Prepare rehearsal screen")}
      ${button("room_test","Rehearse in room")}</div>`}</details>`;
  }
  date(at) {
    return new Date(at * 1000).toLocaleString("en-GB",{timeZone:this.p.ha.config.time_zone,
      dateStyle:"medium",timeStyle:"short"});
  }
  live(live) {
    const p = this.p, e = p.state.effects;
    const rank = m => m.status === "running" ? 0 : m.showing || m.routing || m.status === "held" ||
      live.prompts?.some(item => item.cue === m.id) ? 1 : m.status === "pending" ? 2 : 3;
    const active = (live.cues || []).filter(m => !["skipped","stopped","fired"].includes(m.status))
      .sort((a,b) => rank(a) - rank(b));
    const cards = active.map(m => {
      const prompt = live.prompts?.find(item => item.cue === m.id);
      const b = (action,label,style="") => button("room_cue",label,style,`data-id="${m.id}" data-choice="${action}"`);
      const status = ({held:"On hold",pending:m.showing ? "Counting down" : m.routing ? "Input lead-in" :
        prompt ? "Coming up" : "Scheduled",ready:"Ready",waiting:"Waiting for activity",
        running:"Running",missed:"Missed · choose a new time"})[m.status];
      return `<section role="status" ${prompt ? `tabindex="-1" id="decision-${prompt.id}"` : ""}>
        <div class="eyebrow">${status}${m.at ? ` · ${this.date(m.at)}` : ""}</div>
        <h3>${escapeText(m.name)} ${m.showing ? `<span data-count="${m.at}"></span>` : ""}</h3>
        <div class="row space">${m.status === "running" ? b("stop","Stop & restore","danger grow") :
          `${m.status === "missed" ? "" : (m.status === "held" ? "" : b("hold","Hold")) +
            b("go","Go now","primary") + b("skip","Skip")}${b("reschedule","Reschedule")}`}</div></section>`;
    });
    const tools = p.state.admin ? `${this.status()}<details id="live-rooms"><summary>Room controls & guest screen</summary>
      <div class="row space">${button("room_screen","Guest screen link")}
      ${e?.stopped ? button("room_resume","Resume room changes") : button("room_restore","Stop room changes & restore","danger")}</div></details>` : "";
    const split = Math.max(1,active.filter(m => rank(m) < 2).length);
    return cards.slice(0,split).join("") + (cards.length > split ?
      `<details id="more-cues"><summary>More moments · ${cards.length-split}</summary>${cards.slice(split).join("")}</details>` : "") +
      (e?.stopped ? "<p class='warning'>Automatic room changes paused.</p>" : "") + tools;
  }
  clock() {
    for (const el of this.p.body.querySelectorAll("[data-count]")) {
      el.textContent = Math.max(0,Number(el.dataset.count) - Math.floor(Date.now()/1000 + this.p.offset));
    }
  }
  async action({action,id,choice}) {
    const p = this.p, op = action.slice(5), live = p.state.live;
    p.error("");
    if (op === "cue") {
      const cmd = {op:"cue",action:choice,session:live.session,cue:id};
      if (choice === "reschedule") {
        const m = live.cues.find(m=>m.id===id);
        cmd.time = prompt("Next local time (HH:MM)",m.time || "00:00");
        if (!cmd.time) return;
        const revision = p.state.revision;
        try {
          const result = await p.ha.callWS({type:"ha_party/check_time",command:{...cmd,revision}});
          if (p.state?.revision !== revision || p.state.live?.session !== cmd.session) return p.error("Check the latest schedule.");
          cmd.at = result.at;
          if (!confirm([`Use ${this.date(cmd.at)}? ${m.auto ? "Runs automatically." : "Ask first."}`,
            ...result.warnings].join("\n"))) return;
        } catch (err) { return p.error(err.message || "Check the new time."); }
      }
      return p.send(cmd);
    }
    if (!p.state.admin) return;
    const get = selector => p.body.querySelector(selector);
    try {
      if (op === "recipe") {
        if (p.draft.moments.length >= 40) throw Error("Up to 40 moments.");
        p.remember();
        const countdown = id === "Countdown";
        p.draft.moments.push({name:id === "Cake" ? "Cake time" : id, trigger:countdown ? "clock" : "tap",
          time:countdown ? "00:00" : "", duration:30, auto:countdown, remind:countdown ? 5 : 0,
          display:countdown ? 10 : 0, message:countdown ? "Happy New Year!" : id === "Cake" ? "Happy birthday!" : "Cheers!"});
        p.render();
        return p.focusRow("moments",p.draft.moments.length-1);
      }
      if (op === "open") {
        this.revision = p.state.revision;
        this.draft = structuredClone(p.state.rooms || {devices:{},looks:{}});
        const looks = this.draft.looks;
        if (!Object.keys(looks).length) for (const k of ["Welcome","Dinner","Game on","Dance floor","Wind down"]) looks[k] = {};
        this.selected = Object.keys(looks)[0];
        p.top();
      } else if (op === "cancel") this.reset();
      else if (op === "add") {
        const entity = get("#device-choice").value;
        if (!entity) return;
        this.draft.devices[entity] ??= {name:p.ha.states[entity].attributes.friendly_name || entity,
          room:"",limit:255,fixed:false};
        p.render();
        const details = p.shadowRoot.getElementById(`map-${entity}`);
        details.open = true;
        return details.scrollIntoView({block:"nearest"});
      } else if (op === "unmap") {
        if (!confirm("Remove this device from all looks?")) return;
        delete this.draft.devices[id];
        for (const look of Object.values(this.draft.looks)) delete look[id];
      } else if (op === "new") {
        const key = prompt("Name this look")?.trim();
        if (!key) return;
        if (key in this.draft.looks) throw Error("Choose a different name.");
        this.draft.looks[this.selected=key] = {};
      } else if (op === "delete") {
        delete this.draft.looks[this.selected];
        this.selected = Object.keys(this.draft.looks)[0];
      } else if (op === "scene") {
        const values = await this.call("scene",{scene:get("#scene-choice").value});
        Object.assign(this.draft.looks[this.selected], values);
      } else if (op === "save") {
        if (!get("form").reportValidity()) return;
        const result = await this.call("save",{rooms:this.draft});
        this.reset();
        if (result.revision >= p.state.revision) p.receive(result);
      } else if (op === "test") {
        const look = get("#test-look").value, revision = p.state.revision;
        const {devices} = await this.call("test",{look});
        if (!confirm(`Run a 15-second rehearsal and restore?\nGuest screen countdown\n${devices.join("\n")}`)) return;
        await this.call("test",{look,confirm:devices,revision});
      } else if (op === "screen" || op === "test_screen") {
        const {key} = await this.call(op);
        prompt(op === "test_screen" ? "Open this test-only link before starting rehearsal." :
          "Open this read-only link on a guest browser for this session. Copy again after refresh.",
          `${location.origin}/api/ha_party/screen#${key}`);
        return;
      } else if (op === "restore") {
        if (confirm("Stop automatic room changes for tonight and restore controlled devices?"))
          await this.call(op,{session:live.session});
      } else if (op === "resume") {
        if (confirm("Apply the current looks using the room’s present settings as a new baseline?"))
          await this.call(op,{session:live.session});
      } else if (["retry","release","stop_test"].includes(op)) await this.call(op,{entity:id});
      p.render();
    } catch (err) { p.error(err.message || "Check room settings."); }
  }
}

if (!customElements.get("ha-party-panel")) customElements.define("ha-party-panel", PartyPanel);
