# Design

Hermes uses the family theme: `hermes_hoard/web/hoard-theme.css` holds its tokens and components (`--hoard-*`, `.h-*`) and `hermes_hoard/web/hermes.css` holds what is Hermes's own. The two native interfaces share `ui/shared/app.css`, which gives their component names the same looks.

- **One frame.** `hermes_hoard/shell.py` writes the bar, the sections and the phone's four destinations into every page. `web/shell.js` marks where you are, translates and keeps the counters.
- **Lists are rows.** A thing is a row with its name, one secondary line, its date or price on the right and its action. The chosen one opens beside the list on a wide screen and on its own page on a phone.
- **The ticket is paper.** The booking in hand is the only paper surface: times and codes large, then the data asked for at a counter, then its file. Everything else about the trip is a plain list.
- **Amber is the action.** One primary button per area. Red text means something expires or is stuck. Hermes's own tone (`--hoard-tono`, hue 182) appears only beside its name.
- **A phone first.** 40 px controls, 44 px rows, actions within reach of the thumb, fields at 16 px so the page does not zoom, no sideways scroll at 390 px.
- **Without a network.** Pages show what was kept and since when; actions that can be repeated safely wait in `web/outbox.js`.
