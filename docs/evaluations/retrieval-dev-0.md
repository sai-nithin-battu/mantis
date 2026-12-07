# Retrieval development comparison

Dataset `retrieval-dev-0`. Labels are AI-generated and pending human review.
This is not an external benchmark and it is not the held-out audit set.
Dense scores use the local FastEmbed cache. No model was downloaded and no Pinecone call was made.

Indexing latency, including the first embedding of the corpus: 1000 ms.

| Strategy | P@1 | P@3 | P@5 | R@5 | Hit@5 | MRR@5 | Cold ms | Warm median ms | Leaks | Empty-correct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| lexical | 0.895 | 0.333 | 0.221 | 0.947 | 0.947 | 0.908 | 0 | 0 | 0 | 1/5 |
| dense | 1.0 | 0.404 | 0.242 | 1.0 | 1.0 | 1.0 | 4 | 3 | 0 | 0/5 |
| hybrid | 0.947 | 0.404 | 0.242 | 1.0 | 1.0 | 0.974 | 3 | 3 | 0 | 0/5 |
| hybrid_rerank | 0.947 | 0.404 | 0.242 | 1.0 | 1.0 | 0.974 | 3 | 3 | 0 | 0/5 |

Precision uses K as the denominator. A query with no relevant clause is excluded from precision, recall, hit rate, and MRR, and is counted in the empty-correct column.
Unsigned labels make every figure provisional.

The default strategy is dense. On this set it had the highest precision@1, recall@5, and MRR@5.
Hybrid fusion and the overlap rerank did not improve those figures, so they are not the default.
Lexical BM25 stays available for a query that must not call the embedding model, and it is the fallback when a hybrid vector read fails.
A dense query with no relevant clause still returns the nearest chunk. A cutoff that removed the unrelated neighbours also sat beside a relevant score, so no cutoff was added. Those rows are false hits.
Indexing latency includes loading the local embedding model. The cold column is the first query after that load. The warm column is the median of every query in the strategy, including that first query.
