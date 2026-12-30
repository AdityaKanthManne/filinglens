# FilingLens

**Source-grounded SEC filing research workspace**

FilingLens pulls public company facts and SEC filing documents, indexes filing passages locally, and helps you find evidence with direct links back to the original filing. It includes a Streamlit research site and a transparent keyword retrieval baseline. It does not require a paid API.

## What is included

- **Company facts:** retrieves SEC XBRL company facts and shows annual 10-K revenue observations with filing provenance.
- **Full filing text:** discovers recent 10-K and 10-Q submissions and downloads each filing's primary document.
- **Local search index:** extracts readable HTML text, splits it into overlapping passages, and stores metadata and passages in SQLite.
- **Evidence search:** ranks passages with BM25 and displays excerpts, filing dates, accession numbers, and SEC source links.
- **Retrieval evaluation:** provides a small expected-term recall and source-link coverage report.
- **Research CLI:** keeps the existing command-line workflow for financial observations and year-over-year comparisons.

The question-answer screen currently returns the best matching source passages as an **extractive, grounded response**. It does not call a generative language model or create claims that are not present in those passages. This keeps the baseline free, inspectable, and usable without a model key.

## Run locally

Requirements: Python 3.11 or newer and internet access for SEC downloads.

### macOS or Linux

```bash
git clone https://github.com/AdityaKanthManne/filinglens.git
cd filinglens
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[web,dev]'
export SEC_USER_AGENT='FilingLens Aditya Manne your-real-email@domain.com'
streamlit run app.py
```

### Windows PowerShell

```powershell
git clone https://github.com/AdityaKanthManne/filinglens.git
cd filinglens
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e '.[web,dev]'
$env:SEC_USER_AGENT='FilingLens Aditya Manne your-real-email@domain.com'
streamlit run app.py
```

Replace the example email with a real contact email you control. SEC requests require a descriptive User-Agent. Do not commit your contact setting or other secrets. The app also reads `SEC_USER_AGENT` from Streamlit secrets.

## Use the site

1. Enter the company's 10-digit CIK in the sidebar. Apple is prefilled as `0000320193`.
2. Select **Company overview → Load company financials** for reported annual revenue observations.
3. Select **Ask the filings → Index recent 10-K and 10-Q filings**. The first run downloads the primary documents; later runs reuse indexed accession numbers.
4. Ask a question and choose **Find evidence**. Review each excerpt and open its linked SEC source.
5. Use **Indexed sources** to inspect what is stored locally. **How it works** includes the retrieval smoke check.

The local cache lives under `.cache/` and is excluded from Git. Indexing multiple filings can take a few minutes because requests are made sequentially and paced.

## Deploy the website

The Streamlit interface is `app.py`. To host it with Streamlit Community Cloud:

1. Sign in to Streamlit Community Cloud and create an app from this repository's `main` branch.
2. Set the app entry point to `app.py`.
3. In the app's settings, add a secret such as:

```toml
SEC_USER_AGENT = "FilingLens Aditya Manne your-real-email@domain.com"
```

4. Deploy the app.

The hosting service must be able to reach `data.sec.gov` and `www.sec.gov`. The SQLite index is local to the app instance; hosted filesystems can reset, so treat the cloud index as a temporary research cache. For durable multi-user use, move the database to managed storage before relying on it.

## Command line

```bash
# Raw observations for Apple (default CIK)
python -m filinglens.cli --cik 0000320193 --limit 5

# Annual 10-K revenue observations and consecutive-period comparisons
python -m filinglens.research --cik 0000320193
```

The SEC contact setting must be present before a live cache miss:

```bash
export SEC_USER_AGENT='FilingLens Aditya Manne your-real-email@domain.com'
```

## Design and data limitations

- SEC data is public, but access must follow the SEC's fair-access guidance. The client sends a descriptive User-Agent and spaces requests.
- XBRL revenue concepts vary across companies. FilingLens does not silently combine different concepts.
- Annual revenue selection is a transparent baseline, not a general restatement-resolution system. Fiscal year and accounting comparability still need review.
- The filing text converter is intentionally lightweight. Complex tables and inline XBRL can lose layout when converted to plain text.
- BM25 is keyword retrieval. It can miss paraphrases and does not establish that retrieved evidence fully answers a question.
- The evaluation is a retrieval smoke check, not a validated financial QA benchmark. Build a labeled, reviewed evaluation set before using scores as product claims.
- This tool supports research and is not investment advice.

## Data source

Official SEC EDGAR APIs: [SEC filing data and APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces).

## Experimental quant extension

`filinglens.event_study` contains market-adjusted abnormal-return calculations. It is not connected to price ingestion or filing-event alignment and does not demonstrate predictive alpha. Point-in-time data joins, event-window policy, costs, and out-of-sample evaluation remain future work.
