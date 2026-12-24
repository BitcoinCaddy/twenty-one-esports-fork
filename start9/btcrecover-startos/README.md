<p align="center">
  <img src="icon.svg" alt="BTCRecover icon" width="21%">
</p>

# BTCRecover on StartOS

> Everything not listed in this document should behave the same as upstream
> BTCRecover. If a feature, setting, or behavior is not mentioned here, the
> upstream documentation is accurate and fully applicable — see the
> Documentation section of `instructions.md` for links.

[BTCRecover](https://github.com/3rdIteration/btcrecover) recovers wallet passwords, seed phrases and passphrases that their owner still partly remembers. Upstream is a set of command-line programs. This package adds a small web interface around them and a sandbox that cuts them off from the network and the disk.

- **Upstream repo:** <https://github.com/3rdIteration/btcrecover>
- **Wrapper repo:** <https://github.com/BitcoinCaddy/twenty-one-esports-fork>, folder `start9/btcrecover-startos`

This is a community package. Neither Start9 nor the BTCRecover developers have reviewed it. The icon is our own, upstream has none.

---

## Table of Contents

- [Image and Container Runtime](#image-and-container-runtime)
- [Volume and Data Layout](#volume-and-data-layout)
- [File Models](#file-models)
- [Dependencies](#dependencies)
- [Network Access and Interfaces](#network-access-and-interfaces)
- [Installation and First-Run Flow](#installation-and-first-run-flow)
- [Actions](#actions)
- [Tasks](#tasks)
- [Health Checks](#health-checks)
- [Backups and Restore](#backups-and-restore)
- [Limitations and Differences](#limitations-and-differences)
- [Quick Reference for AI Consumers](#quick-reference-for-ai-consumers)

---

## Image and Container Runtime

One image, built from the `Dockerfile` in this folder. The base image, the BTCRecover source and every Python package are pinned by hash.

| Property      | Value                              |
| ------------- | ---------------------------------- |
| Image         | built locally (`dockerBuild`)      |
| Architectures | x86_64, aarch64                    |
| Command       | `python3 -s -B /app/launcher.py`   |

| Subcontainer     | Purpose                                       |
| ---------------- | --------------------------------------------- |
| `btcrecover-sub` | The `primary` daemon — the one to `attach` to |

`/app` holds our code, `/opt/btcrecover` the unchanged upstream program:

| File                  | Job                                                                       |
| --------------------- | ------------------------------------------------------------------------- |
| `launcher.py`         | Runs as root for a moment: RAM disk, socket, empty network, drops root    |
| `server.py`           | Web server with login, uploads and JSON API, Python standard library only |
| `recipes.py`          | Turns each form into a BTCRecover command line                            |
| `jobs.py`             | Runs one search at a time and reads its progress                          |
| `runner.py`           | Calls BTCRecover in a process of its own                                  |
| `static/`             | The web page, no framework and no external resources                      |

**How the sandbox works.** The launcher mounts a private tmpfs at `/ram`, opens the listening socket, moves into a new and empty network namespace, drops to an unprivileged user and only then starts the web server. The server keeps the open socket, so it can answer visitors but cannot connect to anything, and neither can BTCRecover. If a host does not allow one of these steps, the health check and the web page say so, and searches need an explicit confirmation or stay blocked.

## Volume and Data Layout

One volume, and the daemon does not mount it.

| Volume    | Mount Point | Purpose                                    |
| --------- | ----------- | ------------------------------------------ |
| `startos` | none        | `store.json` with the hash of the password |

Seeds, passwords, wallet files and results only ever exist in the memory of the daemon and in `/ram`. "Erase all" empties `/ram` and replaces the process, which drops its old memory. Memory that the host moves to a swap partition is outside of this protection, so the page warns if the host has one.

## File Models

| File         | Volume    | Keys                                                 |
| ------------ | --------- | ---------------------------------------------------- |
| `store.json` | `startos` | `uiPasswordHash`: scrypt hash of the UI password     |

The password itself is never stored. Changing the hash restarts the daemon.

## Dependencies

None.

## Network Access and Interfaces

One interface. The service makes no outbound connections and cannot make any.

| Interface | Id   | Type | Port | Description                           |
| --------- | ---- | ---- | ---- | ------------------------------------- |
| Web UI    | `ui` | ui   | 8080 | Set up searches and see their results |

The port is bound on the `ui-multi` MultiHost. The login hands out a bearer token that the page keeps in the session storage of its tab. It uses no cookies, because all services of a server share one host name and would receive them.

## Installation and First-Run Flow

A critical task asks for a password for the web interface. The service cannot start without it. After that the web interface is ready, and its self-test shows whether everything works on this machine.

## Actions

| Action          | Id             | When  | Effect                                                             |
| --------------- | -------------- | ----- | ------------------------------------------------------------------ |
| Create Password | `set-password` | any   | Creates a random password, stores its hash, shows the password once |

Running it again replaces the password and restarts the service, which ends a running search.

## Tasks

| Task                               | Severity | Raised when                | Cleared by        |
| ---------------------------------- | -------- | -------------------------- | ----------------- |
| The web interface needs a password | critical | `uiPasswordHash` is unset  | `set-password`    |

## Health Checks

| Check       | Displayed       | Method                                                     |
| ----------- | --------------- | ---------------------------------------------------------- |
| `primary`   | "Web Interface" | Port 8080 is listening                                     |
| `isolation` | "Isolation"     | `GET /healthz` reports an empty network and a RAM disk     |

A failing `isolation` check does not stop the service. It means that this host refused a part of the sandbox. The same check posts a StartOS notification when a search that took more than five minutes has ended.

## Backups and Restore

The `startos` volume is backed up, which is only the hash of the password. Searches, inputs and results are never part of a backup, on purpose.

## Limitations and Differences

1. **CPU only.** The OpenCL and CUDA code of upstream is present but has no drivers.
2. **No address database.** Seed searches need an address or an extended public key. The databases upstream offers take many gigabytes.
3. **Fewer coins.** The packages for Solana, Tron, Cosmos, Polkadot, Tezos, Stellar, Hedera, MultiversX, Avalanche, Secret Network, Helium, Groestlcoin, Ethereum validators and BitGo are not installed.
4. **All script types for an xpub.** Upstream treats every `xpub` as a legacy account and misses SegWit and Taproot accounts that were exported as `xpub`. The forms search all of them, and the account number that the key belongs to.
5. **Password lists are converted to UTF-8.** Upstream silently replaces characters it cannot decode, which loses passwords with umlauts from old Windows lists.
6. **One search at a time**, at the lowest CPU priority and with a memory limit, so the other services stay usable.
7. **Searches do not survive a restart.** The progress in the service log is enough to continue one.

---

## Quick Reference for AI Consumers

```yaml
package_id: btcrecover
image: dockerBuild # ./Dockerfile
architectures:
  - x86_64
  - aarch64
subcontainers:
  - btcrecover-sub # the only container
volumes:
  startos: null # not mounted, holds store.json
file_models:
  - store.json # uiPasswordHash
startos_managed_env_vars:
  - UI_PASSWORD_HASH
dependencies: []
interfaces:
  ui: { type: ui, port: 8080 }
actions:
  - set-password
tasks:
  - set-password # critical, while no password exists
health_checks:
  - primary # displayed "Web Interface"
  - isolation # displayed "Isolation"
```
