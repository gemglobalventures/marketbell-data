# marketbell-data

Trading sessions, holidays and early closes for stock exchanges, built into one file,
`sessions.json`, that the MarketBell Mac app reads. Corrections are welcome: open an
issue or a pull request with a link to the exchange's own calendar.

## How it works

- `exchanges/<MIC>.yaml` is the source: one file per exchange, kept by hand.
- `python -m marketbell_data` turns them into `dist/sessions.json`, every session as a
  UTC interval for the next 18 months. Daylight saving, lunch breaks and early closes
  are all worked out here, so the app does no calendar work at all.
- The tests check the output, and compare each exchange day by day with the
  [exchange_calendars](https://github.com/gerrymanoim/exchange_calendars) library. A
  difference fails the build until one side is fixed.
- On every push to `main`, and once a week, GitHub Actions publishes the file with
  GitHub Pages.
- Once a week the `dates` workflow fails, which emails the owner, when events or exchange
  days are about to run out, or when the tests fail with the newest libraries. Publishing
  uses the versions in `constraints.txt`, so a new release cannot stop a correction.

```bash
python3 -m venv .venv && .venv/bin/pip install -c constraints.txt -e '.[dev]'
.venv/bin/pytest -q
.venv/bin/python -m marketbell_data
```

## The exchange file

```yaml
id: XNYS                          # the exchange's MIC; also the file name
name: NYSE / Nasdaq
short: NYSE                       # shown in the menu bar
timezone: America/New_York        # IANA zone; all times below are local
calendar: XNYS                    # exchange_calendars code, for the cross-check
covered_through: 2027-12-31       # last day whose holidays are known
trading_days: [mon, tue, wed, thu, fri]
sessions:                         # a normal day: [kind, start, end]
  - [overnight, "21:00", "04:00", previous_day]  # starts the evening before
  - [pre, "04:00", "09:30"]       # kind: overnight, pre, regular, break or post
  - [regular, "09:30", "16:00"]
  - [post, "16:00", "20:00"]
holidays:                         # shut all day
  2026-12-25: "Christmas"
special_days:                     # sessions replace the normal day's
  2026-12-24:
    name: "Christmas Eve (early close)"
    sessions:
      - [pre, "04:00", "09:30"]
      - [regular, "09:30", "13:00"]
      - [post, "13:00", "17:00"]
sources:
  calendar: https://www.nyse.com/markets/hours-calendars
verified:                         # true once the year is checked against sources
  2026: false
```

A new exchange starts as a draft from the library, which then needs checking by hand:

```bash
.venv/bin/python -m marketbell_data.seed XASX 2026 2027 > exchanges/XASX.yaml
```

## sessions.json

```jsonc
{
  "schema": 1,                    // the app ignores a file whose schema it does not know
  "generated_at": 1765238400,     // Unix seconds
  "valid_from": 1765065600,
  "valid_until": 1830297600,      // the latest of the exchanges' own valid_until
  "exchanges": [
    {
      "id": "XNYS", "name": "NYSE / Nasdaq", "short": "NYSE",
      "timezone": "America/New_York",
      "valid_until": 1830315600,  // end of covered_through, local midnight
      "verified_years": [],
      "intervals": [[1765270800, 1765290600, "pre"], [1765290600, 1765314000, "regular"]],
      "events": [
        {"date": "2026-12-24", "kind": "special", "name": "Christmas Eve (early close)",
         "regular_open": "09:30", "regular_close": "13:00"},
        {"date": "2026-12-25", "kind": "holiday", "name": "Christmas"}
      ]
    }
  ]
}
```

Any time not inside an interval is closed. A change that would break an app already
installed needs a new `schema` number.

## Events

`events/us.yaml` holds US economic releases (CPI, jobs, PCE, GDP) and Fed decisions, read
from the agencies' own schedules, and is published as `events.json`: each with an `id`
named for the period it reports on, a `kind`, and `at`, a Unix time. `status` is
`scheduled`, `tentative` or `moved`. To move a release the same day, change its entry as
the top of the file shows and push; it is live within minutes. A weekly check fails when next
year's dates are due.

## Signature

Beside `sessions.json` and `events.json` the site publishes `sessions.json.sig` and
`events.json.sig`: the base64 Ed25519 signature of each file's exact bytes, made in the publish workflow with a key held as a
secret of the `signing` environment (usable from `main` only). The app takes new data only
if the signature checks against one of the public keys it carries, currently:

    EW7+Jv+lRGY456jum+8gBZSi6lBqS3K9NM48nXTvDsM=

`python -m marketbell_data.sign --new-key` makes a new pair, for replacing the key: ship an
app that trusts the new public key first, then change the secret.
