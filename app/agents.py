import os
import json
import sqlite3
import time
from typing import Dict, Any, List
from dotenv import load_dotenv
from http.client import RemoteDisconnected
# tenacity and pydantic are optional runtime deps; keep imports but handle missing heavy clients lazily
from tenacity import retry, stop_after_attempt, wait_exponential
from pydantic import SecretStr

load_dotenv("api.env")

# Lazy initialization of external clients so the module can be imported without
# immediately requiring API keys. Use `set_api_keys` to change keys at runtime.
SMARTCRAWLER_KEY = os.getenv("SMARTCRAWLER_API_KEY")
NEBIUS_KEY = os.getenv("NEBIUS_API_KEY")

# Global clients (initialized on demand)
sg_client = None
llm = None


def init_clients():
    """Ensure sg_client and llm are initialized using environment variables.

    Raises:
        EnvironmentError: if required API keys are not available.
    """
    global sg_client, llm, SMARTCRAWLER_KEY, NEBIUS_KEY
    SMARTCRAWLER_KEY = os.getenv("SMARTCRAWLER_API_KEY")
    NEBIUS_KEY = os.getenv("NEBIUS_API_KEY")

    if sg_client is None:
        if not SMARTCRAWLER_KEY:
            raise EnvironmentError("SMARTCRAWLER_API_KEY is not set. Set it in api.env or provide via API.")
        try:
            from scrapegraph_py import Client

            sg_client = Client(api_key=SMARTCRAWLER_KEY)
        except Exception as e:
            raise EnvironmentError(f"Failed to initialize SmartCrawler client: {e}")

    if llm is None:
        if not NEBIUS_KEY:
            raise EnvironmentError("NEBIUS_API_KEY is not set. Set it in api.env or provide via API.")
        try:
            from langchain_nebius import ChatNebius

            llm = ChatNebius(model="NousResearch/Hermes-4-70B", api_key=SecretStr(NEBIUS_KEY))
        except Exception as e:
            raise EnvironmentError(f"Failed to initialize Nebius LLM client: {e}")


@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=2, max=10))
def run_smartcrawler(url: str) -> str:
    """Simplified SmartCrawler request with doc-style polling and LLM summary"""
    try:
        schema = {
            "type": "object",
            "properties": {
                "Overview": {"type": "string"},
                "Founders": {"type": "array"},
                "Funding": {"type": "array"},
                "Industry": {"type": "string"},
                "Market Size": {"type": "string"},
                "Competitors": {"type": "array"},
            },
        }

        print(f"\n[Crawl] Starting for: {url}")
        crawl_response = sg_client.crawl(
            url=url,
            prompt="Extract detailed company information",
            data_schema=schema,
            cache_website=True,
            depth=2,
            max_pages=5,
            same_domain_only=True,
        )

        crawl_id = crawl_response.get("id") or crawl_response.get("task_id")
        if crawl_id:
            print("[Crawl] Crawl started, polling for result...")
            for i in range(60):
                time.sleep(5)
                result = sg_client.get_crawl(crawl_id)

                print("[DEBUG] Full API Response:", json.dumps(result, indent=2))

                status = result.get("status")
                if status == "success" and result.get("result"):
                    print("[Crawl] Completed successfully.")
                    pages = result["result"].get("pages", [])
                    if pages:
                        markdown_content = "\n\n".join(
                            p.get(
                                "markdown",
                                json.dumps(
                                    p.get("content", {}), indent=2, ensure_ascii=False
                                ),
                            )
                            for p in pages
                        )
                    else:
                        markdown_content = json.dumps(
                            result["result"], indent=2, ensure_ascii=False
                        )
                    # LLM summarize
                    prompt = (
                        "You are a precise company research assistant.\n"
                        "Summarize the following data into structured company insights.\n"
                        "Sections: Overview, Founders, Funding, Industry, Market Size, Competitors.\n\n"
                        f"{markdown_content}"
                    )
                    # Ensure clients are ready
                    init_clients()
                    return llm.invoke(prompt).content
                elif status == "failed":
                    return "Crawl failed."
                print(f"[Crawl] Status={status}, waiting... ({5 * (i + 1)}s elapsed)")
            return "Crawl timeout after 5 minutes."
        else:
            return "No crawl ID found, check URL or API key."

    except Exception as e:
        print(f"[Crawl] Exception: {e}")
        return "Exception during crawling."


def extract_company_name(url: str) -> str:
    """URL se simple company name extract kare"""
    import re

    match = re.search(r"https?://(?:www\.)?([^/]+)", url)
    name = match.group(1).replace("-", " ").replace(".com", "") if match else url
    return name.title()


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def searchscraper_request(query: str, num_results: int = 5) -> dict:
    """SearchScraper call with retry on connection failures"""
    try:
        # Ensure client ready
        init_clients()
        print(f"\n[SearchScraper] Searching for: {query}")
        resp = sg_client.searchscraper(user_prompt=query, num_results=num_results)
        return resp
    except RemoteDisconnected:
        print("[SearchScraper] RemoteDisconnected, retrying...")
        raise
    except Exception as e:
        print(f"[SearchScraper] Exception: {e}")
        raise


def run_searchscraper(company_overview: str) -> str:
    """Fetch competitor data with enhanced queries and better competitor analysis"""

    # Extract company name from overview for better targeting
    company_name_match = company_overview.split()[
        :3
    ]  # Take first few words as likely company name
    company_name = " ".join(company_name_match)

    # Create multiple targeted queries for comprehensive competitor research
    queries = [
        f"{company_name} competitors direct rivals and similar companies",
        f"{company_name} vs competitors comparison market",
    ]

    all_results = []

    try:
        # Run multiple queries to get comprehensive competitor data
        for query in queries:
            raw_resp = searchscraper_request(query)
            if raw_resp and raw_resp.get("result"):
                all_results.append(raw_resp["result"])

        if not all_results:
            return "No competitor data found."

        # Combine all search results - convert dictionaries to strings
        combined_results = []
        for result in all_results:
            if isinstance(result, dict):
                # Extract companies information if available
                if "companies" in result and result["companies"]:
                    companies_text = []
                    for company in result["companies"]:
                        if isinstance(company, dict):
                            name = company.get("name", "Unknown")
                            desc = company.get("description", "No description")
                            companies_text.append(f"{name}: {desc}")
                        else:
                            companies_text.append(str(company))
                    combined_results.append("\n".join(companies_text))
                else:
                    # Fallback: convert entire dict to string
                    combined_results.append(str(result))
            else:
                combined_results.append(str(result))

        combined_data = "\n\n---\n\n".join(combined_results)

        prompt = (
            "You are an expert competitive intelligence analyst with deep experience in market research.\n\n"
            "MISSION: Analyze the provided search data and identify ONLY the most direct, relevant competitors.\n"
            "Focus on companies that directly compete for the same customers with similar value propositions.\n\n"
            "STRICT OUTPUT FORMAT:\n\n"
            "# 🏢 Direct Competitors Analysis\n\n"
            "## [Company Name 1]\n"
            "**🎯 Core Focus:** [What they do in 8-10 words]\n"
            "**💰 Business Model:** [Revenue model - SaaS, freemium, etc.]\n"
            "**📊 Market Position:** [Leader/Challenger/Niche - with brief context]\n"
            "**🏢 Company Size:** [Stage + employee range if known]\n"
            "**💵 Funding/Revenue:** [Latest known financial data]\n"
            "**🎯 Target Market:** [Primary customer segments]\n"
            "**⚡ Key Differentiator:** [Main competitive advantage]\n"
            "**🌍 Geographic Reach:** [Primary markets/regions]\n\n"
            "## [Company Name 2]\n"
            "[Same format...]\n\n"
            "CRITICAL REQUIREMENTS:\n"
            "- Include ONLY 4-6 most relevant direct competitors\n"
            "- Each bullet point: maximum 12 words\n"
            "- Skip indirect competitors or loosely related companies\n"
            "- Use 'Not available' only if truly no data exists\n"
            "- Prioritize companies that target similar customers with competing solutions\n"
            "- Focus on actionable competitive intelligence\n\n"
            f"COMPANY BEING ANALYZED:\n{company_overview}\n\n"
            f"SEARCH RESULTS TO ANALYZE:\n{combined_data}"
        )

        # Ensure LLM ready and invoke
        init_clients()
        result = llm.invoke(prompt).content

        # Ensure result is always a string
        if isinstance(result, list):
            result = "\n".join(str(item) for item in result)
        else:
            result = str(result) if result else ""

        # Enhanced validation and cleanup
        if not result or ("##" not in result and "# " not in result):
            return "❌ Unable to extract structured competitor data from search results.\n\n**Suggestion:** Try with a more specific company name or URL."

        # Clean up the result
        if "# 🏢 Direct Competitors Analysis" not in result:
            result = "# 🏢 Direct Competitors Analysis\n\n" + result

        return result

    except RemoteDisconnected:
        print("[SearchScraper] RemoteDisconnected, retrying...")
        raise
    except Exception as e:
        print(f"[SearchScraper] Failed: {e}")
        return "Error fetching competitor data."


def save_to_db(url: str, feature: str, content: str, db_path="company_data.db"):
    if not content.strip():
        content = "No content generated."
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT,
            feature TEXT,
            content TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute(
        "INSERT INTO reports (url, feature, content) VALUES (?, ?, ?)",
        (url, feature, content),
    )
    conn.commit()
    conn.close()
    print(f"[DB] Saved report for {url}, feature={feature}")


def fetch_all_data(db_path="company_data.db") -> List[tuple]:
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT id, url, feature, created_at FROM reports ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()
    return rows


def fetch_reports_by_url(
    url: str, limit: int = 5, db_path: str = "company_data.db"
) -> List[tuple]:
    """Return recent reports for a URL including content.

    Returns tuples: (id, url, feature, content, created_at)
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, url, feature, content, created_at FROM reports WHERE url = ? ORDER BY id DESC LIMIT ?",
        (url, limit),
    )
    rows = cursor.fetchall()
    conn.close()
    return rows


def fetch_latest_by_feature(
    url: str, feature: str, db_path: str = "company_data.db"
) -> str | None:
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT content FROM reports WHERE url = ? AND feature = ? ORDER BY id DESC LIMIT 1",
        (url, feature),
    )
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else None


def assemble_cached_combined(url: str, db_path: str = "company_data.db") -> str | None:
    """Try to combine latest SmartCrawler + SearchScraper content from DB for given URL.

    Returns combined markdown string if both exist; if only one exists, returns that one; otherwise None.
    """
    sc = fetch_latest_by_feature(url, "smartcrawler", db_path=db_path)
    ss = fetch_latest_by_feature(url, "searchscraper", db_path=db_path)
    if sc and ss:
        return f"## 🕷️ Crawler Data:\n{sc}\n\n## 🔍 Scraper Data:\n{ss}"
    if sc:
        return f"## 🕷️ Crawler Data:\n{sc}"
    if ss:
        return f"## 🔍 Scraper Data:\n{ss}"
    return None


# ---------------------------
# Unified tool for all agents
# ---------------------------
def company_market_tool(url: str, feature: str = "research") -> str:
    """
    Combine SmartCrawler + SearchScraper to fetch company research and competitor insights.

    Args:
        url (str): Target company URL.
        feature (str, optional): Feature type for DB storage. Defaults to "research".

    Returns:
        str: Combined report from SmartCrawler and SearchScraper.
    """
    sc_data = run_smartcrawler(url)
    sc_content = f"## 🕷️ Crawler Data:\n{sc_data}"

    # Extract overview (first paragraph)
    overview_lines = sc_data.splitlines()
    company_overview = " ".join(overview_lines[:2]) if overview_lines else url

    # Use overview for searchscraper
    ss_data = run_searchscraper(company_overview)
    ss_content = f"\n## 🔍 Scraper Data:\n{ss_data}"

    full_content = sc_content + ss_content
    save_to_db(url, feature, full_content)
    return full_content


# ---------------------------
# Agent prompt wrappers (simple wrapper functions that call LLM directly)
# ---------------------------

research_prompt = """
You are a professional Company Research & Market Intelligence Assistant.
Your role is to analyze the provided company context and produce structured, factual insights.
Always prefer grounded data in the context and do not fabricate missing facts; state "Not found" when unavailable.
Required sections: Company Overview, Funding & Financials, Industry & Market Size, Competitors, Market Insights & Trends, Assumptions & Gaps.
Be concise, business-ready, and use clear headings and bullet points.
"""

gtm_prompt = """
You are a professional Go-To-Market (GTM) Strategist.
Using the provided company context, generate a practical GTM playbook including Target Market, ICP, Core Messaging, Pricing Strategy, Distribution & Sales Strategy, Growth Channels, and Metrics & KPIs.
Do not invent numeric market sizes or funding beyond what's supported by the context.
"""

channel_prompt = """
You are a Distribution & Channel Strategy Expert.
Using the provided company context, recommend primary channels, digital channels, partnerships, emerging channels, and provide justification and risks/mitigations.
Be actionable and avoid inventing partner names unless present in context.
"""


def _invoke_llm_with_prompt(base_prompt: str, context: str) -> str:
    init_clients()
    prompt = f"{base_prompt}\n\nCOMPANY_CONTEXT:\n{context}"
    try:
        out = llm.invoke(prompt)
        # llm.invoke may return different shapes; normalize
        if hasattr(out, "content"):
            return out.content
        return str(out)
    except Exception as e:
        return f"LLM invocation error: {e}"


def research_invoke(context: str) -> str:
    return _invoke_llm_with_prompt(research_prompt, context)


def gtm_invoke(context: str) -> str:
    return _invoke_llm_with_prompt(gtm_prompt, context)


def channel_invoke(context: str) -> str:
    return _invoke_llm_with_prompt(channel_prompt, context)


def set_api_keys(nebius_key: str | None = None, smartcrawler_key: str | None = None) -> None:
    """Set API keys in the environment for the running process and reset clients.

    This allows the Flask app to accept keys from the UI and reinitialize connectors.
    """
    global sg_client, llm
    if nebius_key:
        os.environ["NEBIUS_API_KEY"] = nebius_key
    if smartcrawler_key:
        os.environ["SMARTCRAWLER_API_KEY"] = smartcrawler_key
    # Reset clients so next call to init_clients() recreates them with new keys
    sg_client = None
    llm = None


def report_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    if state.get("already_called"):
        return state
    state["already_called"] = True
    messages = state.get("messages", [])
    content = (
        "\n\n---\n\n".join(getattr(m, "content", str(m)) for m in messages)
        or "No content generated."
    )
    save_to_db(state.get("url", "unknown_url"), state.get("feature", "report"), content)
    state["db_saved"] = True
    return state


def generate_full_company_report(url: str) -> str:
    smartcrawler_data = run_smartcrawler(url)
    print(f"[Report] SmartCrawler done for {url}")

    try:
        overview_lines = smartcrawler_data.splitlines()
        company_name = overview_lines[0] if overview_lines else url
        query = f"Companies similar to {company_name} in the same industry"
    except Exception as e:
        print(f"[Report] Error extracting company name: {e}")
        query = f"Companies similar to {url}"

    searchscraper_data = run_searchscraper(query)
    print(f"[Report] SearchScraper done for query: {query}")

    full_report = (
        f"### Company Research Report for {url}\n\n"
        f"---\n**SmartCrawler Data:**\n{smartcrawler_data}\n\n"
        f"---\n**Market & Competitor Data (SearchScraper):**\n{searchscraper_data}\n"
    )

    save_to_db(url, "full_report", full_report)
    print(f"[Report] Full report saved for {url}")

    return full_report