# HA Party

Plan a party once and host it from the Home Assistant sidebar. Start with **Birthday**,
**Games night**, **New Year’s Eve** or a **Blank party**. Pick activities as you go.
The timer tells you when time is up; the host decides when to move on.

**0.3.0 · Guests and co-hosts** — one live party at a time. Administrators
build the plan and invite hosts. Share check-in and timer decisions from
the panel or the Home Assistant Companion App. The DJ,
interactive games, music and lighting are
[planned separately](docs/migration.md). The example activities are timers;
choosing *Karaoke* won't start a player.

## Manual installation

Target: Home Assistant Core 2026.12.2 with the standard frontend.

1. Copy the entire [`custom_components/ha_party`](custom_components/ha_party)
   folder into `custom_components` in your Home Assistant configuration directory.
   Check that `custom_components/ha_party/manifest.json` exists.
2. Restart Home Assistant. A YAML reload does not load new integration code.
3. As an administrator, open **Settings → Devices & services → Add integration**,
   search for **HA Party** and confirm setup.
4. Open **HA Party** in the sidebar (`/ha-party`). No dashboard resources, YAML,
   cloud accounts or audio devices are required.

Upgrading from 0.1.0 or 0.2.0? Back up your setup, replace the integration folder,
restart Core and refresh any open panels. Existing plans and the active timer
gain any missing activity IDs and an empty guest list automatically.
No need to remove the integration.

## Build your line-up

Try **Games night → Save party → Duplicate**. Call the copy **Summer picnic**.
Remove Board games and use **+ Add activity** to find **Scavenger hunt**.
Choose **Custom activity** for something completely new: a name is enough.

- Search by name, description or equipment. Each starter is a timer with
  suggested lengths. Use **Settings** on an activity to change its priority
  and durations. **Party defaults** sets the values for new custom timers and
  **Use party defaults** resets just the selected card.
- Drag the grip or use the up/down arrows to reorder. Duplicate a card for a
  second round, rename it and give it its own settings. **Undo** reverses draft
  changes before you save.
- **Preview** shows the host screen without starting anything. The estimate
  includes changeovers (five minutes by default) and flags scheduled moments
  that may overlap if you start now. These are approximate wall-clock estimates,
  not enforced breaks. Set the pace in the library before editing.

## Guests and co-hosts

**Guests are optional.** In the editor, expand **Guests**, paste names (one
per line or comma-separated), optionally enter a group and tap **Add guests**.
Tap a name to edit. Save up to 200 guests per plan. Duplicating a party or
saving tonight as a new plan copies the original guest list and preferences,
including private notes, but no walk-ins, attendance or outstanding decisions.

- Welcome events default to a generic count. Check **Permission to use name
  on air** only with consent. This also allows the name in phone prompts.
  Pronunciation and the welcome line are for public use. Private notes are
  for administrators only; they aren't sent to phones, co-hosts or events.
- A presence entity is optional. Pick a `person`, `device_tracker` or
  `binary_sensor`. A transition to home/on from a known away/off state
  suggests an arrival; it never checks anyone in or announces them. Dismiss
  false detections in the panel. Repeated hints are suppressed for ten minutes.
- During a party, open **Here · Expected** below the activities to check in
  individuals or a group, add a **Walk-in**, mark someone **Left** or bring
  them **Back**. Guests need no account or phone. **Undo attendance** reverses
  the last attendance change, not a welcome already issued. Returns are quiet.
- Check-in updates the count immediately. Nearby check-ins are grouped for
  ten seconds before phone delivery; presence suggestions group separately.
  Choose **Welcome now**, **After this activity** (while playing), or
  **Quiet check-in**. On a suggestion these choices also confirm attendance.
  Cancel individual queued welcomes in the panel. Departures cancel them too,
  even if undone. Only remaining guests are included at the handover.
- A welcome emits an event; audio needs a separate listener. The panel
  works without a DJ or phone. Ignored arrivals stay quiet and unconfirmed
  suggestions leave attendance unchanged.

### Shared decisions

Open **Co-hosts & notifications** as an administrator. Invite only trusted
adults with active Home Assistant accounts. Invitations apply across this
workspace's live parties until removed. The sidebar entry is visible to
other users, but only hosts can read party data. Non-admin hosts see the
current activity, timer, attendance, queued welcomes and open decisions.
They can manage attendance and answer decisions, not edit plans or hosts.
An administrator remains an administrator.

Choose **Panel only**, **Important decisions** (arrivals and expired timers)
or **All prompts** (also five-minute warnings). For phone delivery, select
a Companion App phone registered to that account and use **Test saved phone**.
Add yourself for alerts too. Ambiguous or missing phone destinations are
excluded. Push delivery can depend on external services and device settings.

Tap a notification to open the decision in `/ha-party`, or use its buttons.
The panel includes all options when the phone only shows three. HA Party
checks the responding account against the intended recipient and registration.
An unverifiable reply can't change the party; use the signed-in panel.
The first valid answer wins across devices. Matching notifications are
cleared where supported. An old link shows **Already handled or expired**.
Warnings expire at the deadline and are replaced by a time-up decision;
other decisions expire after ten minutes. Ignoring a timer leaves the game
running. A timing hint includes changeovers before the next scheduled moment.
Restarting restores pending decisions without replaying delivered alerts.

## Host a party

- Choose a starting point, give the party a name and add any activities or
  moments. You can save up to 32 plans with 40 activities and 40 moments each.
- Give each activity a **Normal** and **Short** length (1–720 minutes). Mark
  important ones **Must play** to see the remaining time commitment. This is a
  planning aid, not an enforced order.
- Choose a pace and tap **Start party**. You start in **Socialising**. Pick a
  tile to begin. Changing pace affects the next activity. Switching directly to
  another tile asks you to finish the current activity first.
- **Finish** marks an activity done, **Skip** marks it skipped. Both return you
  to socialising. Tap any completed or skipped tile to play it again. Adjust
  session priorities in **Schedule & priorities**.
- Rain halfway through the picnic? Open **Edit tonight**, swap the hunt for
  Charades and tap **Apply tonight**. Your original plan, running timer and
  scheduled moments stay intact. You can move the running activity; finish it
  before renaming, removing or changing its settings.
- **Undo line-up edit** restores the previous line-up until another activity
  starts, finishes, is skipped or has its priority changed. It never rewinds
  the clock. To keep the improvised plan, choose **Schedule & priorities →
  Save as new party** before ending. This copies the activities, settings
  and scheduled times with fresh IDs and no progress.
- Activities longer than five minutes get a five-minute warning. **+10 min**
  adds ten minutes to the deadline or, if overdue, to the current time.
  **Keep playing** clears an expired timer. Nothing ends automatically.
- **End party** cancels remaining timers and returns to your saved plans.
  You can edit or delete plans here. Starting again creates a fresh session.

### Scheduled moments and recovery

A moment is a one-off reminder and event. Each time you start, HA Party finds
the next occurrence of each clock time in Home Assistant's time zone. Starting
at 23:30 schedules 00:00 for the following day. A moment in the current minute
fires immediately. A nonexistent local time skips to its next valid occurrence;
a repeated time fires only once.

Home Assistant runs timers even with the panel closed. The panel shows the
latest called moment and the full schedule under **Schedule & priorities**.
On restart, moments less than a minute late can still fire; older ones are
marked **Missed**. An expired activity comes back with a time-up prompt.
The integration records each outcome before sending its event, so an interruption
between those steps can lose an event rather than repeat it.

Plans and the active session are stored locally using Home Assistant's storage
helper. Removing the integration deletes this workspace. Panels share updates;
edits based on an old revision are rejected. Answers use a single-use decision
ID bound to the session and activity, so an unrelated edit doesn't invalidate them.

### Automation hooks

Listen for `ha_party_event` in **Developer Tools → Events** or use it as an
event trigger. Each event has `kind`, `party` (plan name) and `session` (unique
to this run). Names are visible to event listeners; keep private information
out of them.

| `kind` | Additional fields |
| --- | --- |
| `party_started`, `party_ended` | — |
| `activity_started`, `activity_done`, `activity_skipped` | `name` |
| `five_minutes`, `time_up` | `name` |
| `moment` | `name`, `at` (scheduled Unix time in seconds) |
| `welcome` | `guests` (consenting guests' `name`, `pronunciation`, `line`), `generic` (count of others) |

For example, a `moment` named `Light the candles` can trigger an existing scene.
Apart from optional phone notifications, the integration does not operate devices. Ending the party emits only
`party_ended`, even if an activity is running.

## Development checks

From the repository root:

```sh
python -m unittest discover -s tests -v
node --check custom_components/ha_party/panel.js
```

The Director tests require Python 3.11+ with time zone data. The component tests
also require Home Assistant Core (tested with 2026.12.2 on Python 3.14); they
skip if Core is absent. They use Core's panel registration, WebSocket handlers
and event bus, with in-memory storage, simulated phone registrations and
notification services, and a mock HTTP server.

Open [`tests/panel.html`](tests/panel.html) locally in Chromium. The fixture
uses a simulated connection and reports `PASS: 320px and 1000px` after exercising
the catalogue, editor, guest groups, co-host controls, preview, live edits, undo and
incoming updates. No frontend build is required.
