# Travel notebook

A page for the phone where you leave photos, voice notes and sentences, and that turns each day into a page of a notebook.

## Put it on a phone

1. The phone has to reach Hermes over HTTPS. The easiest way is a private network between your devices that publishes port 5221 with its certificate. Start Hermes with `HERMES_ALLOWED_HOSTS` and the name of that network, for example `HERMES_ALLOWED_HOSTS=*.example.net`.
2. Open `https://<computer>:5221/cuaderno/` once. From a computer, **Open on the phone**, under the three dots, shows that address to scan. When it says "It works without a network now", the phone has everything it needs and the server can be switched off.
3. Say yes to "Put it on the home screen?". The option stays under the three dots and in the browser's menu, as *Install app* or *Add to Home screen*. If Hermes is already installed on that phone the browser does not offer it, and its menu is the way.
4. The first time you leave something it asks whether to keep the place. You can change that later under the three dots.

Hold the icon to go straight to Photo, Voice or Write.

## What you leave

Each thing is written to the phone's storage before it is said to be saved. The top right corner tells how it goes: "No network, 3 kept", "Sending 2" or "All sent". Touch it to see the list, send now, choose whether originals wait for wifi, or keep a copy in the phone's downloads.

- Sending goes in pieces with a checksum. After a cut it carries on where it stopped.
- A large photo sends a light copy first, enough for the page of the day, and then the original.
- A recording is kept second by second. If the app closes halfway, what was recorded is there when it opens again. So is a half-written sentence.
- With the app closed, a browser that allows it sends what is waiting when the network returns.
- The phone keeps the originals it already sent for three days, up to 1 GB, and asks the server whether it has them. Whatever is missing is sent again. If the phone fills up, they are the first to go, and a reserve of 32 MB leaves room for some more photos.

## Time and place

The time is the one the camera wrote or, without it, the phone's. What happens before four in the morning belongs to the day before.

The place comes from the file or from the phone. Android removes the place from photos chosen in the gallery by a web page. Those take the place name of what you left within forty minutes. The ones you take with the Photo button carry the phone's.

Place names and maps come from data that travels with Hermes. Nothing is looked up outside.

## Voice notes

Boltagon turns them into text on your own computer. Hermes looks for it at `http://127.0.0.1:5253`, and `HERMES_VOICE_URL` gives another address. While it does not answer the note says "Not written yet", can be listened to and written by hand, and is transcribed as soon as it is back.

## The page of the day

From 22:30 Hermes prepares today's page and those of earlier days that are missing. It also makes one when you press **Make the page**. It leaves out blurred photos and those that repeat another, opens with the best one and sets the rest beside what you told at that hour.

The text is your sentences without fillers or repetitions. **Tidy up the text** asks the family's model to put them in order. Hermes compares the result word by word and refuses it if something you did not say appears. Both versions stay.

**Keep** saves it, **Discard** takes it away and **Correct** lets you touch a paragraph, a photo or the title. Everything can be undone. A page you kept or corrected does not change by itself: what arrives later is offered beside it and goes in if you press **Add**.

## The book

Under the three dots, **Book** gathers the pages. **Read** opens it whole in the browser. The files are a PDF to read, a PDF for a printer with bleed and a cover, and a web copy: a folder with the page, the photos and the recordings that opens in any browser without Hermes.

`notebook_export` with `trip` makes the book of a trip: the pages it has and, for the other days, what was left and the bookings, composed on the way and not stored.

## The data

It is in `data/journal/`: `journal.db` with the notes and the pages, and `media/` with the originals as they arrived. For a copy, stop Hermes and copy that folder. `cache/` and `incoming/` are made again by themselves.

From a terminal, `python -m hermes_hoard.journal check` checks the database and that every file is whole.
