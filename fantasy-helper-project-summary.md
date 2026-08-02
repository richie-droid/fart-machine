# Fantasy Helper Project Context

_Authoritative scope and status as of July 30, 2026_

## 1. Product direction

Fantasy Helper will eventually support player rankings, league analysis, and
strategy tools. The only current deliverable is the **Free Agent Rankings
Table**, displayed as **FART**.

FART is a personal, hosted preseason application. It consolidates current
player projections and dynasty rankings, applies the selected league's scoring
rules, and ranks that league's free-agent pool.

The pilot league is RK Dynasty. The architecture must support additional
leagues later, but no other league is part of the first delivery.

## 2. First-deliverable user experience

1. Open the hosted application from any computer.
2. Select a league. RK Dynasty is the only initial option.
3. View the selected league's FART.
4. Trigger Sleeper, DynastyProcess, and Boone updates with an in-app
   **Update** button.
5. See a separate success or failure status and last-successful-refresh time
   for each source.
6. Upload or replace the league's roster CSV manually when roster information
   changes.

The application is for one user. It does not require application
authentication or an access-control system.

## 3. Player pool

- Include players who are not present in the uploaded league roster.
- Include both veterans and rookies.
- Calculate Our Score and ranks for rookies under the same rules as veterans.
- Do not build a separate rookie view in the first deliverable.
- Roster data is a one-time-per-league CSV upload that the user replaces
  manually when needed.

## 4. Required data sources

### Sleeper projections

Required automated inputs:

- QB, RB, WR, TE, K, and DST statistical projections

Sleeper is the active projection source. Its public JSON projection endpoint
does not require authentication, but is not included in Sleeper's official API
documentation. Every successful response must therefore be cached and the
last successful canonical dataset must survive an endpoint failure.

Sleeper does not expose complete projected short field-goal makes. Kicker Our
Score remains visibly incomplete until FFToday, CBS, or another suitable
fallback supplies that field.

### DynastyProcess

Required automated input:

- Weekly dynasty ECR for 1QB and 2QB formats

Current open-data URL:

```text
https://raw.githubusercontent.com/DynastyProcess/data/master/files/values-players.csv
```

Dynasty ECR is a reference value. It does not affect Our Score.

### Justin Boone / Yahoo Sports

Required automated inputs:

- Dynasty QB rankings and 1QB/2QB trade values
- Dynasty RB PPR rankings and trade values
- Dynasty WR PPR rankings and trade values
- Dynasty TE PPR rankings and trade values

Boone's pages are public and do not require authentication. Individual page
URLs can change with new editions, so the update process must discover or
maintain the current positional URLs.

Boone QB Value is:

```text
(1QB Trade Value + 2QB Trade Value) / 2
```

RB, WR, and TE use the standard PPR Trade Value. Boone Overall Rank is the
descending order of these cross-position values. Equal values share a rank.

Boone data is a reference value. It does not affect Our Score.

### ESPN (removed 2026-08-01)

ESPN depth-chart capture and parsing were built as optional enrichment for
identity matching and roster validation, never a required update source. The
scripts, canonical data, and Playwright dependency were deleted as unused
once the project moved toward hosted deployment; the crosswalk still carries
ESPN columns for schema compatibility, but they're always empty now.

### League Tycoon

There is no automatic League Tycoon integration in the first deliverable.
League rosters are provided as manually uploaded CSV files.

Historical salaries, contracts, auctions, draft results, and available cap are
reserved for the later Estimated Auction Value and strategy work.

## 5. Update behavior

The hosted dashboard's Update button must run the processes required to refresh
Sleeper projections, DynastyProcess dynasty rankings, and Boone dynasty data.

Each source updates independently:

- A successful source refresh replaces that source's current canonical data.
- A failed source refresh preserves its last successful canonical data.
- The dashboard displays an in-app notification for success or failure.
- The dashboard displays the last successful refresh time for each source.
- Updates must be triggerable from any computer that can open the hosted app.

FantasyPros CSV and API work is retired from the active update workflow; the
scripts were deleted 2026-08-01 as unused (see the FantasyPros decision
history in `FART_PROJECT.md`).

## 6. Our Score

Our Score is the player's projected fantasy points under the selected league's
scoring rules:

```text
Sleeper statistical projections
applied to league-specific scoring
= Our Score
```

Our Score does not include:

- Age adjustments
- Dynasty-value adjustments
- Positional scarcity
- Dynasty ECR
- Boone rank or trade value
- Auction-market information
- Salary or contract information
- League supply or demand

Those concepts belong in the future Estimated Auction Value model.

### RK initial scoring treatment

Directly calculate supported scoring from Sleeper statistical projections.
For the first RK implementation:

- Exclude 300-yard and 400-yard passing bonuses.
- Exclude 200-yard rushing and receiving bonuses.
- Exclude two-point conversions.
- Exclude individual-player return production.
- Award 3 points for every projected made field goal, regardless of distance.
- Award 1.5 points for every projected made extra point.
- Exclude DST points-allowed scoring bands.
- Exclude unsupported DST events.

The validation detail must disclose included, excluded, and approximated
components.

The complete official RK scoring and league rules remain in:

```text
00_admin/leagues/rk_dynasty.json
```

The FART calculation and display rules are in:

```text
00_admin/fart_config.json
```

## 7. Ranking definitions

### Overall Rank

Descending Our Score across:

- QB
- RB
- WR
- TE

K and DST do not receive an Overall Rank.

### Position Rank

Descending Our Score within QB, RB, WR, TE, K, or DST.

### Our Rank vs Dynasty ECR

```text
Dynasty ECR - Overall Rank
```

A positive value means the RK-scored projection ranks the player higher than
Dynasty ECR. K and DST do not receive this cross-overall comparison
when they lack an Overall Rank.

## 8. Primary table

Default column order:

1. Name
2. Position
3. NFL Team
4. Estimated Auction Value
5. Overall Rank
6. Position Rank
7. Dynasty ECR
8. Boone Rank
9. Our Rank vs Dynasty ECR
10. Change Since Prior Refresh
11. 7-Day Change
12. Preseason Change
13. Bye Week
14. Age
15. Experience

Estimated Auction Value is implemented as of 2026-08-02 (see FART_PROJECT.md
"Estimated Auction Value" for the v1 methodology); it was blank through the
first deliverable.

The table must allow columns to be:

- Sorted
- Filtered
- Resized
- Hidden
- Pinned
- Reordered

Default display limits:

- QB: 36
- RB: 70
- WR: 70
- TE: 36
- K: 32
- DST: 32

## 9. Rank movement

The first deliverable tracks:

- Change since the immediately prior successful ranking refresh
- Change since the closest saved snapshot at least seven days earlier
- Change since the first complete preseason ranking snapshot

The first complete ranking snapshot becomes the preseason baseline. Store
compact ranking snapshots rather than duplicating all raw source data.

## 10. Validation detail

A secondary view or expandable detail should show, where practical:

- Sleeper projection inputs
- Applied league scoring rates
- Included scoring components
- Excluded or approximated scoring components
- Resulting Our Score
- Overall and positional ranks
- Source status and freshness

This is evidence that Our Score is functioning; it is not a separate analysis
product.

## 11. Explicitly out of scope

- Rookie-only rankings
- Team Overview
- League analysis
- Strategy recommendations
- Trade-deadline analysis
- Working Estimated Auction Value calculations (implemented 2026-08-02; no
  longer out of scope)
- Age or scarcity adjustments (scarcity is now part of EAV; age is not)
- Automatic League Tycoon integration
- Authentication and access control

## 12. Intended application stack

- Python 3.12
- pandas
- Streamlit
- AgGrid for the interactive table
- GitHub for source control
- Railway or a comparable service for hosting

The hosted application must work from multiple computers.

## 13. Repository organization

```text
fantasy-helper/
├── 00_admin/
│   ├── fart_config.json
│   ├── source_config.json
│   ├── player_aliases.csv
│   └── leagues/
│       └── rk_dynasty.json
├── 01_input/
│   ├── fantasypros/
│   ├── rosters/
│   ├── yahoo/
│   ├── league_settings/
│   └── draft_history/
├── 02_system/
│   ├── scripts/
│   ├── database/
│   ├── raw/
│   ├── experimental/
│   └── archive/
├── 03_output/
├── logs/
├── README.md
├── fantasy-helper-project-summary.md
└── requirements.txt
```

Directory roles:

- `00_admin`: durable configuration and manually maintained crosswalk rules
- `01_input`: user-supplied or downloaded source files
- `02_system/raw`: captured source responses used by parsers
- `02_system/database`: current normalized canonical datasets
- `02_system/experimental`: outputs that must not replace canonical data
- `02_system/archive`: retained older source files or snapshots
- `03_output`: generated user-facing exports
- `logs`: run reports, validation reports, and exception files

## 14. Current implemented baseline

### Working

- RK Dynasty league configuration
- Canonical Sleeper projection update with last-successful preservation
- Canonical RK Our Score calculation with transparent scoring components
- Sleeper source status and freshness persistence
- Canonical DynastyProcess ranking update with raw caching and
  last-successful preservation
- RK Dynasty ECR calculated as the mean of 1QB and 2QB ECR
- DynastyProcess source status and freshness persistence
- Automated Boone/Yahoo positional-page discovery and extraction
- Canonical Boone trade values and cross-position overall rank
- Boone source status and freshness persistence
- Canonical all-player and free-agent FART ranking datasets
- Overall and position ranks calculated from RK Our Score
- `Dynasty ECR - Overall Rank` comparison
- Derived-ranking status and last-successful preservation
- Compact deduplicated ranking snapshots
- Prior-refresh, seven-day, and preseason-baseline movement calculations
- Expanded source-neutral player master and durable Sleeper IDs
- League Tycoon roster-upload schema and importer
- RK roster-to-player-master matching
- RK player availability output
- Current Boone dynasty positional capture and normalized rankings
- Durable player registry and multi-source crosswalk
- Reviewed alias-override workflow

ESPN depth-chart browser capture, parsing, and the player ID directory were
built and working as of this writing, then deleted 2026-08-01 as unused
(optional enrichment only, never required, and pulled in a Playwright
dependency the hosted app didn't need).

Current validated Sleeper totals:

- Projection rows: 635
- RK scored rows: 635
- Complete offensive and supported DST scores: 591
- Explicitly incomplete kicker scores: 44
- Player master rows: 818
- Sleeper projection IDs in crosswalk: 635

Current validated DynastyProcess totals:

- Ranking rows: 646
- QB: 95
- RB: 182
- WR: 240
- TE: 129
- DynastyProcess ranking IDs in crosswalk: 646
- Data as of: 2026-07-24
- New source-neutral identities added during first promotion: 79

Current validated Boone totals:

- Ranking rows: 410
- QB: 85
- RB: 100
- WR: 130
- TE: 95
- Boone ranking IDs in crosswalk: 410
- Data as of: 2026-07-15
- New source-neutral identities added during first automated promotion: 2

ESPN parser totals as of removal (2026-08-01), retained for historical
reference only:

- Teams: 32
- Depth-chart rows: 512
- Rows with ESPN IDs: 509
- Rows without ESPN IDs: 3

Current RK roster import totals:

- League Tycoon export rows: 2,201
- Fantasy teams: 12
- Rostered rows: 182
- Roster rows matched to the current player master: 181
- Current player-master rows marked free agent: 637
- Rostered players outside the current player master: 1 warning

Current player crosswalk totals:

- Canonical player-position rows: 818
- ESPN matches: 0 (source removed 2026-08-01)
- Boone matches: 410
- Sleeper projection matches: 635
- DynastyProcess ranking matches: 646
- League Tycoon roster matches: 181
- Reviewed alias overrides: 4
- Source rows outside the current registry: 6

Current validated FART ranking totals:

- All-player rows: 818
- Free-agent FART rows: 637
- Rows with Our Score: 635
- Rows with Overall Rank: 559
- Rows with Position Rank: 635
- Rows with Our Rank vs Dynasty ECR: 511
- Rank scope: all players with Our Score
- Display pool: RK league free agents
- Tie method: shared minimum rank

Current ranking snapshot state:

- Snapshot count: 1
- The first complete snapshot is the preseason baseline
- Baseline movement values: 0 for all 635 ranked players
- Prior-refresh movement: blank until a second distinct rank state exists
- Seven-day movement: blank until a qualifying snapshot is at least seven
  days older
- Positive movement means improvement
- QB/RB/WR/TE use Overall Rank; K/DST use Position Rank

### Experimental

The FantasyPros API proof of concept is cache-first, allows no more than one
live request per run, enforces a delay between live requests, and never writes
canonical database files.

The verified free-tier player response returns HTTP 200 and declares 496
available players, but returns only 10 sample records with
`public_api_limited=true` and `tier=free`. This is sufficient to prove
connectivity, request construction, caching, and response parsing. It is not
sufficient for the complete projections and rankings refresh required by
FART.

The FantasyPros API and manual CSV scripts were historical development
references only, never active inputs, and were deleted 2026-08-01.

The former canonical FantasyPros projection and ranking CSVs were moved from
`02_system/database` to `02_system/archive/fantasypros_legacy` so they cannot
be mistaken for active inputs.

The Sleeper projection proof of concept was promoted to the canonical
projection and scoring pipeline:

- 635 usable QB/RB/WR/TE/K/DST projection rows
- 635 durable Sleeper identities in the expanded registry
- 61 new source-neutral player identities added during promotion
- One reviewed Sleeper alias for Marquise Brown / Hollywood Brown
- Zero unmatched projected rows after promotion
- Complete supported RK scoring for all 591 offensive and DST rows
- Last-attempt, last-success, error, and data-freshness status persistence
- Atomic canonical replacements only after completeness validation
- Cached reruns that require no additional network request

Sleeper does not expose complete short-field-goal projections, so all 44 kicker
scores remain marked incomplete. A fallback such as FFToday or CBS is still
required before kicker scoring is complete.

### Not implemented

- Hosting and deployment

## 15. Next implementation sequence

1. Deploy the hosted application.

## 16. Completion standard

The first deliverable is complete when the hosted FART:

- Works from multiple computers.
- Supports RK through the league selector.
- Accepts a roster CSV and identifies free agents.
- Includes veterans and rookies.
- Updates Sleeper, DynastyProcess, and Boone data from the dashboard.
- Preserves last-successful data when a source update fails.
- Clearly reports update status and freshness.
- Calculates Our Score from league-scored Sleeper projections.
- Produces all required rankings and comparisons.
- Tracks ranking movement.
- Displays the required interactive table.
- Provides enough calculation detail to validate Our Score.
