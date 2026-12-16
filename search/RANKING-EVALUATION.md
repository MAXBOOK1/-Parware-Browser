# Search 0.5: local ranking evaluation

Run `python -m search.evaluation` from the repository root. It crawls only an
owned loopback server with the 12 hand-authored documents under
`tests/fixtures/evaluation/`. All 22 queries and binary relevance judgments are
listed in `tests/fixtures/evaluation_queries.json`: they include Arabic,
English and mixed queries, partial and multi-document relevance, plus four
queries with no judged relevant document. PageRank is disabled in both runs.

The evaluator scores each query against the **same expanded index** using the
0.4 baseline (raw TF-IDF term frequency and no coverage multiplier), then 0.5
(log-scaled TF-IDF and a 0.5 query-term coverage multiplier). BM25's formula is
otherwise unchanged. P@5 divides relevant hits among the first five by five;
MRR is reciprocal rank of the first relevant hit; NDCG@5 uses binary relevance
and an ideal ranking from the judgments. No-relevant queries contribute zero
to all three averages; their absence of results is checked separately. This
choice means an empty answer to such a query does not increase the scores.

Actual run in this environment:

| Ranking | Version | P@5 | MRR | NDCG@5 |
|---|---|---:|---:|---:|
| BM25 | 0.4 baseline | 0.2636 | 0.8182 | 0.8085 |
| BM25 | 0.5 | 0.2636 | 0.8182 | 0.8085 |
| TF-IDF | 0.4 baseline | 0.2727 | 0.7500 | 0.7735 |
| TF-IDF | 0.5 | 0.2636 | 0.8182 | 0.8105 |

On this fixture, log scaling and coverage reduce the influence of repeated
single-term matches; TF-IDF's MRR and NDCG increased while its P@5 fell. BM25
was unchanged on these aggregate metrics. The two 0.5 methods tie on P@5 and
MRR; TF-IDF is slightly ahead on NDCG, **only on this set**.

The previous 0.2167 P@5 was not necessarily poor ordering: with five fixed
slots and only 13 relevant judgments across 12 queries, 0.2167 was the maximum
possible for that set. The new set's P@5 ceiling is 0.2727. Numbers from the
old and expanded datasets must not be compared as a before/after experiment.

This tiny, hand-authored set is not a held-out or representative web benchmark.
The additions and judgments were designed by the implementer; the results do
not establish real-world superiority or generalize to public web search. No
external websites are contacted. Unit tests also check known PageRank values,
recovery, HTTP failures and security behavior.
