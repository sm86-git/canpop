# Canpop dashboard roadmap

Release verification and shareable views are live. The source and period labels are ready for review. Reader testing is planned. CSV export is a future item with no scheduled release. [Release verification PR](https://github.com/sm86-git/canpop/pull/1)

## What would make this phase worth shipping?

A reader can send a demographic comparison to a colleague. The colleague can reopen the intended view and identify the actual period and Statistics Canada source behind a figure.

Statistics Canada can revise a historical observation. A link restores the view using the current published data.

## 1. Finish shareable views

[PR #2](https://github.com/sm86-git/canpop/pull/2) merged as `76dd668`. [Production deployment](https://github.com/sm86-git/canpop/actions/runs/49136878633) succeeded.

- [x] Passed 60 default tests and six Chromium cases, including clipboard denial, desktop and mobile. The frontend suite covers older links, invalid options and a jurisdiction unavailable for the selected period.
- [x] Verified the archive checksum and matched all 18 live files to the release. The revision report showed zero changed values or ZIP hashes.
- [x] Reopened a [copied view](https://sm86-git.github.io/canpop/#tab=balance&period=2024%2F2025&focus=New+Brunswick&scale=count&sort=births.desc) in a fresh tab. The original and reopened views agreed on the period, selected province, scale, descending sort and Ontario birth count of 145,453.

## 2. Make shared figures easy to check

This change adds source and period labels to the Balance table and GDP comparison.

- [x] Added Statistics Canada links, the dashboard build time in UTC and a revision notice to the Balance table and GDP comparison.
- [x] Show the matched population period and GDP comparison years. With 2025/2026 selected and GDP ending in 2025, the chart and explanation both identify 2024/2025. Clear the explanation when the comparison is unavailable.
- [x] Passed 60 default tests and the frontend checks covering 880 renders. Verified keyboard navigation and checked both panels in 390 px and 1440 px frames in the in-app browser.
- [ ] Verify Chromium coverage in CI and confirm the labels on the public dashboard after deployment.

## 3. Test shared views with readers

Give two readers a task without coaching. Have one share a historical comparison and the other recover the figure and identify the actual period and source from the dashboard. If either chooses the wrong period or assumes a link freezes the data, fix that first.

## Future roadmap · CSV export

Revisit when readers report a recurring need to reuse the selected Balance table in a spreadsheet. If prioritized, start with the Balance table for the selected period and geography scope. The CSV should preserve the displayed values and identify the build that supplied them.

- [ ] Generate CSV in the browser from the same rows used to render the table. Preserve selected period, geography scope and row order. Carry the build timestamp, units and source table IDs. Keep missing observations distinct from zero.
- [ ] Compare parsed downloads against the source rows for a historical period and the latest period, with territories both included and excluded. Cover the 1990/1991 to 1991/1992 geography change, negative values and non-default sorting.
- [ ] Reopen the shared link and export again against the same build. Require identical data. With a revised fixture, confirm the new export identifies the new build and changed value.

## Scope for future changes

Keep the five tabs, static hosting, release checks and 600,000-byte compressed JSON budget. Defer new datasets, permanent snapshots and general chart exports until there is evidence they solve a reader problem. Track the Node.js action warnings as a separate maintenance change.
