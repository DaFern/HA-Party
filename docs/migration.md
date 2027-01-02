# From a one-off party to reusable plans

The reference setup combined an event director, a radio host, games and
device-specific automations. HA Party starts with the reusable scheduling
rules. It does not import an existing installation. Keep the original setup
available until the features you rely on have been rehearsed.

## Available in 0.7.0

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
and optional Companion App destinations once per workspace. The optional
[DJ studio](../README.md#optional-dj-studio) prepares versioned recordings
for browser or Music Assistant playback. Rebuild the cue sheet from your actual plan. Select
the original voice and delivery options only if your provider supports them.
Test an audition, an interrupted batch and one replacement take first.
Rehearse a quiet round, late arrival, departure, tie, track change and
restart with the provider offline. Verify actual sound, browser permissions
and timing on the intended device before depending on this output.

## Music Assistant rehearsal

Start with [Use what’s playing](../README.md#optional-music-assistant)
on a test group. Check the current queue, three unequal levels, limits and
one group announcement. Listen in every room. Try a manual volume change,
an unavailable room, targeted sound check and rejoin. Remove a room, reconnect
and restart; only deliberately selected rooms should play. Check timing on
the actual group and verify the local signed fetch works on your network.

Scan the Party guest QR on another phone. Add one request during a paused
round, switch straight to another paused activity and finish. Check that
playback returns at its position where supported, with the request queued
once. Test an already paused queue, source change, restart and End during a
round. Check both end choices with a disposable playlist. Also start a
timer-only party with MA offline. The adapter uses Home Assistant's MA
client and player cache; incompatible versions or missing server permissions
can disable individual controls.

## Game rehearsal

Use [private packs](../README.md#private-question-packs) with fictional
answers and short test tones. Use different devices to import and play.
Check readiness with one clip missing. Start a short quiz with two hosts;
inspect panel responses before reveal and verify no future prompts, answers
or track titles. Pause during writing, restart in a test environment and
resume. Award a point, reconnect, then check the score and undo it.

While a question is open, edit tonight's upcoming activities, move a
duplicate, change a duration and undo. Compare the question, scores,
activity deadline and next scheduled moment on both panels. Try a tie,
a tiebreak and an unscored activity. In a music round, replay a clip on
the group, skip the missing clip and verify request continuity and room
levels after finishing. End and reopen the plan with no scores or used
questions. Pack imports are separate from saved plans; keep originals
private and outside the repository.

## Room and finale rehearsal

Recreate [room looks](../README.md#rooms-and-guest-screens) locally. Check fixed
brightness and caps first, including values copied from scenes. Start with
the screen-only rehearsal. Then confirm a single look's device list and check
each input, white temperature and restoration. Change one light manually
during rehearsal; it should stay as adjusted. Check that an offline TV
doesn't block other steps.

In a disposable plan, try a manual cake cue, a quiz question on a separate
guest browser and a toast tied to finishing a game. Remove lighting or
inputs one at a time. Switch directly between two TV activities. Check that
answers never appear on the guest screen. Test **Hold**, **Reschedule**,
two simultaneous **Go now** taps, **Stop & restore** and a disconnected
receiver. Reconnect and retry only that device; listen for duplicate speech.

Use a new **Countdown** rather than a simple reminder. Verify tomorrow's
date, measure input switching and announcement latency, and adjust leads.
On a test installation, restart during the lead-in and confirm **Missed**,
no replay and paused room control. Check lights and inputs before resuming.

## Rehearsal and cutover

Use fictional content first. Start a short party, switch activities, let one
overrun, reconnect a second panel and check a moment across midnight. Rehearse
restart recovery on a test installation. Try two different host accounts and
test both phones. Confirm one group arrival, queue a welcome and mark someone
left. Check the welcome event when the activity finishes. Race two answers to
one timer, check clearing and follow a stale link. Remove a co-host while their
panel is open and confirm access ends. Before enabling device control,
check the target room, volume restoration and manual overrides. Give
only one system control of a device or timed cue at a time. To roll back, end
the test session and return control to the original setup.

Keep household names, device IDs, recordings, media libraries and quiz banks
out of the repository. Back up local plans before removing the integration.
