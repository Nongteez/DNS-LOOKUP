"""Content for the temporary Hosts file of the UI tests."""

MAP = "192.0.2.10 h0.example.com # test\n# 192.0.2.11 h1.example.com\n::1 localhost\n"


def save(path, text):
    path.write_bytes(text.encode())  # the same line endings on every system
