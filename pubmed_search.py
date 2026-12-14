"""PubMed search tool using NCBI E-utilities."""
import json
import re
import xml.etree.ElementTree as ET

import requests

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
UA = "ScientificResearchMCP/1.0 (PubMed literature search)"


def _text(node, path):
    found = node.find(path)
    return "".join(found.itertext()).strip() if found is not None else ""


def _date(node):
    if node is None:
        return ""
    parts = []
    for key in ("Year", "Month", "Day", "MedlineDate"):
        value = _text(node, key)
        if value:
            parts.append(value)
    return " ".join(parts)


def register_pubmed_tools(mcp):
    @mcp.tool()
    def research_search_pubmed(query: str, max_results: int = 10,
                               date_from: str = "", date_to: str = "") -> str:
        """Search PubMed and retrieve citation records with abstracts when available.

        Supply a PubMed query, including field tags and MeSH terms where useful,
        e.g. (Anorectal Malformations[MeSH Terms]) AND (Urinary Bladder, Neurogenic[MeSH Terms]).
        Optional date_from/date_to use YYYY/MM/DD or YYYY format and filter publication date.
        Returns PMID, title, authors, journal, publication date, DOI, publication types,
        MeSH headings, abstract, total hit count, and PubMed query translation.
        This retrieves PubMed records/abstracts, not necessarily full-text articles.
        Use research_read_pdf or research_read_webpage for accessible full text.
        Do not interpret absence from PubMed as proof that no study exists.
        """
        term = (query or "").strip()
        if not term:
            return json.dumps({"error": "Укажите поисковый запрос PubMed."}, ensure_ascii=False)
        try:
            limit = max(1, min(int(max_results), 30))
        except (TypeError, ValueError):
            limit = 10
        params = {"db": "pubmed", "term": term, "retmode": "xml",
                  "retmax": str(limit), "sort": "relevance"}
        if date_from or date_to:
            if not (date_from and date_to):
                return json.dumps({"error": "Для фильтра по дате укажите обе границы: date_from и date_to."}, ensure_ascii=False)
            date_pattern = re.compile(r"^\d{4}(?:/\d{2}(?:/\d{2})?)?$")
            if not date_pattern.fullmatch(date_from) or not date_pattern.fullmatch(date_to):
                return json.dumps({"error": "Формат дат: YYYY, YYYY/MM или YYYY/MM/DD."}, ensure_ascii=False)
            params.update({"mindate": date_from, "maxdate": date_to, "datetype": "pdat"})
        try:
            response = requests.get(BASE + "esearch.fcgi", params=params,
                                    headers={"User-Agent": UA}, timeout=20)
            response.raise_for_status()
            root = ET.fromstring(response.content)
            count = int(_text(root, "Count") or 0)
            ids = [_text(x, ".") for x in root.findall("./IdList/Id")]
            translation = _text(root, "QueryTranslation")
            if not ids:
                return json.dumps({
                    "query": term, "query_translation": translation,
                    "total_count": count, "returned_count": 0, "results": [],
                    "source": "PubMed / NCBI E-utilities"
                }, ensure_ascii=False, indent=2)
            fetch = requests.get(BASE + "efetch.fcgi",
                                 params={"db": "pubmed", "id": ",".join(ids),
                                         "retmode": "xml"},
                                 headers={"User-Agent": UA}, timeout=30)
            fetch.raise_for_status()
            records_root = ET.fromstring(fetch.content)
            records = []
            for article in records_root.findall(".//PubmedArticle"):
                citation = article.find("./MedlineCitation")
                art = citation.find("./Article") if citation is not None else None
                if art is None:
                    continue
                pmid = _text(citation, "PMID") if citation is not None else ""
                title_node = art.find("ArticleTitle")
                title = "".join(title_node.itertext()).strip() if title_node is not None else ""
                authors = []
                for author in art.findall("./AuthorList/Author"):
                    collective = _text(author, "CollectiveName")
                    name = " ".join(x for x in [_text(author, "ForeName"), _text(author, "LastName")] if x)
                    if collective or name:
                        authors.append(collective or name)
                journal = _text(art, "./Journal/Title")
                pubdate_node = art.find("./Journal/JournalIssue/PubDate")
                pubdate = _date(pubdate_node)
                abstract_parts = []
                for part in art.findall("./Abstract/AbstractText"):
                    label = part.attrib.get("Label") or part.attrib.get("NlmCategory") or ""
                    value = "".join(part.itertext()).strip()
                    if value:
                        abstract_parts.append((label + ": " if label else "") + value)
                doi = ""
                for article_id in article.findall("./PubmedData/ArticleIdList/ArticleId"):
                    if article_id.attrib.get("IdType") == "doi":
                        doi = (article_id.text or "").strip()
                        break
                pub_types = [x.text.strip() for x in art.findall("./PublicationTypeList/PublicationType") if x.text]
                mesh = []
                for heading in citation.findall("./MeshHeadingList/MeshHeading"):
                    descriptor = _text(heading, "DescriptorName")
                    qualifiers = [_text(q, ".") for q in heading.findall("./QualifierName")]
                    if descriptor:
                        mesh.append(descriptor + (": " + ", ".join(qualifiers) if qualifiers else ""))
                records.append({
                    "pmid": pmid,
                    "title": title,
                    "authors": authors,
                    "journal": journal,
                    "publication_date": pubdate,
                    "doi": doi,
                    "publication_types": pub_types,
                    "mesh_headings": mesh,
                    "abstract": "\n".join(abstract_parts),
                    "pubmed_url": "https://pubmed.ncbi.nlm.nih.gov/" + pmid + "/" if pmid else ""
                })
            return json.dumps({
                "query": term,
                "query_translation": translation,
                "total_count": count,
                "returned_count": len(records),
                "date_filter": {"from": date_from or None, "to": date_to or None},
                "source": "PubMed / NCBI E-utilities",
                "results": records,
                "limitations": [
                    "PubMed records and abstracts are not equivalent to full-text access.",
                    "Search results depend on the query and PubMed indexing; this is not an exhaustive search of all scholarly databases.",
                    "Publication types and MeSH headings may be absent for newly indexed records."
                ]
            }, ensure_ascii=False, indent=2)
        except Exception as exc:
            return json.dumps({"query": term, "error": type(exc).__name__ + ": " + str(exc)[:400],
                               "source": "PubMed / NCBI E-utilities"}, ensure_ascii=False)
