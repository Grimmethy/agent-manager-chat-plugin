# Chat state effects (spec)

Built by `static/chat-effects.js` (decides) and `static/chat-effects.css` (draws). The chat screen applies them in a later change; this is
the specified, tested piece. Colours follow `static/professions.json`: orange is reserved for critical, grey for disconnected.

| State | Effect | With reduced motion (or the setting cannot be read) |
|---|---|---|
| Chat needs the owner and has not been opened | Shake: a short sideways nudge (2 px each way, a 1.6 s cycle of burst then rest) repeating until the chat is opened | No motion; the header band shows the marker `needs you` |
| This chat holds the critical slot | Steady orange border | Same (no motion to remove) |
| Another chat holds the critical slot (transient) | Slow dim pulse of the orange border (4 s cycle, lowest opacity 0.45) | Static dashed orange border and the marker `critical` |
| Disconnected | Grey border, header saturation cut to 0.1, the word `disconnected` in the band; no shake and no pulse | Same |

- Opening the chat ends the shake: the caller passes `opened: true` and applies the new effects (an event, not a timer).
- The setting is read with `matchMedia('(prefers-reduced-motion: reduce)')` and watched through its change event. If it cannot be read the answer is
  `null` and the static marker is used instead of motion, so the next refresh shows the marker.
- At 375 px the shake only transforms the pane and the host (`.chat-fx-host`) clips overhang, so the page never moves; the marker is one short word,
  at most 40% of the band, and truncates rather than widening it.
- The numbers are tokens at the top of the CSS (`--fx-*`). Sources: the 2 px distance is under the pane's own 12 px side padding; the cycle lengths
  are the starting values for the owner to tune with the preview, not measured limits.
