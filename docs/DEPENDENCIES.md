# Dependencies

Python 3.11 and 3.12 are the versions this repository targets. The local suite for this milestone ran on 3.12.3. The image and the historical GitHub Actions job use 3.11. The workflow file also lists 3.12. That workflow was not executed on GitHub.

| File | What it installs |
| --- | --- |
| `requirements.txt` | API, worker, MCP, SQLAlchemy, Alembic, LangGraph, LlamaIndex core, FastEmbed, OpenTelemetry |
| `requirements-optional.txt` | Pinecone client and the LlamaIndex Pinecone store. Imported only when a key is set |
| `requirements-dev.txt` | Both of the above, plus pytest, httpx, and fpdf2 |

Install the desk with `python -m pip install -r requirements.txt`. Install the test tools with `python -m pip install -r requirements-dev.txt`.

Versions are lower bounds where the code needs a feature (`pydantic>=2.9`, `sqlalchemy>=2`, `mcp>=1.9,<2`). Other packages stay unpinned so this change does not force an upgrade of a working environment. `python -m pip check` reports whether the installed set is consistent. It does not search a vulnerability database.

`pip-audit` is not installed here, and no vulnerability feed was downloaded. This note does not claim a clean security scan.

FastEmbed weights are not a Python package. The image sets `HF_HUB_OFFLINE=1` and reads `FASTEMBED_CACHE_PATH=/models`. Mount a cache that already contains `BAAI/bge-small-en-v1.5`. The process does not download it on startup.
