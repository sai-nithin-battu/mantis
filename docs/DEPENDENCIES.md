# Dependencies

Python 3.11 and 3.12 are the versions this repository targets. The local suite for this milestone ran on 3.12.3. GitHub Actions on `main` ran both 3.11 and 3.12. The image uses 3.11.

| File | What it installs |
| --- | --- |
| `requirements.txt` | API, worker, MCP, SQLAlchemy, Alembic, LangGraph, LlamaIndex core, FastEmbed, OpenTelemetry |
| `requirements-optional.txt` | Pinecone client and the LlamaIndex Pinecone store. Imported only when a key is set |
| `requirements-dev.txt` | Both of the above, plus pytest, httpx, fpdf2, and the PostgreSQL driver used by the integration tests |
| `requirements.lock` | The frozen set the image installs. It does not include the dev tools or that driver |

Install the desk and the test tools with `python -m pip install -r requirements-dev.txt`. `requirements.txt` is the direct runtime constraint file. The image runs `pip install -r requirements.lock`.

Versions are lower bounds where the code needs a feature (`pydantic>=2.9`, `sqlalchemy>=2`, `mcp>=1.9,<2`). Other packages stay unpinned so this change does not force an upgrade of a working environment. `python -m pip check` reports whether the installed set is consistent. It does not search a vulnerability database.

`pip-audit` 2.10.0 scanned `requirements.lock` on 7 December 2026 and reported no known vulnerabilities. That is one scan of one freeze. It is not a claim that every future release is safe.

`requirements.txt` remains the direct constraint file. `requirements.lock` is the set the image installs: `pip install -r requirements.lock`. A freeze from the image built on 7 December 2026 matched that file with no difference. A fresh install from `requirements.txt` alone can still select newer compatible releases. `pip-audit` against the lock reported no known vulnerabilities on that date. That scan is not a guarantee against later advisories.

## FastEmbed cache

The embedding model id is `BAAI/bge-small-en-v1.5`. FastEmbed loads the ONNX package `Qdrant/bge-small-en-v1.5-onnx-Q`. The snapshot used for the local measurements is `aa8f8b060edb00e03bfdd08813a2949946c8ba55`. That revision was observed in the local cache. It was not re-checked against Hugging Face during this release preparation.

Prepare the cache on a machine that is allowed to download, then copy the directory:

```bash
export FASTEMBED_CACHE_PATH=/path/to/cache
python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"
```

Copy that directory to the offline machine and export the same `FASTEMBED_CACHE_PATH`. Keep `HF_HUB_OFFLINE=1`. Check it without downloading:

```bash
HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH=/path/to/cache python -m app.model_cache
```

A missing cache prints `INTEGRATION PREREQUISITE UNAVAILABLE` and exits 2. The process does not download weights. Dense retrieval tests are a separate pytest marker, `embedding`. They are not skipped. If the cache is absent, those tests were not run.

The image sets `HF_HUB_OFFLINE=1` and `FASTEMBED_CACHE_PATH=/models`. Mount a prepared cache there.
