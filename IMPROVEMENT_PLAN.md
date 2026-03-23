# Manga Finder Improvement Plan

Last updated: 2026-03-11

## Goal

Move manga-finder from:
- runnable but uneven

to:
- trustworthy enough to use on real libraries without constantly second-guessing the output

---

## Current reality

What already improved:
- runnable CLI
- better punctuation/comma handling
- better alias/transliteration matching than before
- stronger false-positive rejection than before
- MangaBuddy hidden chapter endpoint found and used
- fake giant missing-chapter lists already reduced in some cases

What still hurts quality:
- incomplete site chapter lists being treated like proof of missing chapters
- wrong-but-close title matches
- uneven source reliability across sites
- extras/decimals/specials muddying chapter counts
- site-specific hidden/full chapter paths still not fully explored

---

## Priority order

## Priority 1 — Make output more honest

### Objective
Stop misleading users when source data is partial or weak.

### Tasks
- add a per-result **confidence score**
- classify results as:
  - `high_confidence`
  - `medium_confidence`
  - `low_confidence`
  - `partial_coverage`
  - `suspect_match`
- suppress missing-chapter inference when coverage is sparse or obviously incomplete
- add explicit notes like:
  - `missing list suppressed due to sparse coverage`
  - `possible wrong-family match`
  - `extras/specials may be included`

### Why this comes first
Even before scraping gets better, honesty makes the tool much more usable.

### Likely files
- `manga_finder/sites/base.py`
- `manga_finder/output.py` or equivalent output formatting path
- any result model/schema files
- README examples

---

## Priority 2 — Separate chapter presence from gap inference

### Objective
Do not infer missing chapters from weak evidence.

### Tasks
- split logic into:
  - chapter extraction
  - chapter normalization
  - coverage evaluation
  - gap inference
- only allow gap inference when:
  - match confidence is good enough
  - chapter coverage is dense enough
  - chapter numbering looks sane enough
- add a coverage heuristic:
  - number of numeric chapters found
  - continuity of chapter numbers
  - ratio of found chapters relative to expected range
  - suspicious gaps at beginning/end

### Result
The tool should prefer:
- `partial source coverage`

over:
- giant fake missing lists

### Likely files
- `manga_finder/chapters.py` or equivalent
- `manga_finder/sites/base.py`
- site adapters that produce chapter lists

---

## Priority 3 — Expand source-specific extraction

### Objective
Stop assuming all sites behave the same.

### Tasks
#### MangaHere
- inspect for hidden/full chapter list behavior
- check for XHR/API calls on series pages
- tighten chapter parsing rules per page structure

#### WeebDex
- inspect for alternate/full list source
- determine whether search, detail page, or chapter feed is the real bottleneck
- decide whether adapter should be fixed, downgraded, or sidelined

#### MangaBuddy
- keep using hidden endpoint
- harden fallback behavior when endpoint fails
- verify endpoint coverage on multiple titles, not just one

### Result
Each site becomes less brittle because it has site-specific handling.

### Likely files
- `manga_finder/sites/mangahere.py`
- `manga_finder/sites/weebdex.py`
- `manga_finder/sites/mangabuddy.py`

---

## Priority 4 — Improve title intelligence

### Objective
Reduce wrong-nearby matches and improve alias handling.

### Tasks
- formalize normalization pipeline:
  - lowercase
  - punctuation normalization
  - apostrophe normalization
  - whitespace normalization
  - subtitle trimming rules
- expand alias/transliteration map
- add generated search variants:
  - canonical title
  - punctuation-stripped title
  - title before `:` / `~` / `,`
  - known English alias
  - known romaji alias
- strengthen rejection penalties for:
  - anthology
  - doujinshi
  - DJ
  - fan-colored
  - parody/spinoff collections
- add token-overlap sanity checks so weak fuzzy matches don’t pass too easily

### Result
Better matching quality before chapter parsing even starts.

### Likely files
- `manga_finder/matching.py`
- `manga_finder/sites/base.py`
- any alias/reference files

---

## Priority 5 — Distinguish main chapters from extras

### Objective
Avoid comparing apples to oranges.

### Tasks
- classify chapter labels into buckets:
  - main
  - decimal
  - special
  - extra
  - omake
  - unknown
- perform mainline gap inference primarily on `main`
- expose extras separately in output
- avoid treating side material as proof of mismatch

### Result
Counts become more interpretable, especially versus user-provided expected chapter counts.

### Likely files
- chapter parsing/normalization module
- site adapter cleanup logic
- output/report formatting

---

## Priority 6 — Benchmark suite improvement

### Objective
Measure quality changes instead of guessing.

### Tasks
- expand benchmark set into categories:
  - easy exact titles
  - romaji ↔ English alias titles
  - punctuation-heavy titles
  - comma-heavy titles
  - anthology-polluted titles
  - specials/decimal-heavy titles
  - long isekai titles
- keep expected outcomes for:
  - best-known title match
  - acceptable confidence range
  - expected chapter coverage pattern
- make regression runs easy to repeat

### Result
Future improvements become testable and less anecdotal.

### Likely files
- `benchmark_titles.py`
- benchmark CSV/test fixtures
- worklog/docs

---

## Priority 7 — Per-site health reporting

### Objective
Be explicit about source quality.

### Tasks
Track, per site:
- search quality
- full chapter availability
- chapter parsing reliability
- known truncation behavior
- known hidden endpoint availability
- recommended use case

### Result
Users can interpret results in context instead of assuming all sources are equal.

### Likely files
- README
- site metadata/config
- output formatting path

---

## Suggested immediate implementation passes

## Pass A — Honesty + confidence
Do first.

### Scope
- add confidence score
- add partial/suspect flags
- suppress gap inference when confidence/coverage are weak
- update output labels and README examples

### Success condition
Tool stops overclaiming missing chapters from thin data.

---

## Pass B — Source deepening
Do second.

### Scope
- probe MangaHere hidden/full chapter behavior
- probe WeebDex hidden/full chapter behavior
- validate MangaBuddy endpoint on more titles

### Success condition
At least one more source gets materially better chapter coverage or is explicitly downgraded if not worth trusting.

---

## Pass C — Match quality
Do third.

### Scope
- stronger alias map
- stronger rejection logic
- tighter normalization

### Success condition
Fewer wrong-family matches and fewer misleading “good enough” fuzzy matches.

---

## Pass D — Main vs extra chapter logic
Do fourth.

### Scope
- chapter type classification
- output counts by category
- gap inference only on reliable mainline chapter sequences

### Success condition
Expected counts and reported counts become much easier to interpret.

---

## Immediate next files I’d inspect/edit

- `manga_finder/matching.py`
- `manga_finder/sites/base.py`
- `manga_finder/sites/mangabuddy.py`
- `manga_finder/sites/mangahere.py`
- `manga_finder/sites/weebdex.py`
- `README.md`
- `benchmark_titles.py`
- `WORKLOG-2026-03-11.md`

---

## Definition of “meaningfully better”

The tool is meaningfully better when:
- obvious wrong-family matches are rare
- partial chapter lists are labeled honestly
- missing-chapter output is conservative instead of dramatic
- MangaDex + MangaBuddy + at least one more source are consistently useful
- benchmark regressions show improvement, not just isolated wins

---

## Bottom line

The next best version of manga-finder is not just “scrape more pages.”
It should be:
- more skeptical
- more source-aware
- more explicit about uncertainty
- better at separating incomplete evidence from real missing chapters
