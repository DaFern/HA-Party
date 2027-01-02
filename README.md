# HA Party

Plan a party once and host it from the Home Assistant sidebar. Start with **Birthday**,
**Games night**, **New Year’s Eve** or a **Blank party**. Pick activities as you go.
The timer tells you when time is up; the host decides when to move on.

**0.7.0 · Rooms, guest screens & special moments** — one live party at a time. Administrators
build plans, invite hosts and optionally prepare a personalised radio show.
Share check-in and timer decisions from the panel or the Home Assistant
Companion App. Keep a live Music Assistant queue across activities and route
the DJ to party speakers. Turn any timer into a scoreboard, quiz or music
round in **Settings**. Lights, TV inputs, a guest screen and special moments
are optional. See the [rehearsal guide](docs/migration.md) before using real equipment.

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

Upgrading from an earlier version? Back up your setup, replace the integration folder,
restart Core and refresh any open panels. Existing plans and the active timer
gain missing IDs automatically. The DJ starts disabled.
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

## Games, quizzes and scoring

For a game with your own rules, choose **Settings → Game → Scoreboard** on
an activity. Choose **Individual** or **Team**. Start the party and tap that
activity, then add names and tap **+1**. Leave **Timer only** selected for
a casual activity. Neither needs a question pack or Music Assistant.

### Private question packs

Before editing a plan, open **Private question packs** on the standby
screen. Import a UTF-8 JSON file with a neutral name and 1–200 items. These
are the two file shapes (replace the placeholders with your own material):

```json
{"name":"Set A","kind":"quiz","items":[{"question":"Your prompt","answer":"Your answer"}]}
```

```json
{"name":"Set B","kind":"music","items":[{"artist":"Artist name","title":"Track name"}]}
```

Use one file per pack, up to 250 KB, 400 printable characters per field
and 32 packs per workspace. A music pack takes your own excerpts separately:
select **1.wav** for the first item, **2.wav** for the second and so on,
then **Attach clips**. Select several at once or replace specific numbers.
Use 16-bit PCM WAV, mono or stereo, 8–48 kHz, up to 30 seconds and 1.5 MB
each (e.g. mono 22.05 kHz). Each upload is saved independently. **Check
without spoilers** validates stored clips and reports missing numbers.
Use a separate importer if you're playing along: the original file and its
upload contain the answers. Other panels only receive pack summaries.

Packs are shared by reference across plans. Changes to attached clips
apply to all linked plans. Finish the party before changing packs. Detach
a pack from all plans before removing it. Keep your own originals: there's
no download of the answer bank from the panel. Backups may include packs.

### Run a round

1. Under **Settings → Game**, choose **Quiz** or **Music round**, then
   the pack, normal and short round counts, questions per round, answer
   seconds and optional writing seconds. Normal pace must fit the pack.
   Short pace reduces the round count. At activity start, unused items
   come first in file order; previously used items can recur if needed.
2. Tap **First question** when ready. **Pause** freezes the question clock,
   including writing time; the activity timer and scheduled moments keep
   running. **Repeat question** resets the question clock. **Pens down**
   never reveals or advances automatically. **Skip question** moves on
   without showing that answer. Only **Reveal answers** releases the
   current answer to hosts. A restart restores progress without replaying audio.
3. Music rounds request a pause of party music and silence the DJ. Use
   **Play / replay here** on the host device or **Play / replay in rooms**
   with [Music Assistant](#optional-music-assistant). The latter needs the
   same announcement settings and internal URL as DJ playback. Clip audio
   is rebuilt without file tags and sent outside the queue. Buffered room
   audio may finish after a skip. If unavailable, play locally or skip.
4. **No scoring** hides the board. Otherwise add players or teams as they
   arrive, up to 64. After revealing, tap once per correct answer. Music
   awards artist and title independently (0–10 each, zero disables a part).
   **Undo point** reverses the most recent award, up to 200 awards.
5. Choose **See results** after the last answer. Finish with joint winners
   or choose **Tiebreak** to lock earlier points and restrict scoring to
   the leaders. Use a spare unseen question or ask your own and tap **+1**
   if the pack is exhausted. **Finish** saves that activity's scores in
   **Results tonight**. Replaying starts a fresh board; finishing again
   replaces that result. **End party** clears results and question history.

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
- A welcome emits an event and can cue the optional DJ. The panel
  works without a DJ or phone. Ignored arrivals stay quiet and unconfirmed
  suggestions leave attendance unchanged.

### Shared decisions

Open **Co-hosts & notifications** as an administrator. Invite only trusted
adults with active Home Assistant accounts. Invitations apply across this
workspace's live parties until removed. The sidebar entry is visible to
other users, but only hosts can read party data. Non-admin hosts see the
current activity, timer, live questions, revealed answers, scores, attendance,
queued welcomes, special moments and open decisions.
They can manage attendance, run and reschedule moments, and answer decisions.
Only administrators edit plans, room mappings and hosts.
An administrator remains an administrator.

Choose **Panel only**, **Important decisions** (arrivals, moments and expired timers)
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

## Optional Music Assistant

Leave **Music & rooms** off for a timer-only party. For music, add Home
Assistant's Music Assistant integration first. In the party editor:

1. Choose **Use what’s playing** and an existing group or independent player.
   This leaves the queue alone. **Start a playlist** instead takes a playlist
   name or MA playlist URI and **replaces that queue once at Start**. Choose
   whether to stop party-started playback at the end. Check the summary on
   the saved party before starting.
2. Leave **Keep current levels** on, or set individual start levels under
   **Advanced → Room presets**. A blank start level leaves that room alone.
   Presets apply once to existing members, never on reconnect. A limit caps
   party commands, not the physical volume knob. If a room is already over
   its limit, turn it down before checking sound or announcing.
3. For speaker announcements and sound checks, set **Announcement volume
   strategy** to **None** for participating players in Music Assistant so it
   won't apply a second gain. HA Party checks this setting before sending.
   Set an optional relative boost per room: a 40% boost takes 20 to 28,
   capped at the room limit. Choose **Check sound** to send a short test tone
   to that room. For fixed members, check the individual player separately
   in MA. Listen and mark **Heard it** or **Silent**. These are local
   reminders for this panel. A successful fetch cannot confirm audible sound.
4. Tick **Send live DJ to party speakers** to route published cues and approved
   one-offs through one MA group announcement. Timing follows that player.
   Auditions and previews remain on your device. Speaker playback needs an
   internal Home Assistant URL reachable from MA. Devices may briefly pause
   music during speech; actual synchronisation depends on the group. HA Party
   restores temporary gains only on rooms still reporting the applied level.
   Check levels after lost connections, unexpected shutdowns or failed restores.
5. In each activity's **Settings**, **Keep music** leaves normal cue timing
   in place. **Speak over music** releases the introduction immediately.
   **Pause for activity** pauses a playing queue until you leave the last
   consecutive exclusive activity. DJ quiet settings still take precedence.

During the party, administrators can expand **Now playing** to pause or
resume, change a single level or add/remove rooms on supported dynamic
groups. Set **Join at** before adding a quieter room. For synchronised
announcements choose a dedicated MA group, not an ad-hoc sync leader.
A room busy elsewhere may need releasing in MA first. **Rejoin**
disconnects and reconnects just the chosen member. Membership comes from
MA; HA Party never rebuilds the group or silently re-adds a removed room.
When a speaker drops out, check it again after it reconnects.

For guest requests, configure the **Party** plugin on the same MA server,
enable guest access and select the party queue. Tap **Share requests** to
show a locally generated QR or copy the guest link. The link grants guest
access: share it only with guests. Closing the code or ending HA Party does
not revoke access in MA. MA manages expiry and network reachability.

Exclusive playback uses queue pause/play, never a queue snapshot. Requests
can still be added. Position recovery depends on the player. A source or
item change, manual takeover, missing confirmation or restart can disarm
automatic control; check **Now playing** and resume manually if necessary.
Ending the party never resumes paused music. Optional stop applies only to
recognised playback from a playlist started by this run. No playlist,
room preset or pause command is replayed on restart. If MA is missing,
the timer and party controls still work.

## Optional DJ studio

Save a **Birthday** party, then choose **DJ studio** next to it. Try **Radio
show**, give the show and presenter names, and select **Warm radio host**.
For a quieter party, choose **Announcements only**, or leave **No DJ** set.

1. Under **Advanced**, select a configured Home Assistant TTS entity (including
   a compatible Gemini voice), or leave **Uploads only** selected. Choose a
   language and try **Audition here** with different voices. This uses the same
   sample each time. Review the provider request before accepting a possible
   charge. Delivery and pronunciation guidance go in a separate style option
   only when supported. The language setting selects speech, not translation.
2. In **Show notes**, optionally add a spoken running joke and follow-up.
   House rules and topics to avoid are private reminders for your review.
   Tick activities that need silence. **Save presenter** to refresh the cue
   sheet. English scripts are proposed locally from the plan and personality;
   the optional AI voice comes from your chosen engine.
3. Review **Running order**. Expand a cue to **Edit words**. Write only what
   should be heard. Personal welcomes use consenting guests' public details.
   Never put private information, answers or directions in spoken fields or
   uploads. The host is responsible for checking the actual recording.
4. **Prepare missing** lists the proposed requests, including words, engine
   and options. Check what may leave your home. **Generate** processes one
   cue at a time. **Pause after this take**, or reopen after interruption and
   use **Prepare missing** again: matching saved takes are skipped, even if
   not yet approved. Check the last unfinished request before retrying;
   a provider may charge even when no result arrives.
5. Alternatively, upload a private MP3, WAV or Ogg file (up to 1.5 MB per
   take). **Listen** compares takes on this device. Use **Retake** on a single
   cue, **Approve** the preferred version, then **Publish approved**. Keep up
   to six takes per cue; discard unused takes to make room. Keep clips under
   50 seconds. A failed retake leaves the published version playable.

Changing the spoken draft preserves the last publication until replacement.
Changing the underlying cue, such as renaming an activity, withdraws its
publication for review. Removing activities, moments, guest consent or joke
lines retires those cues and their takes. Duplicates copy presenter settings,
not recordings. Plan deletion removes associated takes. Keep your originals.
Audio stays in private Home Assistant storage, accessible to administrators;
the panel uses authenticated WebSocket transfers. Speaker output grants
MA a signed, short-lived local URL for the current clip only.
Backups may contain private content. Your TTS provider's own policies apply.

### Live sound

With party speaker output off, expand the DJ strip. Choose **Listen here** on one
administrator device, allow browser audio and keep the panel connected.
One panel can claim each cue; claims expire after 55 seconds. Re-enable
output after reconnecting. Browser output needs
a connection to Home Assistant but published clips need no internet or TTS.

- **On air** includes optional links. **Essentials** drops queued chatter.
  **Quiet** stops speech and discards the queue. Quiet activities defer
  welcomes; leaving removes a guest's pending welcome.
- For browser output, a player selected under **Advanced** supplies track
  changes for timing only. **Play next** releases a waiting cue or
  requests an unused link while socialising. Without a player, event cues
  play at the next gap and optional links are manual. Use **Skip link**
  or **Stop speaking** as needed. Stop revokes speaker fetches; already
  buffered audio can finish. Unconfirmed clips aren't automatically retried.
- **Confirm tie** during a game cues a tiebreak line. **Sign off** cues
  the closing before you end. Missing recordings may prompt a manual
  announcement. A generic welcome can cover walk-ins or missing names.
- Only **Say something** can request fresh speech during a party. Review
  the provider request, listen privately, then confirm sending the preview
  to the on-air output. The single-use preview expires after two minutes.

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

## Rooms and guest screens

From standby, open **Rooms, looks & rehearsal → Set up rooms**. Map individual
dimmable lights and powered TVs or receivers. Give them friendly names and
set each light's maximum brightness in the 1–255 range. For a light that
needs one exact brightness, tick **Always use this level** before saving.
The fixed level or cap applies even to restoration. A light previously off
returns to off. Use individual lights, not groups.

Edit **Welcome**, **Dinner**, **Game on**, **Dance floor** and **Wind down**
or make your own look. Start with **Leave alone** and opt devices in.
Choose steady brightness, optional white temperature in kelvin, and inputs
or apps exposed in a player's source list. For example, a **Games console**
look might select two different HDMI inputs on the receiver and TV. Save
mappings before copying lights from a local Home Assistant scene. This copies
compatible steady white light settings once; it never activates the scene.
Opaque scenes, flashing effects and mixed-device scenes are unsupported.

Pick a party look in the editor. Activity and moment looks override individual
devices; omitted devices keep the underlying look. Skip the lights or inputs
independently. Starting an activity applies its look and guest message together.
If an input is missing, continue by hand. **Retry this device** only reconciles
that device against the current look or pending restoration. **Leave alone**
releases it. Manual changes detected after a confirmed write take priority.
Check the device yourself after any unconfirmed write.

**Guest screen:** open **Room controls & guest screen → Guest screen link**
and transfer the link to a browser on the TV or on its connected computer.
Use a guest browser, never mirror a host panel. The link grants read-only
access without signing into Home Assistant; share it only with intended viewers.
It expires at party end or restart. Reopen the original link after refreshing.
The screen shows only explicit guest messages, countdowns and optionally the
current quiz question (**Settings → Show question on guest screen**).
Music rounds show a neutral listening prompt. Answers stay off the screen
even after reveal. Input selection does not launch a URL on the TV.

## Special moments

- **Cake:** add the recipe, choose a look, edit the message and optionally
  cue a recording prepared and published in the DJ studio. **When I tap**
  waits for **Go now**. No mapped devices or DJ are required.
- **Toast:** choose **When an activity finishes** or **When an activity
  starts**, select the activity and use **Ask me first**. The link follows
  the activity when you reorder it. The host can hold or skip the cue.
- **Countdown:** set **At a local time → Run on time**. Choose the reminder
  in minutes, screen countdown in seconds, input switching lead before the
  countdown, and DJ lead before the finale. For example, a 10-second countdown
  with 5 seconds of input lead selects inputs 15 seconds before midnight.
  Set a lead to zero to remove it. Clear the message or recording choice
  independently. Give the look a duration, or use zero for manual stop.
  Measure timing on your equipment: these offsets cannot guarantee frame
  synchronisation. Quiet activities and DJ modes still apply.

**Preview** checks the timeline without calling devices. **Start party**
shows dates and warnings, including overlaps, passed times and offline targets.
For a separate 15-second test, choose **Prepare rehearsal screen** on standby,
open its link on the guest display, select a saved look and choose **Rehearse
in room**. Confirm the device list. This uses a short test countdown, restores
confirmed changes and never advances the plan or sends guest notifications.

Both hosts see **Hold**, **Go now**, **Reschedule**, **Skip** and, during
a moment, **Stop & restore**. The first accepted decision wins. Rescheduling
changes this run only. A new running moment replaces the previous one.
Stopping returns to the current activity or party look. Ending cancels pending
steps and restores controlled devices. Already delivered speech may finish
on the speaker. A device retry never replays speech or fires another event.

### Clock times and recovery

Each time you start, HA Party finds
the next occurrence of each clock time in Home Assistant's time zone. Starting
at 23:30 schedules 00:00 for the following day. A nonexistent local time skips to its next valid occurrence;
a repeated time fires only once.

Home Assistant runs timers even with the panel closed. The panel shows the
next cue and additional moments below it. Old **Simple scheduled reminder**
entries retain their one-minute grace period, including after restart. Use
the **Countdown** recipe for a timed finale. After restart a programme whose
lead-in or start was reached is marked **Missed** and requires a new time.
Running sequences stop. Room ownership is deliberately forgotten: check
devices manually, then **Resume room changes** to apply the current looks
against a fresh baseline. An expired activity comes back with a time-up prompt.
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
| `moment` | `name`, `at` (Unix seconds; scheduled for simple reminders, actual start for programmes), `cue` (programmes only) |
| `welcome` | `guests` (consenting guests' `name`, `pronunciation`, `line`), `generic` (count of others) |

For example, a `moment` named `Light the candles` can trigger an existing scene.
Ending the party emits only
`party_ended`, even if an activity is running.

## Development checks

From the repository root:

```sh
python -m unittest discover -s tests -v
node --check custom_components/ha_party/panel.js
```

The Director tests require Python 3.11+ with time zone data. The component tests
also require Home Assistant Core (tested with 2026.12.2 on Python 3.14)
and the integration's `segno==1.6.6` dependency; they
skip if Core is absent. They use Core's panel registration, WebSocket handlers
and event bus, with in-memory storage, simulated TTS, playback clients,
phone registrations, notification services, MA players, lights, TV inputs,
guest screen requests and a mock HTTP server.

Open [`tests/panel.html`](tests/panel.html) locally in Chromium. The fixture
uses a simulated connection and reports `PASS: 320px and 1000px` after exercising
the catalogue, editor, guest groups, co-host controls, preview, live edits, undo and
incoming updates, private auditions, paused batches, simulated live playback,
pack readiness, game setup, writing time, reveal, score correction, room
setup, rehearsal, recipes and shared moment controls.
No frontend build is required.
