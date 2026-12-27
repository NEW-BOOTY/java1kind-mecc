# JAVA1KIND MECC — Isolation Capability Assessment (Phase 3)

Copyright © Devin B. Royal. All Rights Reserved.

- **Date:** 2026-10-27. All tests used synthetic fixtures in /tmp. No
  discovered project code was executed.

## Environment probes

| Mechanism | Result |
|---|---|
| `unshare` | FOUND (/usr/bin/unshare) |
| bubblewrap / firejail | NOT_FOUND (not installed; installing is not authorized) |
| Docker / Podman | NOT_FOUND (unchanged from Phase 0–2) |
| User namespaces | ENABLED (/proc/sys/kernel/unprivileged_userns_clone = 1, max_user_namespaces effectively unbounded) |
| chroot, setpriv, nsenter, prlimit, systemd-run | FOUND |
| cgroup v2 | Mounted and directories can be created, **but `memory.max` writes are DENIED** (no controller delegation) → kernel memory limits NOT AVAILABLE |

## Demonstrated isolation (synthetic fixtures, measured)

| Property | Test | Result |
|---|---|---|
| Network isolation | python socket connect to 1.1.1.1:53 inside `unshare -n` | **BLOCKED as expected** (Errno 101, network unreachable) |
| Filesystem write protection | project bind-mounted read-only inside mount ns; write attempt | **BLOCKED** (Read-only file system); host fixture byte-identical afterwards |
| Writable work area | tmpfs work dir inside the same ns | Writable; contents vanish with the namespace (by design) |
| Process isolation | host sleeper PID signalled from inside a pid ns | **Cannot signal** ("No such process"); inside PID = 1 |
| Full sandbox (chroot rootfs) | minimal rootfs (bind-ro /usr, /lib, /lib64; project ro at /project; work rw; net ns) running python3 | Host paths **not visible** (`/home/hatch/MEMORY.md` does not exist inside), project read OK / write EROFS, work write OK, network blocked |
| Fresh /proc mount | `unshare --mount-proc` | **DENIED** (Operation not permitted) |

## Honest limitations

1. **/proc visibility:** because a fresh /proc cannot be mounted, a
   sandboxed process that reads the inherited /proc can enumerate host
   process IDs. Signalling/lifecycle isolation holds; information
   visibility is only partially restricted. The chroot rootfs mitigates
   this for the standard layout (no /proc is provided inside the MECC
   sandbox rootfs at all — the mountpoint exists but nothing is mounted
   on it, so /proc inside is an empty directory).
2. **No kernel memory cap:** cgroup memory limits are not writable, so
   memory enforcement is engine-level: preflight floor (256 MB),
   preflight estimate check, runtime RSS monitoring with recorded peak,
   and timeouts. A runaway process can be killed on timeout but cannot
   be hard-capped by the kernel in this environment.
3. **Root:** the VM executes as root. Inside the sandbox the process
   runs in a user namespace (mapped root) plus chroot; this is real
   namespace isolation, but it is operated by a root-owned supervisor
   and must not be oversold as equivalent to a separate VM.
4. The sandbox rootfs exposes the host's /usr, /lib, /lib64 read-only —
   a sandboxed process can read system binaries/libraries. It cannot
   read /home, /etc (not bound), or any project other than its own.

## Verdict

**Effective isolation is DEMONSTRATED** for the MECC sandbox backend
(user+mount+network+pid namespaces + chroot rootfs + read-only project
bind + designated writable work directory + environment scrubbing),
with the limitations above recorded. Per the Phase 3 directive §11,
this enables execution **for synthetic fixtures in acceptance testing
only**. Execution of the 49 discovered projects remains **BLOCKED**
— it is outside this phase's authorization regardless of the sandbox.

Copyright © Devin B. Royal. All Rights Reserved.
