# Recording checklist: singles

For the person running a first-party recording session. Print it and tick it. The reasons
behind each item are in `FIRST_PARTY_RECORDING_GUIDE.md`. Nothing in this project records
anything by itself: a person does every step.

## Before anyone is filmed

- [ ] Every person who will be in frame has signed the participant consent form, and you hold
      the signed copies. A guardian has signed for anyone under 18.
- [ ] Each form states, separately, what the person agreed to: recording, storage, annotation,
      evaluation, training, commercial use, distribution. Do not assume one includes another.
- [ ] The venue has agreed in writing to filming.
- [ ] Nobody who has not signed can walk into frame: the court is closed off, or the
      neighbouring courts are empty, or spectators are out of the camera's view.
- [ ] You have a session id for today, written as `fp_<year>_<month>_<day>_<court>`.

If any box is unticked, do not record. Footage of a person who has not agreed cannot be made
usable afterwards.

## Camera

- [ ] One fixed camera behind the baseline, on the court's centre line, 3 to 5 m above the
      floor, tilted down. Higher is better.
- [ ] The **whole court is in frame**: all four corners, both baselines and both doubles side
      lines, with a margin of floor around them. Check on the screen, not by eye.
- [ ] The net posts and the top of the net are visible.
- [ ] The camera is on a tripod or a fixed mount, locked. Nobody touches it during a recording.
      No pan, no zoom, no handheld.
- [ ] Resolution 1920 x 1080 or higher. Frame rate **60 fps if the camera can, never below
      30**. Use the same settings for every recording of the day.
- [ ] Shutter 1/500 s or faster if the camera lets you set it, so the shuttle is not a streak.
- [ ] Focus is set manually on the middle of the court and locked. Autofocus off.
- [ ] Exposure and white balance are locked after you set them. Auto-exposure off.
- [ ] Digital stabilisation, HDR, beauty filters and "smart" zoom are off.
- [ ] No window or lamp shines into the lens. The far baseline is not darker than the near one
      by more than you can read the lines.
- [ ] Record a 10-second test, play it back at full size, and check: lines sharp, shuttle
      visible in flight at the far end, no flicker from the hall lights. If the lights flicker
      on video, change the shutter to a multiple of the mains frequency (1/100 at 50 Hz,
      1/120 at 60 Hz) and test again.
- [ ] Audio: record it if the camera does. It is not used for analysis today, but contact
      sounds help annotators. Tell participants that sound is recorded; it is part of what
      they consent to. If anyone objects, switch audio off.

## What to film (singles)

Aim for 20 to 40 minutes of play per pair, in files of 10 to 15 minutes.

- [ ] Start each file with 5 seconds of the empty court, then 5 seconds with both players
      standing still on their own side. (This gives a clean view of the lines and a
      standing-still reference for the movement measurements.)
- [ ] Rallies played as in a match, with normal serves, from both service courts.
- [ ] At least one game where the players change ends, in the same file, without stopping the
      camera.
- [ ] A few minutes of each: long clear-to-clear rallies, net exchanges, smash and defence.
- [ ] At least 20 serves of each kind the players use (low, high, flick), from both sides.
- [ ] Keep the score on paper, rally by rally: who served, who won the rally. This is the only
      independent record of rally outcomes; nothing in the software observes them.
- [ ] If there is a scoreboard, it is either fully in frame and readable, or fully out of frame.

## Diagram (fill in)

```
        far baseline
   +---------------------+
   |   player: ________  |
   |---------------------|   net
   |   player: ________  |
   +---------------------+
        near baseline
          [ camera ]
```

## Write down, for every file

- [ ] Session id, court, date, start time.
- [ ] File name as the camera wrote it. Do not rename, trim, re-encode or edit the original.
- [ ] Camera make and model, lens or zoom setting, resolution, frame rate, shutter.
- [ ] Camera height above the floor and distance behind the baseline, measured.
- [ ] Which pseudonymous participant id stood where at the start (see the diagram section).
- [ ] Anything unusual: a stoppage, a person entering the court, a bumped camera. If the
      camera moved, stop, re-check the frame, and start a new file.

## Afterwards

- [ ] Copy the original files, unchanged, to the project's secure storage the same day.
- [ ] Compute the SHA-256 of each file and write it beside the file name.
- [ ] Storage is encrypted, access is limited to named people, and it is not a shared or
      public cloud folder. Do not send footage by e-mail or messaging apps.
- [ ] Delete the files from the camera card and any phone only after the copy is verified by
      its SHA-256.
- [ ] Hand the signed consent forms to the person who keeps the consent records. Recording
      does not make the footage usable: the rights review does.
