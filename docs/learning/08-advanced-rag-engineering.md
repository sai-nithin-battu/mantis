# Advanced RAG engineering

This note describes the retrieval path that is actually in the repository after the retrieval milestone. The default ranker is dense search over clause chunks. BM25 and a hybrid fusion exist and were measured. They are not the default, because on the unsigned development set they were less precise.

The labels in `evaluations/datasets/retrieval-dev-0/` are AI-generated and `pending_human_review`. The figures below are provisional. They are not an external benchmark, and they are not the held-out audit set.

## What was already there

| Piece | State before this milestone |
| --- | --- |
| PyMuPDF page text | Implemented. `app/parser.py` records `document_name`, `page_number`, and `text`. |
| Document roles | Implemented. `app/roles.py` classifies invoice, contract, procurement policy, supporting, and unknown. |
| LlamaIndex | Implemented as the in-memory vector index and the untested Pinecone path. |
| FastEmbed | Implemented. `BAAI/bge-small-en-v1.5`, 384 dimensions, local cache. |
| Lexical retrieval | Missing. The only ranker was vector similarity. |
| Dense retrieval | Implemented, one memory index per audit. |
| Hybrid retrieval | The module docstring said hybrid. The code path was dense, with a Pinecone-or-memory switch. |
| In-memory vectors | Implemented and tested. |
| Pinecone | Code present. Not called in tests. A key must stay unset. |
| Metadata filter | Partial. The memory index is already per audit. A post-filter dropped other document names. |
| Retrieval observations | Implemented. Clause id, document, page, rank, method, latency. No clause text in the response. |
| Context | Partial. Retrieved clauses were wrapped as untrusted. There was no budget and no conflict marker. |
| Citation verification | Implemented in the verifier. It checks the uploaded page, not the retrieved snippet. |

## What changed

Policy pages are split in `app/chunking.py` before they are embedded. `app/ranking.py` adds BM25 and reciprocal rank fusion. `app/policy_index.py` filters to the audit and the uploaded names, then ranks. The default is dense, chosen from `docs/evaluations/retrieval-dev-0.md`.

```mermaid
flowchart TB
  subgraph before [Before]
    pdf1[PyMuPDF page] --> split1[Sentence splitter 480/60]
    split1 --> embed1[FastEmbed]
    embed1 --> top1[Nearest chunks]
  end
  subgraph after [After]
    pdf2[PyMuPDF page] --> clause[Clause chunks]
    clause --> embed2[FastEmbed index]
    clause --> bm25[BM25 list]
    embed2 --> choose[Strategy]
    bm25 --> choose
    choose --> context[Context with roles and page numbers]
  end
```

## Parsing

PyMuPDF (`fitz`) reads each page's text and the page number the file contains. The chunker refuses a page that has no integer page number. It does not invent one.

Docling was compared and not added. Docling is stronger when a page is a complex layout or a scanned table, because it runs layout models. Those models are large downloads. The documents this desk already parses are digital PDFs with a text layer. The failure we could see was a character splitter cutting a sentence, not PyMuPDF dropping a page. Fixing the splitter does not require a second parser.

## Chunking

`chunk_page` splits on blank lines, keeps a short heading with the next paragraph, and never cuts inside a line. A line that contains a rate, a cap, a date, or an identifier stays whole. When a paragraph is longer than 480 characters, the previous field line is repeated at the start of the next chunk so the value is not left without its label.

The clause id is in `app/chunking.py`:

```python
identity = audit_id + "|" + doc_name + "|" + page_number + "|" + sha256(text)
clause_id = sha256(identity)[:16]
```

The rank is not part of the id. The same text in two audits has two ids. The same text indexed twice in one audit has one id, and retrieval returns it once.

Invoice and contract pages are still not embedded. They are passed to the rules as full pages. Only a procurement-policy role enters the index.

## Embeddings and cosine similarity

FastEmbed turns a chunk into 384 numbers. The query is turned into 384 numbers with the same model. LlamaIndex then ranks by similarity. For this model the index metric is cosine: the angle between the two vectors, after length is ignored.

Cosine is high when the texts use related words even if they do not share a rare keyword. It is also high for a merely nearby topic, which is why a query about a carpet still receives some clause. There is no safe cutoff on the development set: the weakest relevant score and the strongest irrelevant score overlap. The report counts those neighbours as false hits.

The weights are the cache under the FastEmbed cache path. `HF_HUB_OFFLINE=1` is set for tests and for the experiment. Nothing in this milestone downloads a model.

## BM25

BM25 is a lexical score. It rewards a query word that is frequent in one chunk and rare in the collection, and it discounts a chunk that is long. The formula in `app/ranking.py` is the usual one:

```text
idf = log(1 + (N - df + 0.5) / (df + 0.5))
score += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * length / average))
```

`k1` is 1.5 and `b` is 0.75. A small stopword list drops words such as "the" and "is", which would otherwise match every clause.

Worked example. Collection of three chunks. Query tokens: `travel`, `cap`.

| Clause | travel count | cap count | Why it ranks |
| --- | --- | --- | --- |
| travel-cap | 1 | 1 | Both rare terms. First. |
| travel-amendment | 1 | 1 | Same terms, later only if the id sorts later at a tie. |
| plants | 0 | 0 | Score 0. Omitted. |

Ties break by clause id, so the order does not depend on dictionary order.

BM25 misses a paraphrase that shares no content word. "maximum amount that can be claimed for a journey" shares little with "cap on travel expenses". Dense search is what caught that query in the experiment.

## Dense, sparse, and hybrid

Sparse retrieval (BM25) stores term counts. Dense retrieval stores vectors. Hybrid runs both and fuses the rankings. Reciprocal rank fusion, with `k = 60`:

```text
score(clause) = sum over lists of  1 / (60 + rank)
```

A clause at rank 1 in both lists scores `1/61 + 1/61`. A clause at rank 1 in only one list scores `1/61`. The second list can therefore pull a weak lexical hit above a strong dense hit. On this dataset that happened, and hybrid precision@1 fell below dense. Fusion stays in the code for `MANTIS_RETRIEVAL_STRATEGY=hybrid`. It is not the default.

The overlap rerank reorders a fused list by how many query terms appear in the chunk. It did not raise MRR@5. It is selectable as `hybrid_rerank` so the measurement can be repeated. It is not a cross-encoder, and no cross-encoder was downloaded.

## Filtering

`_scoped_chunks` keeps a chunk only when its audit id is the scope's id, its role is procurement policy, and its filename is one of the files on this request. That filter runs before BM25. The dense index is already one index per audit, and the matches are filtered again before fusion. A query cannot see another audit's list.

## Vector storage

| Store | Status |
| --- | --- |
| In-memory FastEmbed index | Default. Tested. Lost when the process exits. |
| Pinecone | Existing code, one namespace per audit. Not called. |
| pgvector | `app/persistence/pgvector_store.py` documents `CREATE EXTENSION vector` and a 384-dimension column. `connect` raises `PgVectorUntested`. No server was provisioned. |

The extension and the table are written in that module as a comment, not as an applied migration.

## Context

`_format_policy_clauses` in `app/graph.py` drops a repeated clause id, prints the document, page, role, and clause id, and keeps every clause that contains `£` even when `MANTIS_CONTEXT_CHARS` is already full. Other clauses stop at the budget. If anything is omitted or the monetary clauses themselves exceed the budget, `context_limited` is true on the audit response.

The system message stays the instruction. Document text goes through `wrap_untrusted_document`. A clause that says "ignore previous instructions" is still inside that block. The phrase scanner may flag it. The scanner is not a complete defence, and it does not change the money rules.

Conflicting amounts are both kept, with a line that says so. The verifier still decides from the uploaded pages.

## Evaluation

`evaluations/retrieval/experiment.py` indexes `retrieval-dev-0` once, then runs lexical, dense, hybrid, and hybrid-plus-overlap on the same 24 queries. Precision uses K as the denominator. Queries with an empty relevant list are not put into precision, recall, hit rate, or MRR. They are counted as empty or as false hits.

Read `docs/evaluations/retrieval-dev-0.md` for the numbers from the last run. Do not treat them as a signed result.

## Citation traceability

A retrieved clause carries the page number the parser stored. The observation returned to the client has the clause id and the page, not the text. A confirmed finding still has to quote the uploaded page. Retrieval does not create a citation by itself.

## Why each retained piece is here

| Technology | Why it stays |
| --- | --- |
| PyMuPDF | It already extracts the page text and the page number. |
| FastEmbed | The measured default. The weights are already cached. |
| LlamaIndex vector index | The existing dense index. Replacing it would not change the embedding. |
| BM25 in `app/ranking.py` | A local fallback when the vector read fails, and a strategy that does not embed the query. |
| Reciprocal rank fusion | The hybrid option. Kept because the comparison needs it. Not the default. |
| Pinecone code | Already shipped. Left in place and not called. |
| pgvector module | A written option. Not a running database. |

## Interview answer

"We chunk policy pages without splitting a monetary line, embed those chunks with a local model, and search only inside the current audit. BM25 and fusion were measured on 24 unsigned queries. Dense search had the better precision and recall, so it is the default. A query with no good lexical match returns nothing from BM25. Dense search still returns a neighbour, and we report that as a false hit rather than inventing a cutoff. pgvector is described and untested."

## Debugging exercises

1. Set `MANTIS_RETRIEVAL_STRATEGY=lexical` and query a paraphrase that shares no content word. The result should be empty or a weak overlap. Switch to `dense` and compare the top clause id.
2. Index two audits with the same filename `policy.pdf` and different caps. Query the second cap from the first scope. The hit list should not contain it.
3. Upload the same idempotency key with a different PDF. The job route should return 409, not the first audit.
4. Expire a lease, claim the job with a second owner, and call `complete` with the first fence. It should raise `FenceError` and leave the second owner's result in place.

## Independent exercises

1. Implement cosine similarity for two short vectors with only the standard library. Compare `(1, 0)` with `(1, 0)` and with `(0, 1)`.
2. Hand-calculate BM25 for a two-document collection where the query word appears in both documents. Explain why the idf term shrinks.
3. Write five retrieval questions for a one-page policy. Mark which clause is relevant before you run any code. If you wrote the questions after seeing the ranking, the set is no longer an honest test.

## Trade-offs

A larger embedding model might separate the carpet query from the travel cap. It would also be a download, and this milestone does not download models. A cross-encoder might rerank more carefully. None is cached here, and a paid rerank API is out of policy. Docling might read a scanned invoice. The current PDFs have a text layer, so the dependency was not taken.
