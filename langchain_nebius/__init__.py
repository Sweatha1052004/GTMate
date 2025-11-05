class ChatNebius:
    def __init__(self, model=None, api_key=None):
        self.model = model
        # Accept either SecretStr or plain string
        try:
            self.api_key = api_key.get_secret_value() if hasattr(api_key, "get_secret_value") else str(api_key)
        except Exception:
            self.api_key = str(api_key)

    def invoke(self, prompt):
        class Out:
            def __init__(self, content):
                self.content = content

            def __str__(self):
                return self.content

        return Out(f"[Mock LLM response] - prompt length={len(prompt)}\n\n{prompt[:500]}")
