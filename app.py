"""FilingLens Streamlit research workspace."""
from __future__ import annotations

import os
import streamlit as st

from filinglens.documents import fetch_filings, fetch_submissions
from filinglens.evaluation import evaluate_retrieval
from filinglens.finance import annual_revenue, compare_annual
from filinglens.retrieval import FilingStore, answer_question
from filinglens.sec import fetch_companyfacts, normalize_cik


st.set_page_config(page_title="FilingLens | SEC Research", page_icon="◉", layout="wide")
st.markdown("""
<style>
  .stApp { background: #f5f7fb; color: #142238; }
  [data-testid="stSidebar"] { background: #0c1b2d; }
  [data-testid="stSidebar"] * { color: #eef5ff !important; }
  .hero { padding: 1.8rem 2rem; border-radius: 22px; background: linear-gradient(125deg,#0d2034,#17466a); color: white; margin: .5rem 0 1.3rem; }
  .hero h1 { font-size: 2.6rem; letter-spacing: -.04em; margin: 0; }
  .hero p { color: #c7d7e7; margin: .4rem 0 0; }
  .small-note { color: #617187; font-size: .88rem; }
  div[data-testid="stMetric"] { background: white; border: 1px solid #e2e8f0; border-radius: 14px; padding: 16px; }
</style>
<div class="hero"><h1>FilingLens</h1><p>Source-grounded SEC research, with each answer tied to the filing it came from.</p></div>
""", unsafe_allow_html=True)

def configured_agent() -> str | None:
    """Read SEC contact from local environment or Streamlit Cloud secrets."""
    value = os.getenv("SEC_USER_AGENT")
    try:
        value = value or st.secrets.get("SEC_USER_AGENT")
    except Exception:
        pass
    return value

agent = configured_agent()

with st.sidebar:
    st.markdown("## Research setup")
    cik_input = st.text_input("Company CIK", value="0000320193", help="Apple's CIK is 0000320193. Find other CIKs on SEC.gov.")
    filing_limit = st.slider("Recent filings to index", min_value=1, max_value=12, value=5)
    st.caption("The SEC requires an honest User-Agent with a real contact email.")
    configured = bool(agent)
    st.markdown("SEC contact: " + ("✅ configured" if configured else "⚠️ not configured"))

try:
    cik = normalize_cik(cik_input)
except ValueError as exc:
    st.error(str(exc))
    st.stop()

store = FilingStore()
tabs = st.tabs(["Company overview", "Ask the filings", "Indexed sources", "How it works"])

with tabs[0]:
    st.subheader("Financial facts from SEC XBRL")
    st.write("This view selects annual-duration revenue observations reported on 10-K filings. It keeps each original filing accession for traceability.")
    if st.button("Load company financials", type="primary"):
        try:
            payload = fetch_companyfacts(cik, user_agent=agent)
            facts = annual_revenue(payload)
            st.session_state["company_name"] = payload.get("entityName", "Company")
            st.session_state["annual_facts"] = [{"Fiscal period end": f.end, "Revenue (USD)": f.value, "Filed": f.filed, "Concept": f.concept, "Accession": f.accession} for f in facts]
            st.session_state["annual_comparisons"] = compare_annual(facts)
        except Exception as exc:
            st.error(f"Could not load SEC data: {exc}")
    if "annual_facts" in st.session_state:
        st.markdown(f"### {st.session_state.get('company_name', 'Company')}")
        st.dataframe(st.session_state["annual_facts"], use_container_width=True, hide_index=True)
        comparisons = st.session_state.get("annual_comparisons", [])
        if comparisons:
            st.markdown("#### Consecutive annual revenue comparisons")
            st.dataframe(comparisons, use_container_width=True, hide_index=True)
    st.caption("Reported XBRL observations may be restated. This is research support, not investment advice.")

with tabs[1]:
    st.subheader("Ask questions about indexed filings")
    st.write("FilingLens searches text you have indexed and returns matching passages with source links. It does not invent a summary when it cannot find evidence.")
    question = st.text_input("Your question", placeholder="What risks does the company describe for its supply chain?")
    c1, c2 = st.columns([1, 1])
    with c1:
        if st.button("Index recent 10-K and 10-Q filings", type="primary"):
            try:
                submissions = fetch_submissions(cik, user_agent=agent)
                company = submissions.get("name", "Company")
                filings = fetch_filings(submissions, limit=filing_limit)
                with st.spinner(f"Downloading and indexing up to {len(filings)} SEC filings…"):
                    result = store.index_filings(cik=cik, company=company, filings=filings, user_agent=agent)
                st.success(f"Indexed {len(result['indexed'])}; already present {len(result['skipped'])}; errors {len(result['errors'])}.")
                if result["errors"]:
                    st.warning("Some filings could not be indexed.")
                    st.json(result["errors"])
            except Exception as exc:
                st.error(f"Could not index filings: {exc}")
    with c2:
        if st.button("Find evidence"):
            if not question.strip():
                st.warning("Enter a question first.")
            elif store.stats()["passages"] == 0:
                st.warning("Index filings before asking a question.")
            else:
                result = answer_question(store, question, cik=cik)
                st.session_state["last_answer"] = result
    if "last_answer" in st.session_state:
        st.markdown("### Evidence-based response")
        st.info(st.session_state["last_answer"]["answer"])
        for source in st.session_state["last_answer"]["sources"]:
            st.markdown(f"**[{source['number']}] {source['company']} · {source['form']} · filed {source['filed']} · relevance {source['score']}**  \nAccession: `{source['accession']}` · [Open SEC filing]({source['url']})")
    st.caption("Answers are extractive passages ranked with BM25. A language model is not connected in this version.")

with tabs[2]:
    st.subheader("Local filing index")
    stats = store.stats()
    m1, m2 = st.columns(2)
    m1.metric("Indexed filings", stats["filings"])
    m2.metric("Searchable passages", stats["passages"])
    filings = store.list_filings(cik)
    if filings:
        st.dataframe([{ "Company": f["company"], "Form": f["form"], "Filed": f["filing_date"], "Report date": f["report_date"], "Accession": f["accession"], "SEC source": f["document_url"] } for f in filings], use_container_width=True, hide_index=True)
    else:
        st.info("No filings for this CIK have been indexed yet.")
    st.caption("The SQLite index is stored locally at .cache/filinglens.sqlite3 and is excluded from Git.")

with tabs[3]:
    st.subheader("How this version works")
    st.markdown("""
1. **Get SEC records.** Company Facts provides financial observations; Submissions provides filing dates and document names.
2. **Download filings.** FilingLens requests the primary HTML document from SEC EDGAR and converts it to readable text.
3. **Keep provenance.** The local SQLite index stores accession number, form, filing date, report date, and SEC URL with each passage.
4. **Retrieve evidence.** A transparent BM25 keyword ranker finds relevant passages for your question.
5. **Show citations.** The answer displays those passages and links directly to their SEC filings.

The retrieval path is a no-key baseline. It is useful for finding evidence, but it is not a generative RAG model: it does not synthesize claims beyond the retrieved text. Evaluation reports retrieval coverage and source-link coverage; they do not establish financial-answer accuracy.
""")
    if st.button("Run retrieval smoke evaluation"):
        cases = [
            {"question": "What risks and uncertainties does the company discuss?", "expected_terms": ["risk", "uncertainties"]},
            {"question": "What does the filing say about revenue?", "expected_terms": ["revenue"]},
        ]
        st.json(evaluate_retrieval(store, cases, cik=cik))

