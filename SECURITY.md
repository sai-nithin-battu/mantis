# Security notes for the portfolio demo

Checked again on 12 December 2026. The held-out evaluation set was not opened.

## orjson

PyPI's latest `orjson` is still 3.13.0. OSV still lists these as unfixed through that version:

| Advisory | CVE | Function |
| --- | --- | --- |
| PYSEC-2026-4403 | CVE-2026-111182 | `loads` can reuse a cached key on a hash collision |
| PYSEC-2026-4404 | CVE-2026-111186 | `dumps` can overflow on a list of strings then numbers |
| PYSEC-2026-4405 | CVE-2026-111189 | `loads` can read a released memoryview |
| PYSEC-2026-4406 | CVE-2026-120506 | `dumps` can write past the buffer when closing nested arrays |

No `orjson` release clears them. Downgrading does not clear all four. The previous lock installed 3.13.0 through `langgraph-sdk` 0.4.14 and `langsmith` 0.16.9. Application code does not import it.

`langgraph` 1.2.25 accepts `langgraph-sdk` 0.4.17, and `langchain-core` 1.9.1 accepts `langsmith` 0.16.12. Those two releases depend on `meteorjson` instead of `orjson`. The lock now has that pair and does not name `orjson`. `pip check` on that set reported no broken requirements. `pip-audit --no-deps` against the new lock reported no known vulnerabilities. No advisory was ignored.

`meteorjson` 3.13.0 is Trail of Bits' temporary fork of `orjson`, with a stated maintenance window through 31 May 2027. Its changelog says deserialization keeps distinct keys when hashes collide, and that serialization checks output-size arithmetic. That matches the key-substitution bug and the class of buffer overrun in `dumps`. The changelog does not name the released-memoryview use-after-free. OSV has no `meteorjson` record. This is a replacement of the package, not an upstream `orjson` patch.

On the offline sample, after the switch, `meteorjson.dumps` and `meteorjson.loads` were not called. HTTP JSON still uses the standard library. Uploads stay capped at 8 PDFs, 8 MiB each, and about 16 MiB per request. Tracing and the remote LangGraph client stay off. If a later parent release depends on `orjson` again, the dependency job fails until that package is gone or patched. It does not skip findings.

## Image packages

The first Trivy scan of `mantis:v2-demo` reported nine high Debian findings, all with fixes: glibc `CVE-2026-136270`, OpenSSL `CVE-2026-107494` and `CVE-2026-124709`, and zstd `CVE-2026-124851`. The image now upgrades those packages before the application is installed. A repeat scan with unfixed issues ignored exited 0.

The published digest `sha256:495c9b94a935e5e4ac24a5c5274a9a27905b8a811147b8ab6ac62b110f8dfd97` was reviewed on 12 December 2026. That scan reported 47 HIGH OS findings, no CRITICAL findings, and no HIGH or CRITICAL Python findings. The remaining findings are listed in `docs/CONTAINER_HARDENING.md`. Unfixed findings are not ignored. The public demo image starts as UID 10001. The 47 documented HIGH pairs are accepted for the restricted public demo until 11 January 2027 in `security/residual-risk-approval.json`. That acceptance does not cover new findings, CRITICAL findings, fixable HIGH findings, or secret findings.
