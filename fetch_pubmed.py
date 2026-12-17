import argparse
from datetime import datetime, timezone
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
PUBMED_WEB_BASE = "https://pubmed.ncbi.nlm.nih.gov"
NCBI_TOOL = "pastlight_pubmed_biomed_cli"
NCBI_EMAIL = "he2619522@gmail.com"
USER_AGENT = "PastLight-PubMedBiomedCLI/1.0 (+https://pastlight.dev/)"
APIFY_ACTOR_URL = "https://apify.com/zhengheee/pubmed-biomed-diff"
PASTLIGHT_URL = "https://pastlight.dev/"
DEFAULT_QUERY = "(oncology OR immunotherapy OR gene therapy OR clinical trial) AND hasabstract[text]"

MONTH_MAP = {
    "jan": "01",
    "feb": "02",
    "mar": "03",
    "apr": "04",
    "may": "05",
    "jun": "06",
    "jul": "07",
    "aug": "08",
    "sep": "09",
    "oct": "10",
    "nov": "11",
    "dec": "12",
}
PRIORITY_RANK = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}


def clean_text(val):
    if val is None:
        return ""
    return re.sub(r"\s+", " ", str(val)).strip()


def elem_text(el):
    if el is None:
        return ""
    return clean_text("".join(el.itertext()))


def extract_emails(text):
    if not text:
        return []
    found = re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", str(text))
    unique = []
    seen = set()
    for raw in found:
        em = raw.rstrip(".,;)]").lower()
        if em and em not in seen:
            seen.add(em)
            unique.append(em)
    return unique


def parse_pub_date(art):
    block = art.find(".//Article/ArticleDate")
    pub_block = art.find(".//JournalIssue/PubDate")
    use_block = block if block is not None else pub_block
    year = clean_text(use_block.findtext("Year")) if use_block is not None else ""
    if not year and pub_block is not None:
        year = clean_text(pub_block.findtext("Year"))
    if not re.match(r"^\d{4}$", year):
        med = clean_text(pub_block.findtext("MedlineDate")) if pub_block is not None else ""
        ym = re.search(r"(\d{4})", med)
        return (f"{ym.group(1)}-01-01", int(ym.group(1))) if ym else (None, None)
    raw_m = clean_text(use_block.findtext("Month")) if use_block is not None else ""
    if not raw_m and pub_block is not None:
        raw_m = clean_text(pub_block.findtext("Month"))
    raw_d = clean_text(use_block.findtext("Day")) if use_block is not None else ""
    if not raw_d and pub_block is not None:
        raw_d = clean_text(pub_block.findtext("Day"))
    if re.match(r"^\d{1,2}$", raw_m):
        mm = raw_m.zfill(2)
    else:
        mm = MONTH_MAP.get(raw_m[:3].lower(), "01")
    dd = raw_d.zfill(2) if re.match(r"^\d{1,2}$", raw_d) else "01"
    return f"{year}-{mm}-{dd}", int(year)


def compute_snapshot_sha256(record):
    canonical = {
        "pmid": record["pmid"],
        "doi": record["doi"],
        "title": record["title"],
        "journal_iso": record["journal_iso"],
        "pub_date": record["pub_date"],
        "publication_types": record["publication_types"],
        "clinical_trial_nct_ids": record["clinical_trial_nct_ids"],
        "grant_ids": record["grant_ids"],
        "corresponding_email": record["corresponding_email"],
    }
    encoded = json.dumps(canonical, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def classify_article(record):
    flags = []
    ptypes = " | ".join(record["publication_types"])
    if re.search(r"phase iii|phase ii|randomized controlled trial|controlled clinical trial|clinical trial", ptypes, re.I):
        flags.append("PHASE_III_OR_RCT")
    if re.search(r"meta-analysis|systematic review", ptypes, re.I):
        flags.append("META_ANALYSIS_OR_REVIEW")
    if record["clinical_trial_nct_ids"]:
        flags.append("LINKED_CLINICAL_TRIAL")
    if record["grant_ids"]:
        flags.append("FUNDED_RESEARCH")
    if record["corresponding_email"]:
        flags.append("CORRESPONDING_EMAIL_FOUND")
    if record["chemicals_substances"]:
        flags.append("DRUG_OR_TARGET_TAGGED")

    priority = "LOW"
    if (
        "LINKED_CLINICAL_TRIAL" in flags
        or ("PHASE_III_OR_RCT" in flags and ("FUNDED_RESEARCH" in flags or "CORRESPONDING_EMAIL_FOUND" in flags))
        or ("FUNDED_RESEARCH" in flags and "CORRESPONDING_EMAIL_FOUND" in flags)
    ):
        priority = "HIGH"
    elif any(f in flags for f in ("PHASE_III_OR_RCT", "META_ANALYSIS_OR_REVIEW", "FUNDED_RESEARCH", "CORRESPONDING_EMAIL_FOUND")):
        priority = "MEDIUM"
    return priority, flags


def parse_pubmed_article(art):
    pmid = clean_text(art.findtext(".//MedlineCitation/PMID"))
    if not pmid:
        return None
    title = elem_text(art.find(".//ArticleTitle")) or f"PMID {pmid}"
    abs_parts = []
    for ab in art.findall(".//Abstract/AbstractText"):
        txt = elem_text(ab)
        if not txt:
            continue
        lbl = ab.attrib.get("Label")
        abs_parts.append(f"{lbl}: {txt}" if lbl else txt)
    full_abs = " ".join(abs_parts)
    abstract_text = full_abs[:1200] if full_abs else None

    journal_title = elem_text(art.find(".//Journal/Title")) or None
    journal_iso = elem_text(art.find(".//Journal/ISOAbbreviation")) or journal_title
    pub_date, pub_year = parse_pub_date(art)

    doi = None
    pmcid = None
    for aid in art.findall(".//PubmedData/ArticleIdList/ArticleId"):
        id_type = (aid.attrib.get("IdType") or "").lower()
        val = elem_text(aid)
        if id_type == "doi" and val and not doi:
            doi = val
        elif id_type == "pmc" and val and not pmcid:
            pmcid = val

    ptypes = []
    seen_pt = set()
    for pt in art.findall(".//PublicationTypeList/PublicationType"):
        t = elem_text(pt)
        if t and t not in seen_pt:
            seen_pt.add(t)
            ptypes.append(t)

    authors = []
    all_emails = []
    seen_em = set()
    corr_author = None
    corr_email = None
    primary_aff = None
    for au in art.findall(".//AuthorList/Author"):
        last = elem_text(au.find("LastName"))
        fore = elem_text(au.find("ForeName"))
        coll = elem_text(au.find("CollectiveName"))
        name = f"{fore} {last}".strip() if (fore and last) else (last or coll)
        if name and len(authors) < 10:
            authors.append(name)
        affs = [elem_text(a) for a in au.findall(".//Affiliation") if elem_text(a)]
        if not primary_aff and affs:
            primary_aff = affs[0]
        for aff in affs:
            for em in extract_emails(aff):
                if em not in seen_em:
                    seen_em.add(em)
                    all_emails.append(em)
                if not corr_email:
                    corr_email = em
                    corr_author = name or None

    grant_ids = []
    seen_gid = set()
    grant_agencies = []
    seen_ag = set()
    for g in art.findall(".//GrantList/Grant"):
        gid = elem_text(g.find("GrantID"))
        ag = elem_text(g.find("Agency"))
        if gid and gid not in seen_gid:
            seen_gid.add(gid)
            grant_ids.append(gid)
        if ag and ag not in seen_ag:
            seen_ag.add(ag)
            grant_agencies.append(ag)

    nct_set = set()
    for acc in art.findall(".//DataBankList/DataBank/AccessionNumberList/AccessionNumber"):
        v = elem_text(acc).upper()
        if re.match(r"^NCT\d{8}$", v):
            nct_set.add(v)
    for m in re.findall(r"\bNCT\d{8}\b", f"{title} {full_abs}", re.I):
        nct_set.add(m.upper())
    nct_ids = sorted(nct_set)

    mesh_terms = []
    seen_m = set()
    for d in art.findall(".//MeshHeadingList/MeshHeading/DescriptorName"):
        t = elem_text(d)
        if t and t not in seen_m:
            seen_m.add(t)
            mesh_terms.append(t)
    mesh_terms = mesh_terms[:15]

    chems = []
    seen_c = set()
    for c in art.findall(".//ChemicalList/Chemical/NameOfSubstance"):
        t = elem_text(c)
        if t and t not in seen_c:
            seen_c.add(t)
            chems.append(t)
    chems = chems[:15]

    record = {
        "pmid": pmid,
        "doi": doi,
        "pmcid": pmcid,
        "priority": "LOW",
        "signal_flags": [],
        "title": title,
        "journal_title": journal_title,
        "journal_iso": journal_iso,
        "pub_date": pub_date,
        "pub_year": pub_year,
        "publication_types": ptypes,
        "clinical_trial_nct_ids": nct_ids,
        "grant_ids": grant_ids,
        "grant_agencies": grant_agencies,
        "mesh_terms": mesh_terms,
        "chemicals_substances": chems,
        "corresponding_author": corr_author,
        "corresponding_email": corr_email,
        "all_emails": all_emails,
        "primary_affiliation": primary_aff,
        "authors": authors,
        "abstract_text": abstract_text,
        "pubmed_url": f"{PUBMED_WEB_BASE}/{pmid}/",
        "doi_url": f"https://doi.org/{urllib.parse.quote(doi, safe='/:')}" if doi else None,
    }
    priority, flags = classify_article(record)
    record["priority"] = priority
    record["signal_flags"] = flags
    record["snapshot_sha256"] = compute_snapshot_sha256(record)
    return record


def get_bytes(url, max_attempts=3, timeout=25):
    headers = {"User-Agent": USER_AGENT}
    last_err = None
    for attempt in range(1, max_attempts + 1):
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as err:
            last_err = err
            if err.code in (429, 500, 502, 503, 504) and attempt < max_attempts:
                time.sleep(1.0 * attempt)
                continue
            raise
        except Exception as err:
            last_err = err
            if attempt < max_attempts:
                time.sleep(1.0 * attempt)
                continue
            raise
    raise RuntimeError(f"NCBI request failed: {last_err}")


def fetch_pubmed_signals(
    query=DEFAULT_QUERY,
    publication_types=None,
    days_back=30,
    sort_by="relevance",
    only_actionable=False,
    limit=30,
):
    now_dt = datetime.now(timezone.utc)
    clean_q = clean_text(query) or DEFAULT_QUERY
    clean_pts = [clean_text(x) for x in (publication_types or []) if clean_text(x)]
    if clean_pts:
        pt_expr = " OR ".join(f'"{pt.replace(chr(34), "")}"[pt]' for pt in clean_pts)
        effective_term = f"({clean_q}) AND ({pt_expr})"
    else:
        effective_term = clean_q

    capped_limit = max(1, min(200, int(limit)))
    fetch_target = min(200, max(40, capped_limit * 2)) if only_actionable else capped_limit

    es_params = urllib.parse.urlencode(
        {
            "db": "pubmed",
            "term": effective_term,
            "reldate": str(max(1, min(365, int(days_back)))),
            "datetype": "pdat",
            "retmode": "json",
            "retmax": str(fetch_target),
            "sort": "pub+date" if sort_by == "pub_date" else "relevance",
            "tool": NCBI_TOOL,
            "email": NCBI_EMAIL,
        }
    )
    es_data = json.loads(get_bytes(f"{ESEARCH_URL}?{es_params}").decode("utf-8"))
    id_list = (es_data.get("esearchresult") or {}).get("idlist") or []
    total_upstream = int((es_data.get("esearchresult") or {}).get("count") or 0)

    parsed = []
    chunk_size = 80
    for idx in range(0, len(id_list), chunk_size):
        time.sleep(0.42)
        chunk = id_list[idx : idx + chunk_size]
        ef_params = urllib.parse.urlencode(
            {
                "db": "pubmed",
                "id": ",".join(chunk),
                "retmode": "xml",
                "tool": NCBI_TOOL,
                "email": NCBI_EMAIL,
            }
        )
        xml_bytes = get_bytes(f"{EFETCH_URL}?{ef_params}")
        root = ET.fromstring(xml_bytes)
        for art in root.findall(".//PubmedArticle"):
            rec = parse_pubmed_article(art)
            if rec:
                parsed.append(rec)

    deduped = []
    seen = set()
    for rec in parsed:
        if rec["pmid"] in seen:
            continue
        seen.add(rec["pmid"])
        if only_actionable and not (rec["corresponding_email"] or rec["grant_ids"] or rec["clinical_trial_nct_ids"]):
            continue
        deduped.append(rec)
        if len(deduped) >= capped_limit:
            break

    deduped.sort(key=lambda r: (PRIORITY_RANK.get(r["priority"], 0), r["pub_date"] or ""), reverse=True)
    summary = {
        "returned_records": len(deduped),
        "with_nct_count": sum(1 for r in deduped if r["clinical_trial_nct_ids"]),
        "with_grant_count": sum(1 for r in deduped if r["grant_ids"]),
        "with_email_count": sum(1 for r in deduped if r["corresponding_email"]),
        "with_drug_targets_count": sum(1 for r in deduped if r["chemicals_substances"]),
        "high_priority_count": sum(1 for r in deduped if r["priority"] == "HIGH"),
        "total_matching_upstream": total_upstream,
        "queried_at_utc": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return {"summary": summary, "records": deduped}


def render_markdown(result):
    s = result["summary"]
    lines = [
        "# PubMed Clinical Trials, Drugs & Grants Signals Brief",
        "",
        f"- **Queried (UTC)**: `{s['queried_at_utc']}`",
        f"- **Returned**: `{s['returned_records']}` (of `{s['total_matching_upstream']}` upstream matches)",
        f"- **High Priority**: `{s['high_priority_count']}` | **Linked NCT Trials**: `{s['with_nct_count']}` | **Funded Grants**: `{s['with_grant_count']}` | **Corresponding Emails**: `{s['with_email_count']}` | **Drug/Target Tagged**: `{s['with_drug_targets_count']}`",
        "",
        "| Priority | PMID & Title | Journal | Pub Date | NCT IDs | Grant IDs | Author Email |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in result["records"]:
        safe_title = r["title"].replace("|", "/")[:64]
        link = f"[{r['pmid']}]({r['pubmed_url']}) — {safe_title}"
        journal = (r["journal_iso"] or "n/a").replace("|", "/")[:28]
        nct = ",".join(r["clinical_trial_nct_ids"][:2]) or "n/a"
        grants = ",".join(r["grant_ids"][:2]) or "n/a"
        email = (r["corresponding_email"] or "n/a").replace("|", "/")[:32]
        lines.append(f"| `{r['priority']}` | {link} | {journal} | `{r['pub_date'] or 'n/a'}` | `{nct}` | `{grants}` | `{email}` |")
    lines.extend(
        [
            "",
            "---",
            f"Need hosted scheduling, webhook alerts, MCP integration, and biotech CRM sync? Run the hosted Apify Actor: {APIFY_ACTOR_URL}",
            f"Built by Past Light — {PASTLIGHT_URL}",
        ]
    )
    return "\n".join(lines) + "\n"


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="fetch_pubmed.py",
        description="Fetch high-signal PubMed clinical trials, grants, drug targets & author emails via official NCBI E-utilities.",
    )
    parser.add_argument("--query", default=DEFAULT_QUERY)
    parser.add_argument("--pub-types", default="")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--sort", choices=["relevance", "pub_date"], default="relevance")
    parser.add_argument("--actionable-only", action="store_true")
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument("--out", default="")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    pts = [x.strip() for x in args.pub_types.split(",") if x.strip()]
    result = fetch_pubmed_signals(
        query=args.query,
        publication_types=pts,
        days_back=args.days,
        sort_by=args.sort,
        only_actionable=args.actionable_only,
        limit=args.limit,
    )
    output = json.dumps(result, indent=2) + "\n" if args.as_json else render_markdown(result)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(output)
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
