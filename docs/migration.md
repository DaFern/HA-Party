# From a one-off party to reusable plans

The reference setup combined an event director, a radio host, games and
device-specific automations. HA Party starts with the reusable scheduling
rules. It does not import an existing installation. Keep the original setup
available until the features you rely on have been rehearsed.

## Available in 0.3.0

Recreate each occasion as a saved plan. Use activities for things the host
chooses to start and moments for things that happen at a particular clock
time. For example, **Cake** could be a 15-minute activity, with **Gather for
candles** as a 19:00 moment. A games night can leave the moments list empty.

The Director applies commands to a copy of the workspace. The host serialises
updates, checks revisions, saves and verifies the result, then publishes events
and panel updates. It schedules only the next deadline. Saved plans are separate
from the current run's pace, priorities, progress and absolute deadlines.
Duplicate a plan to adapt it for another occasion. Each live run has a separate
line-up with stable activity IDs. Edit tonight and its undo affect that line-up
without moving a deadline, re-firing a moment or replacing the saved plan.
Existing 0.1.0 sessions convert their positional progress to IDs on first wake.

Guest lists belong to plans, while attendance, walk-ins, pending decisions
and welcome history belong to one run. Administrators choose co-host accounts
and optional Companion App destinations once per workspace. Use a `welcome`
event listener if audio is needed. The built-in DJ is still planned.

## Proposed next stages

1. **Radio host and studio.** Make presenter, voice and delivery style selectable.
   Audition voices, edit scripts, generate only missing takes, resume interrupted
   batches, review, regenerate and publish selected takes with revision checks.
   Keep drafts and playback private. Use separate speech and style fields when
   supported; never read directions aloud. Trigger links from real events and
   track changes, respect quiet periods and remember which jokes have aired.
2. **Music and announcements.** Select a Music Assistant group and inspect its
   current members and queue at runtime. Respect manual membership changes,
   guest requests and individual volumes. Make announcement gain configurable.
   Use group announcements for short links. For exclusive activities, pause
   only playing audio and resume only what the activity paused, checking for
   an intervening source change. Test member dropout and recovery separately
   from media retrieval: a successful fetch does not prove sound was heard.
3. **Games.** Add optional activity-specific controllers for scoring, ties,
   undo, rounds, answer reveals and private user-supplied media. Keep answers
   server-side until reveal, including for participating hosts. Keep game audio
   separate from the guest queue. Informal games can stay as simple timers.
4. **Room effects and special occasions.** Map optional scenes, lighting limits,
   displays and input routing per installation. Make countdowns and other timed
   programmes opt-in, with a clock rehearsal and a way to cancel. A generic
   moment is not a calibrated audio cue.

## Rehearsal and cutover

Use fictional content first. Start a short party, switch activities, let one
overrun, reconnect a second panel and check a moment across midnight. Rehearse
restart recovery on a test installation. Try two different host accounts and
test both phones. Confirm one group arrival, queue a welcome and mark someone
left. Check the welcome event when the activity finishes. Race two answers to
one timer, check clearing and follow a stale link. Remove a co-host while their
panel is open and confirm access ends. Before enabling any future device
adapter, check the target room, volume restoration and manual overrides. Give
only one system control of a device or timed cue at a time. To roll back, end
the test session and return control to the original setup.

Keep household names, device IDs, recordings, media libraries and quiz banks
out of the repository. Back up local plans before removing the integration.
