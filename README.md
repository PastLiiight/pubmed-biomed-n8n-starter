# PubMed Clinical Trials, Drugs & Grants Radar — Open-Source CLI, Daily Live Index & n8n Workflow

Track **live PubMed biomedical literature, linked ClinicalTrials.gov `NCT` identifiers, NIH/pharma Grant IDs, corresponding author emails, MeSH descriptors, and chemical/drug targets** straight from official **NCBI PubMed E-utilities** — **zero API keys, zero HTML scraping, zero dependencies**.

- **Daily Auto-Updated Live Index**: Browse [`LIVE-PUBMED-SIGNALS.md`](./LIVE-PUBMED-SIGNALS.md) (refreshed daily at `08:35 UTC` via GitHub Actions).
- **Hosted Cloud API / MCP / Scheduled Runs**: **[PubMed Clinical Trials, Drugs & Grants Radar on Apify](https://apify.com/zhengheee/pubmed-biomed-diff)**
- **Built by**: [Past Light](https://pastlight.dev/)

## Quick Start (Zero-Dependency Python 3 CLI)

```bash
python fetch_pubmed.py --limit 25
```

Filter for oncology / CAR-T / GLP-1 articles containing corresponding author emails, Grant IDs, or linked NCT trials:

```bash
python fetch_pubmed.py --query "(CAR-T OR GLP-1 OR antibody-drug conjugate) AND hasabstract[text]" --actionable-only --days 60 --json
```

Filter strictly for Randomized Controlled Trials or Phase III clinical trials:

```bash
python fetch_pubmed.py --pub-types "Randomized Controlled Trial,Clinical Trial, Phase III" --days 45 --out pubmed-trials.md
```

## Import the 5-Node n8n Alert Workflow

1. Open n8n -> **Workflows** -> **Import from File** -> select [`n8n-pubmed-biomed-alert.json`](./n8n-pubmed-biomed-alert.json).
2. Configure two environment variables:
   - `APIFY_API_TOKEN`: your Apify personal token (calls `zhengheee~pubmed-biomed-diff`).
   - `ALERT_WEBHOOK_URL`: Slack Incoming Webhook, Microsoft Teams, Discord, or biotech CRM webhook.
3. Customize `query`, `publicationTypes`, `daysBack`, or `onlyWithEmailOrGrants` inside **Run Apify PubMed Biomed Diff**.
4. Activate for automated daily `HIGH`-priority PubMed clinical trial, grant, and author lead alerts with SHA-256 diff hashes.

## Complete Life Sciences Intelligence Quartet by Past Light

1. **Biomedical Literature, Grants & Targets (PubMed — this repo)**: `https://apify.com/zhengheee/pubmed-biomed-diff`
2. **Clinical Trials Protocol & Status Diff**: `https://apify.com/zhengheee/clinical-trials-diff`
3. **FDA 510(k), PMA & Drugs@FDA Approvals Diff**: `https://apify.com/zhengheee/fda-approvals-clearances-diff`
4. **US FDA & EU Safety Recalls Monitor**: `https://apify.com/zhengheee/fda-eu-recall-monitor`

## License

MIT — see [LICENSE](./LICENSE).
