# Codex human-proxy decision -- NIER blocker path (2026-04-14 19:38)

Under the MAS "agent-proxy for human decisions" rule, the choice of how
to close the CyanoKR W2 NIER blocker was delegated to Codex (senior
architect role). Codex was given three options (A: data.go.kr
subscription on dataset 15118794; B: Playwright scraping; C: scope
reduction to drop NIER altogether) and asked for a single-path
recommendation optimised for shipping speed without dropping below the
current Codex MINOR verdict.

## Codex recommendation

> "Choose A: submit the data.go.kr application for dataset 15118794
> immediately and treat the 1-3 business-day wait as the cheapest way to
> unlock the remaining high-value evidence with the lowest long-term
> maintenance cost. Option B is an acceptable secondary hedge only:
> build or keep a minimal Playwright fallback narrowly scoped to
> harvesting enough NIER records to keep W2 moving if approval stalls
> beyond the wait window, but do not make scraping the primary
> architecture because it is operationally fragile, slower per run, and
> creates a reviewer-visible reproducibility weakness. Option C is the
> wrong trade because it buys speed by downgrading the paper's
> validation package exactly where the remaining placeholders are
> concentrated; that is how you slip from minor back toward major."

## Execution plan

Primary path (A) requires a click-through in the data.go.kr web console
that Claude cannot perform. The activation request text has been
prepared and is copy-paste ready for the principal investigator; see
`communication/research/datagokr_nier_request_text_20260414.md`.

Secondary hedge (B) lives entirely in code: a NIER-specific scaffold in
`src/io/nier_water_quality_playwright.py` (new) extends the existing
`algae_alert_playwright.py` pattern and is time-boxed to "attempt if the
data.go.kr subscription is still pending five business days after
submission". A unit test asserts the module imports and respects the
time-box.

## Do NOT

Do not adopt Option C without a second human-proxy vote. Scope
reduction flips the paper's Codex verdict back toward MAJOR; Codex
explicitly flagged this as the wrong trade.
