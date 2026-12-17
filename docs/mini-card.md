# Mini card and swipe (design)

Built by `static/mini-card.js` (decides and builds) and `static/mini-card.css` (draws); the owner reviews it on `static/mini-card-preview.html`.
The chat screen uses it in a later change. Colours come from `static/professions.json`, state effects from `static/chat-effects.js`.

- **Layout at 375 px:** one active chat at full width; every other chat is a small tile in ONE row under it. The row scrolls sideways inside itself and never widens the page.
- **Tile:** profession colour as the 3 px border, the chat name, and a state word (`ready`, `needs you`, `critical`, `disconnected`). The tile is 112 x 56 px, so it is at least a 44 px touch target.
- **Tap** a tile to make that chat active. **Close** is its own small button in the tile corner (a 44 px hit area); closing never also activates the chat. No hover is needed for anything.
- **Swipe** left or right on the active chat to move to the next or previous chat; at either end it stays put. A swipe is at least 48 px sideways and mostly sideways (up/down travel at most 0.6 of the sideways travel), so a scroll is not a swipe.
- **State:** the tile takes the effect classes of `chat-effects.js` (shake until opened, critical pulse, grey disconnected); with reduced motion, or when that setting cannot be read, the effects module's static marker is used instead of motion.
- **Failure states:** a card whose profession is unknown, or when the colour list cannot be read, shows the chat name with no colour and a note that the colour will be drawn on the next refresh. A preview that cannot be drawn says so and to reload.
- **Starting values:** 48 px, 0.6, 44 px, the 112 x 56 tile and the 8 px gap are starting values for the owner to tune with the preview, not measured from real use.
- **Not built here:** wiring into the chat screen (`multi-chat.js`), drag to swap, show/hide of the minis, and the Layout controls (other chat-layout items).
