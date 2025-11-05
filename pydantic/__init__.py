class SecretStr:
    def __init__(self, s):
        self._s = s

    def get_secret_value(self):
        return self._s

    def __str__(self):
        return str(self._s)
