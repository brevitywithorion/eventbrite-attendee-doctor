# eventbrite-attendee-doctor

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/aamirtechs/eventbrite-attendee-doctor/blob/main/LICENSE) [![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/aamirtechs/eventbrite-attendee-doctor/issues)

A zero-dependency Python CLI that audits an Eventbrite
attendee CSV export offline. Eventbrite will happily
export a refunded attendee who is still on the door list,
a checked-in guest whose ticket was refunded, the same
person registered three times, a typo email that will
never get the reminder, an order for four with only two
attendee rows, and a free ticket type with a 67 percent
no-show rate, and none of it shows up until event day.
Eventbrite's own reporting charts the registrations as
recorded. This tool audits the export itself for the
contradictions: duplicate attendees, refunds that can
still walk in, quantity and price mismatches, missing
custom-question answers, and no-show risk by ticket type.

It runs on your own machine, in CI, or inside a cleanup
script, with no account, no API token and no network. No
attendee data leaves the machine, which matters when the
file carries guest names, emails, and phone numbers.

## Browser demo

Try it in the browser, with the messy sample preloaded: <https://aamirtechs.github.io/eventbrite-attendee-doctor/>. The demo runs 100% in your browser, nothing is uploaded, and its report matches the CLI output.

## Install

Requires Python 3.9 or newer. No dependencies beyond the
standard library.

```bash
pip install eventbrite-attendee-doctor
```

Or run it straight from the source checkout:

```bash
python3 eventbrite_attendee_doctor.py examples/sample.csv --as-of 2026-12-22
```

## Input

One attendee per row, as Eventbrite exports it. The only
required column is one of `Attendee Email`, `Order #`, or
`Ticket Type`; a file with none of them is rejected with
exit 2. Optional columns the checks use when present:
`Attendee #` or `Barcode`, `Order Date`, `Event Name`,
`Event Start`, `Event End`, attendee first and last name,
`Buyer Email`, `Ticket Price`, `Order Total`, `Quantity`,
`Attendee Status`, `Checked In`, `Checked In Date`,
`Refunded`, `Phone`, and `Capacity`. Custom-question
columns are read automatically: any unmapped header
containing a question mark, or starting with `Question`
or `Answer`, counts as a custom question, because
Eventbrite exports each question under its own text.
`--question-columns` names extra question columns that
carry no question mark. Extra columns are ignored, so a
full export works as-is. An optional column that is
absent entirely switches its checks off instead of
flagging every row.

Header matching is case-insensitive, and underscores,
hyphens, hashes, and parentheses fold to spaces, so
`Order #`, `order_id`, and `ORDER ID` all match, and
common aliases work too: `Barcode` for attendee id,
`Registered` for order date, `Ticket` for ticket type,
`Gross` for order total, and so on.

Dates accept ISO 8601 and common export forms. A value
with an explicit UTC offset or Z is converted to UTC so
every row is compared on one clock. A value with no
offset is taken as written. Money cells accept currency
symbols and codes, thousands commas, accounting
parentheses for negatives, and the word `Free` as zero.

Past, upcoming, and no-show are judged as of now by
default. `--as-of YYYY-MM-DD` pins the audit date, which
is how the bundled samples are run below so their numbers
never drift.

## Usage

```bash
# Audit an attendee export (exit 1 if any error is found)
python3 eventbrite_attendee_doctor.py attendees.csv

# CI gate: fail on warnings too
python3 eventbrite_attendee_doctor.py attendees.csv --strict

# Venue holds 200, and two ticket prices are known
python3 eventbrite_attendee_doctor.py attendees.csv --capacity 200 --ticket-price "General Admission=25" --ticket-price "VIP=75"

# Machine-readable findings for a fixing spreadsheet
python3 eventbrite_attendee_doctor.py attendees.csv --format csv --out findings.csv

# JSON for a dashboard or a cleanup script
python3 eventbrite_attendee_doctor.py attendees.csv --json
```

Exit codes: 0 clean at the fail level, 1 findings at or
above the fail level, 2 file or usage error. By default
errors fail and warnings do not. `--strict` and
`--fail-on warning` fail on warnings too, `--check` is
the plain CI gate on errors, and `--fail-on never`
always exits 0.

## Example

Real output from the bundled sample, first 45 lines
(`examples/sample.csv`, 34 data rows with one malformed,
run with `--as-of 2026-12-22`, exit 1):

```text
Eventbrite attendee audit
=========================
Event: Winter Makers Fair
Event start: 2026-12-20 09:00
Audit date: 2026-12-22
Rows: 34 (33 attendees parsed)
Live registrations: 31 across 25 orders, 24 unique emails
Checked in: 24, refunded or canceled: 2, waitlisted: 0
Free registrations: 6, paid: 24, ticket revenue: $820
Health score: 40/100
Errors: 16, warnings: 19

By ticket type (live registrations)
  Free Community: 6 registered, 2 checked in, 67% no-show, $0 revenue
  General Admission: 20 registered, 17 checked in, 15% no-show, $445 revenue
  VIP: 5 registered, 5 checked in, 0% no-show, $375 revenue

Findings by code
  checked_in_before_order: 1
  checked_in_dead_ticket: 1
  dead_ticket_listed: 1
  duplicate_attendee: 1
  duplicate_attendee_id: 1
  email_multiple_names: 1
  free_no_show_gap: 1
  high_no_show: 1
  invalid_date: 1
  invalid_email: 1
  late_registration: 1
  malformed_row: 1
  many_tickets_one_email: 1
  missing_answer: 1
  missing_email: 2
  missing_name: 2
  missing_phone: 1
  negative_price: 1
  no_show_checked_in: 1
  order_multiple_buyers: 1
  order_no_attendees: 1
  placeholder_name: 1
  quantity_mismatch: 1
  registered_after_event: 1
  role_email: 6
  ticket_price_variance: 1
  typo_email: 1
```

The full run reports 16 errors and 19 warnings at health
40. The bundled `examples/clean.csv` (8 attendees)
reports health 100, no findings, exit 0.
`examples/warnings-only.csv` (12 attendees) reports 0
errors and 11 warnings at health 82, exit 0 by default
and exit 1 with `--strict`.

## What it checks

Errors, the rows that break event day or the books:

* Refunded, canceled, transferred, or abandoned tickets
  marked checked in, and no-shows marked checked in.
* Missing or invalid attendee email, invalid buyer
  email, missing attendee name.
* Duplicate attendee ids or barcodes, the same ticket
  scannable twice.
* One order number carrying two different buyers.
* Quantity against attendee rows on an attendee-level
  export (one carrying attendee ids): an order for four
  with two rows means attendees are missing. An orders
  export without attendee ids is not judged this way,
  because one row per order with quantity above one is
  normal there.
* Orders with no attendee on them, zero or negative
  quantity, negative ticket price.
* Ticket price against the expected price you pass with
  `--ticket-price`.
* Live registrations over `--capacity` or the export's
  own capacity column.
* Registrations after the event ended, check-ins before
  the order was placed, unreadable dates, prices,
  quantities, and checked-in flags, malformed rows.

Warnings, the rows that cost turnout or trust:

* Refunded or canceled attendees still on the export,
  so they stay off the door list.
* Duplicate registrations: same name, email, and ticket
  type more than once, exact repeats under a second
  order, one inbox holding more live tickets than
  `--max-tickets-per-email` (default 4), one email under
  several names.
* Typo email domains (`gmial.com`), disposable domains,
  and role addresses (`info@`, `events@`) where reminders
  land in a shared inbox.
* Placeholder names (`Guest`, `TBD`, `Test`), missing or
  too-short phone numbers, blank custom-question
  answers, missing ticket type, unknown statuses.
* A ticket type named free that was charged for, and a
  paid-sounding ticket type at $0 (comp, promo, or a
  pricing mistake).
* One ticket type sold at several prices, and order
  totals that disagree with the sum of ticket prices
  beyond a small fee tolerance.
* Registrations after the event start (door sales, or
  the wrong event), order dates after the audit date,
  check-ins recorded before the event starts.
* After the event: ticket types whose no-show rate hits
  `--no-show-threshold` (default 50 percent, groups of
  at least `--min-group`, default 5), and free tickets
  no-showing 30 points or more above paid tickets, the
  classic inflated-headcount trap.
* Registrations at or above 95 percent of capacity.

Refunded and canceled rows skip the checks that only
matter for someone who will attend, such as typo emails
and blank answers. Waitlisted rows are counted but are
not live registrations and do not fill capacity.

## Report

The text report carries the event name and start, audit
date, row and attendee counts, live registrations,
orders, unique emails, checked-in and refunded or
canceled counts, free against paid registrations, ticket
revenue, a health score (100 minus (100 times errors
plus 20 times warnings) divided by attendees, floored at
0), a per-ticket-type table with registrations,
check-ins, no-show rate, and revenue, findings by code,
and the findings themselves grouped by code, five
examples per code unless `--verbose` is passed.
`--format json` (or `--json`) emits the same summary and
every finding for scripts, and `--format csv` emits one
finding per row for a fixing spreadsheet.

## Flags

* `--format text|json|csv`, `--json`: report format.
* `--check`: CI gate, exit 1 on any error.
* `--strict`, `--fail-on error|warning|never`: fail
  level.
* `--capacity N`: venue capacity for the over-capacity
  and near-capacity checks.
* `--ticket-price NAME=PRICE`: expected price per ticket
  type, repeatable.
* `--max-tickets-per-email N`: one-inbox ticket limit
  (default 4, 0 switches it off).
* `--no-show-threshold R`, `--min-group N`: no-show
  rate checks (defaults 0.5 and 5).
* `--late-registration-hours H`: grace after event start
  before a registration counts as late (default 0).
* `--price-tolerance X`: money difference the price
  checks ignore (default 0.01).
* `--question-columns A,B`: extra custom-question
  headers.
* `--as-of YYYY-MM-DD`: pin the audit date.
* `--verbose`, `--max-examples N`: finding detail.
* `--out FILE`: write the report to a file.
* `--diff OLD.csv`: compare against an older export by attendee id (falling back to order plus email), listing attendees added, removed, and changed in status, ticket type, or checked-in flag.
* `--version`.

## Tests

```bash
python3 -m unittest discover -s tests
```

89 tests, covering header aliases, date and money
parsing, every check code, the sample files end to end,
and the CLI exit codes.

## License

MIT. Copyright 2026 Amir Hussain.
