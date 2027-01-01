# Issue audit catalog — 2026-12-31

The [catalog](ISSUE_CATALOG_2026-12-31.tsv) records 100 distinct, actionable
gaps against the PRD, status, limitations and acceptance gates at baseline
commit `42396f3`. Each row contains a category, classification, title, work
statement and checkable acceptance condition. GitHub issues are the live
tracker; this file preserves the reviewed source catalog and makes incomplete
publication resumable without inventing new tickets.

Published 2027-01-01 UTC: all 100 catalog rows are live in the
[GitHub issue tracker](https://github.com/Siddhubn/googly-23/issues). A remote
audit matched every catalog title, work statement, acceptance condition,
category label and classification label. There are ten issues in each category.
Issue numbers span #57–#157; #82 is the pull request that merged this catalog.

| Category label | Requirement area | Catalog rows |
|---|---|---:|
| `area:identity` | MD-01 identity and trust | 10 |
| `area:discovery` | MD-02 discovery and networking | 10 |
| `area:messaging` | MD-03/04 messages and events | 10 |
| `area:rpc` | MD-05/07 RPC and capabilities | 10 |
| `area:files` | MD-06 file transfer | 10 |
| `area:sdk-cli` | MD-08 SDK, CLI and config | 10 |
| `area:tasks-agents` | MD-11/13 tasks and agents | 10 |
| `area:ai-mcp` | MD-10/12 local AI and MCP | 10 |
| `area:sync-extensions` | MD-14/15/16 sync and adapters | 10 |
| `area:release-quality` | MD-09/17/18 verification and release | 10 |

Classification uses GitHub's `bug`, `enhancement` and `documentation` labels,
plus repository `security` and `validation` labels. A validation ticket means
the acceptance evidence is missing; it does not assert a product failure. A
security ticket denotes hardening work or an unproven guarantee, not a claim
that an exploit was demonstrated. Public prereleases predate current source;
closing a ticket requires code or actual execution evidence, not a design
document alone.
