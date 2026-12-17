import argparse
import os
import sys

from fetch_pubmed import APIFY_ACTOR_URL, PASTLIGHT_URL, fetch_pubmed_signals


def build_live_index(limit=30):
    result = fetch_pubmed_signals(
        days_back=30,
        sort_by="relevance",
        only_actionable=False,
        limit=limit,
    )
    s = result["summary"]
    records = result["records"]

    lines = [
        "# Live PubMed Clinical Trials, Drugs & Grants Signals Index",
        "",
        "Automatically refreshed daily at **08:35 UTC** directly from official **NCBI PubMed E-utilities** (`esearch.fcgi` + `efetch.fcgi` XML) — zero API keys, zero HTML scraping.",
        "",
        f"- **Last Refreshed (UTC)**: `{s['queried_at_utc']}`",
        f"- **Matching Upstream Articles (Last 30d)**: `{s['total_matching_upstream']}`",
        f"- **Snapshot Coverage**: `{s['returned_records']}` high-signal articles",
        f"- **High Priority**: `{s['high_priority_count']}` | **Linked NCT Trials**: `{s['with_nct_count']}` | **Grant-Funded**: `{s['with_grant_count']}` | **Corresponding Emails**: `{s['with_email_count']}` | **Drug/Target Tagged**: `{s['with_drug_targets_count']}`",
        "",
        f"> Need custom therapeutic-area queries, scheduled cloud runs, MCP tool calls, or automated Slack/CRM biotech lead routing? Run the hosted Apify Actor: **[{APIFY_ACTOR_URL}]({APIFY_ACTOR_URL})**",
        "",
        "## Latest High-Signal Biomedical Publications",
        "",
        "| Priority | PMID & Title | Journal | Pub Date | NCT IDs | Grant IDs | Drugs / Targets | Corresponding Email | SHA-256 (12) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]

    for r in records:
        safe_title = r["title"].replace("|", "/").replace("\n", " ")[:58]
        link = f"[{r['pmid']}]({r['pubmed_url']}) — {safe_title}"
        journal = (r["journal_iso"] or "n/a").replace("|", "/")[:24]
        nct = ",".join(r["clinical_trial_nct_ids"][:2]) or "n/a"
        grants = ",".join(r["grant_ids"][:2]) or "n/a"
        drugs = ", ".join(r["chemicals_substances"][:2]).replace("|", "/")[:28] or "n/a"
        email = (r["corresponding_email"] or "n/a").replace("|", "/")[:30]
        lines.append(
            f"| `{r['priority']}` | {link} | {journal} | `{r['pub_date'] or 'n/a'}` | `{nct}` | `{grants}` | {drugs} | `{email}` | `{r['snapshot_sha256'][:12]}` |"
        )

    lines.extend(
        [
            "",
            "## Priority Signal Definitions",
            "",
            "- `LINKED_CLINICAL_TRIAL`: Explicitly linked to one or more ClinicalTrials.gov `NCT` identifiers.",
            "- `PHASE_III_OR_RCT`: Tagged as Phase II/III Clinical Trial or Randomized Controlled Trial.",
            "- `FUNDED_RESEARCH`: Includes official NIH/agency Grant IDs.",
            "- `CORRESPONDING_EMAIL_FOUND`: Extracts corresponding author email directly from affiliation metadata.",
            "- `DRUG_OR_TARGET_TAGGED`: Indexed with NCBI chemical substances / therapeutic targets.",
            "",
            "---",
            f"Hosted API & n8n Actor: {APIFY_ACTOR_URL} | Past Light: {PASTLIGHT_URL}",
        ]
    )
    return "\n".join(lines) + "\n"


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="update_index.py",
        description="Regenerate LIVE-PUBMED-SIGNALS.md from official NCBI PubMed E-utilities.",
    )
    parser.add_argument("--output", default="LIVE-PUBMED-SIGNALS.md")
    parser.add_argument("--limit", type=int, default=30)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    content = build_live_index(limit=args.limit)
    out_dir = os.path.dirname(os.path.abspath(args.output))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(content)
    sys.stdout.write(f"Wrote {args.output} ({len(content)} bytes)\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
