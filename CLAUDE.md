# The Bunj (thebunj.com)

A gig guide for Byron Bay and the Northern Rivers: Flask + SQLite, in `app/`. This repository is public, so never commit tokens, passwords or server logins.

## Adding gigs from a cloud session

When I send a chalkboard photo, flyer or pasted list, add the gigs through the site's HTTP API. No SSH or database access is needed.

**Token:** you do not need one. The cloud environment holds it as a network secret for `thebunj.com`, which adds the `Authorization` header to your requests for you. So send requests without that header, and never ask me to paste a token into the chat.

**Check access first:**

```bash
curl -s -o /dev/null -w "%{http_code}\n" "https://thebunj.com/api/automation/untagged-performers?limit=1"
```

200 means ready. 401 means the network secret is missing or wrong: it needs allowed website `thebunj.com`, header `Authorization`, prefix `Bearer`, then a new session. Anything else means the network setting or the site is the problem: tell me and stop.

Only if the environment variable `BUNJ_TOKEN` is set (the older setup), add `-H "Authorization: Bearer $BUNJ_TOKEN"` to each request, send it only to `https://thebunj.com`, and never print or save it.

**Add a gig:**

```bash
curl -s -X POST https://thebunj.com/api/automation/gigs \
  -H "Content-Type: application/json" \
  -d '{"venue_slug":"railway-friendly-bar","title":"Act name","gig_date":"YYYY-MM-DD"}'
```

- Required: `venue_slug`, `title`, `gig_date`.
- Optional: `start_time` (HH:MM, 24h), `price`, `ticket_url`, `description`, `social_url`, `youtube_id`, `genre`, `is_jam_night`, `event_kind` (`doof`, `house-party` or `pop-up`).
- Replies: 201 added, 200 skipped (already there), 400 bad field, 404 unknown venue.

**The API only adds**, and only skips a duplicate when venue, date and title match exactly. Before posting:

1. Read `https://thebunj.com/venue/<slug>` for those dates.
2. If the same act is there under a slightly different name ("Matty Rogers Band" / "Matty Rogers"), do not post it.
3. If a different act is listed on a night I sent, do not post. Tell me both names and ask.

Edits and deletions are mine to do at `https://thebunj.com/admin`.

**Dates:** Australia/Sydney time (`TZ=Australia/Sydney date`). A board with weekdays only means the current Monday to Sunday week. If it could be next week, ask.

**Reading photos:** check unclear names against how the site already spells them, and ask if still unsure. Do not guess names, and do not invent times, prices or links.

**Names:** "Pink Zinc" is a band. "Pink Zinc duo" (or trio and so on) is a different unit. "Pink Zinc Entertainment" is the booking business. "Pink Zinc Presents" is the band with a changed line-up.

**Afterwards:** reply with a short table of date, venue, act and result (added, skipped or needs my answer), and check the venue page shows the new ones.

**Venue slugs:**

- The Rails (Railway Friendly Bar): `railway-friendly-bar`
- Beach Hotel: `beach-hotel`
- The Northern: `the-northern`
- Hotel Brunswick: `hotel-brunswick`
- Others: `club-tweed`, `lennox-hotel`, `eltham-hotel`, `middle-pub`, `north-byron-hotel`, `the-park-hotel`, `saltbar`, `garden-bar`, `arts-factory-bar`, `lismore-city-bowlo`, `byron-theatre`, `billinudgel-hotel`, `bangalow-hotel`, `salt-stone`, `club-lennox`, `seaview-tavern-woolgoolga`, `greenmount-beach-surf-club`, `yamba-pacific-hotel`, `kingscliff-beach-hotel`, `kingscliff-beach-bowls`, `coolangatta-hotel`, `twin-towns`, `ballina-rsl`, `shaws-bay-hotel`, `chinderah-tavern`, `goonellabah-tavern`, `ocean-shores-tavern`, `ocean-shores-country-club`, `mullumbimby-ex-services-club`, `imperial-hotel-mullumbimby`, `the-channon-tavern`, `wandana-brewing-co`, `stone-wood`, `the-roadhouse`

A venue not listed here may be at `https://thebunj.com/venues`. The API cannot create venues: tell me.

## Code changes

Commit or push only when asked. A push does not deploy: deployment runs over SSH from my PC, so say plainly that a change is not live until then.
