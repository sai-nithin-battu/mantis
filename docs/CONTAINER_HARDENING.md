# Container hardening for the restricted public demo

Checked on 12 December 2026. The residual HIGH findings below remain present in the image. A time-limited acceptance for the restricted public demo is recorded in `security/residual-risk-approval.json`.

## Image

The published image `ghcr.io/sai-nithin-battu/mantis@sha256:495c9b94a935e5e4ac24a5c5274a9a27905b8a811147b8ab6ac62b110f8dfd97` was scanned with Trivy 0.77.0. Debian 13.8. The report listed 47 HIGH OS findings, 0 CRITICAL findings, and 0 HIGH or CRITICAL Python findings. Those 47 rows are 11 CVEs across binary packages from the source packages `util-linux`, `acl`, `ncurses`, `sqlite3`, `systemd`, and `perl`.

The rebuilt image stays on `python:3.11-slim`, pinned to `sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34`, the multi-architecture digest of `python:3.11.18-slim` on Debian 13. Alpine, distroless, and other distributions were not selected. Alpine uses musl, and the native wheels for PyMuPDF, ONNX Runtime, and FastEmbed expect glibc. A distribution switch would also change the runtime rather than only the finding count. `python:3.11-slim-bookworm` is Debian 12 and was not selected merely to change the count.

The image still upgrades installed Debian packages during the build. No OS package was removed. `perl-base` is an essential package. `util-linux` libraries are part of the base system. `libsqlite3-0` remains available to software that links the Debian library. Removing those packages was not verified, because this machine has no Docker daemon, and an unverified removal could break migrations, SQLite, or native dependencies.

The process now starts as UID 10001 and GID 10001. `/data`, `/models`, and the temporary embedding cache are created during the build and owned by that user. Application files are owned by root and are not writable. A root start is refused. A bind mount whose host owner is not UID 10001 cannot be repaired by the non-root process. Named volumes created from this image inherit the prepared `/data` ownership. A read-only model mount is still copied into `/tmp/fastembed-cache` when the process can read it.

## Remaining findings

Debian rates each item below as a minor issue or a postponed fix for trixie. None has a fixed version in the installed trixie package. Review these again by 12 March 2027, or sooner if Debian publishes a fix. None of these notes is an approval.

### CVE-2026-76642 — util-linux

Packages: `bsdutils`, `libblkid1`, `liblastlog2-2`, `libmount1`, `libsmartcols1`, `libuuid1`, `login`, `mount`, `util-linux`. Status: affected, unfixed on trixie. Debian marks trixie `no-dsa` (minor issue). The bug runs privileged mount post-hooks after a failed helper, using `X-mount.idmap` or `X-mount.owner`. Exploitation needs a local user who can invoke that mount path. The demo process is unprivileged, drops capabilities in the planned smoke run, and does not mount filesystems. Residual risk remains if a later operator runs the image privileged or with mount capabilities. Not accepted.

### CVE-2026-78408 — util-linux

Same package set. Status: affected, unfixed on trixie. `nsenter --join-cgroup` can leak a root-opened `cgroup.procs` descriptor. Exploitation needs a privileged operator to use `--join-cgroup` against an attacker-controlled target. The demo does not run `nsenter`. Residual risk remains for a privileged runtime. Not accepted.

### CVE-2026-78409 — util-linux

Same package set. Status: affected, unfixed on trixie. `X-mount.subdir` can escape through intermediate symlinks on Linux 6.15 and later. Exploitation needs a local user and an fstab-authorized `X-mount.subdir` entry. The demo does not provide that fstab path. Residual risk remains if the image is used as a general login environment. Not accepted.

### CVE-2026-78410 — util-linux

Same package set. Status: affected, unfixed on trixie. Restricted bind mounts do not pin the source, so a replaced path can redirect a SUID `mount`. Exploitation needs a local user who can replace the authorized source and an fstab entry that sets owner, group, or mode hooks. The demo does not perform those mounts. Not accepted.

### CVE-2026-54369 — acl

Package: `libacl1`, source `acl`. Status: affected, unfixed on trixie. Debian says the fix adds a new ABI and is not individually backported. Pathname ACL functions follow symlinks when a privileged caller processes an attacker-controlled path. The demo process is not privileged and does not change ACLs. Residual risk remains if a privileged helper later uses those functions on untrusted paths. Not accepted.

### CVE-2025-69720 — ncurses

Packages: `libncursesw6`, `libtinfo6`, `ncurses-base`, `ncurses-bin`, source `ncurses`. Status: affected, unfixed on trixie. Debian marks this a minor issue. The overflow is in `infocmp` when it analyses a crafted string. The API does not run `infocmp`. Residual risk remains if that tool is executed on attacker-controlled terminal data. Not accepted.

### CVE-2026-119373 — sqlite3

Package: `libsqlite3-0`. Status: affected, unfixed on trixie. FTS5 `detail=none` prefix merges can overflow when negative rowids are present. Exploitation needs the Debian library, FTS5, and a crafted database or query. The application stores audits in ordinary tables. Whether the process loads this shared library was not inspected, because the updated image was not built here. Treat as potentially applicable. Not accepted.

### CVE-2026-119374 — sqlite3

Package: `libsqlite3-0`. Status: affected, unfixed on trixie. FTS5 secure-delete can overflow on a crafted index. Same applicability limit as CVE-2026-119373. Not accepted.

### CVE-2026-119379 — sqlite3

Package: `libsqlite3-0`. Status: affected, unfixed on trixie. The session extension can overflow in `sqlite3changeset_apply` on a crafted changeset. The application does not use the session extension. If the Debian library is not loaded, the finding is less applicable to request handling. That linkage was not inspected. Not accepted.

### CVE-2026-16742 — systemd

Packages: `libsystemd0`, `libudev1`, source `systemd`. Status: affected, unfixed on trixie. The privilege issue is in `systemd-homed`, which adds groups for a logged-in homed user. The container does not run `systemd-homed`. The libraries can still be present. Treat as potentially not applicable to this process, and not accepted.

### CVE-2026-9538 — perl

Package: `perl-base`. Status: fix deferred on trixie. Debian postponed the fix as a minor issue. `Archive::Tar` can exhaust memory from a crafted tar header size. The demo accepts PDFs, not tar archives, and does not invoke that parser. `perl-base` is essential and was not removed. Residual risk remains if Perl later reads an attacker-controlled tar. Not accepted.

## Residual risk decision

On 12 December 2026 the project owner authorised time-limited acceptance of the 47 documented HIGH CVE and package pairs for the restricted Mantis V2 public demo only. Each approval expires on 11 January 2027. The accepted pairs are exactly those listed in `security/residual-risk-approval.json`.

The acceptance covers the unfixed HIGH findings already reviewed for this demo image. It does not approve any new finding, any CRITICAL vulnerability, any HIGH finding that has a fixed version, or any secret finding. The publication gate still prints every HIGH and CRITICAL finding, including unfixed findings, and still blocks publication when those conditions fail.

Scope of this decision:

- The public demo process runs as UID 10001 and GID 10001.
- The existing restricted demo configuration stays in place: demo exposure, lexical retrieval, hosted inference off, and offline embedding download.
- The demo does not expose SQL, FTS5 queries, SQLite session operations, an interactive shell, or privileged functionality.
- `mount` and `umount` in the public demo image have setuid and setgid bits removed.
- The acceptance is not a production approval, not an Azure deployment, and not a change to evaluation metrics.

The SQLite findings remain residual risk because the request process loads the Debian library. They are accepted only while the process does not open untrusted database files and does not run FTS5 or session operations. The mount findings are accepted only for this non-root HTTP demo, with setuid and setgid removed from `mount` and `umount`.

## Publication policy

The image job prints every HIGH and CRITICAL finding, including unfixed findings, and fails when a CRITICAL finding, a secret finding, a HIGH finding with a fixed version, or a HIGH finding without an unexpired human approval remains. A passing functional test is not that approval.
