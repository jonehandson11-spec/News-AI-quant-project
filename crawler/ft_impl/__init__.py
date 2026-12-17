"""LTC's November collector and the shared news database adapter.

crawler.py and clean.py are unchanged from ftnews_update/ftnews_ltc at
2c76c986aee8b76cea7baeb874ea24490969136c. Only the source code is vendored.
The standalone collector uses its own working-directory SQLite database.
The project batch path keeps its own session checks and publication timestamps.
Importing this package neither starts a job nor opens a database.
"""
