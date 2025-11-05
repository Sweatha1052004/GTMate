import os
from flask import Flask, request, jsonify, render_template
from dotenv import load_dotenv

load_dotenv("api.env")

from app import agents

app = Flask(__name__, static_folder="static", template_folder="templates")


@app.route("/")
def index():
    # Render main UI
    return render_template("index.html")


@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    data = request.get_json() or {}
    company = data.get("company", "").strip()
    feature = (data.get("feature") or "None").lower()
    force_fresh = bool(data.get("force_fresh"))
    nebius_key = data.get("nebius_key")
    smartcrawler_key = data.get("smartcrawler_key")

    if not company:
        return jsonify({"status": "error", "message": "Company URL is required."}), 400

    if feature == "none":
        return jsonify({"status": "error", "message": "Please select a valid feature."}), 400

    # Optionally set API keys for this process and reinitialize clients
    if nebius_key or smartcrawler_key:
        agents.set_api_keys(nebius_key=nebius_key, smartcrawler_key=smartcrawler_key)

    try:
        combined = None if force_fresh else agents.assemble_cached_combined(company)
    except Exception:
        combined = None

    if combined:
        # Use cached content
        content = combined
    else:
        # Run crawler + scraper
        try:
            sc = agents.run_smartcrawler(company)
            agents.save_to_db(company, "smartcrawler", sc)
        except Exception as e:
            sc = f"Error running SmartCrawler: {e}"

        try:
            ss = agents.run_searchscraper(company)
            agents.save_to_db(company, "searchscraper", ss)
        except Exception as e:
            ss = f"Error running SearchScraper: {e}"

        content = f"{sc}\n\n{ss}"

    # Call feature-specific agent/wrapper
    try:
        if feature == "research":
            result = agents.research_invoke(content)
        elif feature == "go-to-market" or feature == "gtm":
            result = agents.gtm_invoke(content)
        elif feature == "channel":
            result = agents.channel_invoke(content)
        else:
            result = content
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

    return jsonify({"status": "ok", "content": result})


@app.route("/api/history", methods=["GET"])
def api_history():
    try:
        rows = agents.fetch_all_data()
        history = [
            {"id": r[0], "url": r[1], "feature": r[2], "created_at": r[3]} for r in rows
        ]
        return jsonify({"status": "ok", "history": history})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


if __name__ == "__main__":
    # Start Flask app
    app.run(host="0.0.0.0", port=5000, debug=True)