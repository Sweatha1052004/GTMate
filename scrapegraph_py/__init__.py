import time

class Client:
    def __init__(self, api_key=None):
        self.api_key = api_key

    def crawl(self, url, prompt=None, data_schema=None, cache_website=True, depth=1, max_pages=1, same_domain_only=True):
        # Return a mock crawl response with a task id
        return {"task_id": f"mock-{int(time.time())}"}

    def get_crawl(self, crawl_id):
        # Immediately return a success result with a single page markdown
        return {
            "status": "success",
            "result": {
                "pages": [
                    {"markdown": f"Mock crawl content for {crawl_id}."}
                ]
            },
        }

    def searchscraper(self, user_prompt=None, num_results=5):
        # Return a mock search result structure
        return {
            "result": {
                "companies": [
                    {"name": "MockCompany", "description": f"Mocked result for query: {user_prompt}"}
                ]
            }
        }
