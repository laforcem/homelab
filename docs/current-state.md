---
title: Current State
last_verified: 2026-10-26
verified_against:
  - pve (VMs, storage, disks, backup job)
  - pbs (datastores, sync, prune, garbage collection)
  - warden (Docker, ufw, Tailscale, NFS)
  - chimaera (kubectl, Helm, ufw, NFS exports, fstab)
  - valet (ports, mounts)
  - mrgutsy (Docker, packages, architecture)
  - asusrouter (bridges, subnets, port-forward, chain names)
  - Dropbox at /mnt/y (VolSync repos, volume tarballs)
  - Backblaze B2 (bucket lifecycle rule)
  - Healthchecks (check list)
not_verified:
  - mrgutsy firewall (sudo failed over SSH)
  - Router firewall rules (only chain names checked)
  - Media folder contents in Dropbox (only that nightly checks pinged)
---

<!-- AI AGENTS: READ THIS
When editing this file, DO:
- Be as clear and concise as possible
- Write as few words as are grammatically necessary to convey important information
- Add information that is descriptive of the current state and nothing more
- Use technical terms when they are descriptive and necessary
- Include information about hardware, which is less mutable than software
DO NOT:
- Add any narratives, stories, or long tales
- Be overly verbose
- Use unnecessary jargon in places where plain English suffices
- Add information that will naturally rot: volume sizes, memory usage, or anything that could otherwise be accessed by pulling live state. Software is more mutable than software.
 -->

# Current State

Query live systems for anything they can answer. This file records only what they can't.

## Hosts

| Host | Role | Address | OS |
|---|---|---|---|
| `pve` | Proxmox hypervisor (physical, 6 cores) | `192.168.10.10` | Proxmox |
| `pbs` | Proxmox Backup Server (VM 102) | `192.168.10.11` | Proxmox |
| `warden` | Docker Compose host (VM 104), trusted-network services | `192.168.10.12` | Debian 13 |
| `valet` | Personal assistant host (VM 105), config in the Moltron repo | `192.168.10.14` | Debian 13 |
| `chimaera` | Single-node k3s cluster (VM 100), public entry point | `192.168.40.10` | Debian 13 |
| `mrgutsy` | OCI cloud VM (ARM), Docker Compose. Address not committed. | n/a | Ubuntu 26.04 |

Addressing on VLAN 10 (`192.168.10.0/24`):

| Range | Use |
|---|---|
| `.1`–`.9` | Network equipment |
| `.10`–`.19` | Servers and hypervisors |
| `.20`–`.29` | Reserved for other static hosts |
| `.100`–`.254` | DHCP |

VLAN 40 (`192.168.40.0/24`) has no ranges yet. `chimaera` takes `.10`, matching VLAN 10.

`mrgutsy` runs only voice and game traffic, which stays off the home network on purpose.

## Workloads

Each host's Caddy config (`compose/caddy/<host>/conf/Caddyfile`) is the authority on routes. These tables summarize it.

### warden

Trusted VLAN 10. Routes are internal (`*.lan.$DOMAIN`).

| Service | Route |
|---|---|
| adguard-home | `adguard.lan.$DOMAIN` |
| monitoring-grafana | `grafana.lan.$DOMAIN` |
| speedtest-tracker | `speedtest.lan.$DOMAIN` |
| music-assistant | `mass.lan.$DOMAIN` |
| mere-medical | `med.lan.$DOMAIN` |
| openclaw (runs on `valet`) | `openclaw.lan.$DOMAIN` |
| career-ops dashboard (runs on `valet`) | `career.lan.$DOMAIN`, behind basic auth |
| audiomuse-ai (runs on `chimaera`) | `audiomuse.lan.$DOMAIN` |
| Flux dashboard (runs on `chimaera`) | `flux.lan.$DOMAIN`, behind basic auth |
| caddy, doco-cd, docker-socket-proxy, oci-backup, porkbun-ddns, ppld-calendar, router-sync, steamdeck-monitor, icloudpd, icloudpd-telegram-bot, monitoring-prometheus, monitoring-node-exporter, monitoring-cadvisor, monitoring-adguard-exporter | None |

- **doco-cd** polls this repo and deploys every stack, itself included (its stack is in the root `.doco-cd.yaml`). A self-update restarts it briefly. It reaches Docker through `docker-socket-proxy`, which Ansible owns, so doco-cd never recreates its own connection.
- **router-sync**, **ppld-calendar** and **steamdeck-monitor** build from their own repos (`laforcem/router-sync`, `laforcem/ppld-calendar`, `laforcem/steamdeck-monitor`). This repo holds only their deployment config.
- **steamdeck-monitor** polls Steam once a minute and sends a Telegram message (its own bot) when a watched Steam Deck refurb model comes into stock or sells out. It watches the 512 GB and 1 TB OLED refurbs; the Dock is available but off until a Deck is owned (`WATCH`). It cross-checks against steamhardwarestock.com and pings a Healthchecks check (`Steam Deck Monitor (warden)`) on every loop.
- **icloudpd** stays on the trusted VLAN to keep Apple credentials out of the DMZ. It writes to the lab drive over NFS at `/mnt/lab/icloud` and skips a user's run if `<user directory>/.mounted` is missing, which guards against a dropped mount.
- **mere-medical** pulls records from patient portals. They are stored in the browser that opens it, not on warden, so nothing is backed up.
- **music-assistant** uses the host network because Cast discovery is multicast. Ufw allows the web UI (`8095`) from `caddy-internal` only, and the audio stream (`8097`) from the IoT VLAN, where the Cast speakers fetch it. The router's `IOT_FWD` chain also permits this. The router's Avahi mDNS reflector lets it find the speakers. Sources (Navidrome via Subsonic, Spotify via Soloist) are set in its UI, not git. Soloist pairs on a random TCP port that ufw blocks, so re-pairing needs a temporary rule.

### chimaera

DMZ VLAN 40, k3s. The router forwards ports 80 and 443 here (set in the router GUI, not tracked in git). Routes are public (`$DOMAIN`).

| Service | Route |
|---|---|
| actual | `budget.$DOMAIN` |
| actual-mcp | `budget.$DOMAIN/mcp` |
| audiobookshelf | `audiobooks.$DOMAIN` |
| immich | `photos.$DOMAIN` |
| miniflux | `miniflux.$DOMAIN` |
| navidrome | `music.$DOMAIN` (`nd.$DOMAIN` redirects here) |
| nd-simple-rpc | `presence.music.$DOMAIN` |
| tandoor | `recipes.$DOMAIN` |
| audiomuse-ai | None. Warden serves it. |
| simplefin-bridge | None. Only Actual can reach it. See below. |
| samba | None. SMB on port 445. |
| media-backup | None. Nightly CronJob. |
| pinterest-immich | None. Daily CronJob in the `immich` namespace that mirrors Pinterest boards into Immich albums, dated by save time. The board list and the owning Immich user's API key are in Bitwarden. Its own Kustomization. Needs Pinterest session cookies from Bitwarden; when they expire the run fails with a message saying so. |

- **Flux** reconciles everything in `k3s/` from `main` every 5 minutes (setup and recovery: `k3s/clusters/starcliff/README.md`). Nothing under `k3s/` is applied by hand; Flux reverts it. Apps are in `k3s/apps/` (one Kustomization each; Immich is also a `HelmRelease`), infra in `k3s/infra/`. The Flux Operator, `bitwarden-access-token`, `bitwarden-tls-certs`, cert-manager (Ansible) and Traefik (k3s addon) are not under Flux.
- Flux failures alert through Alertmanager like everything else (see Alerting). Flux's own notification-controller sends nothing. The `DOMAIN` reaches manifests through the `flux-vars` Secret, an ExternalSecret.
- **Flux dashboard**: the Flux Operator's web UI, NodePort `30200` on `chimaera`, limited to warden by a NetworkPolicy and `externalTrafficPolicy: Local`. Warden's Caddy serves it at `flux.lan.$DOMAIN` behind basic auth (user `flux`; hash and password in Bitwarden: `flux_ui_basic_auth_hash`, `flux_ui_password`). The UI runs as one fixed identity that can reconcile, suspend, resume and restart workloads but cannot read Secrets (`k3s/infra/flux/dashboard/web-rbac.yaml`). The NetworkPolicy limits who can reach it to warden's address and the pod network, so the login stops every LAN host except warden: anything running on warden, or tailnet traffic routed through warden, skips it, and any pod can reach the service directly. Replace the shared login with OIDC if an identity provider is ever deployed.
- Miniflux, Immich, Tandoor and AudioMuse each run their own Postgres.
- **simplefin-bridge** (`k3s/apps/actual/simplefin-bridge.py`) is the SimpleFIN server Actual syncs from. It passes SimpleFIN's accounts through unchanged and adds one bank linked through Plaid, because Actual allows one SimpleFIN login per budget. If it is down, no account syncs, but nothing already imported is affected.
  - **Plaid is on the free Trial plan: 10 links ever, and removing one frees nothing.** If the bank needs a new login, Actual flags its accounts and the bridge logs `ITEM_LOGIN_REQUIRED`. Repair the existing link with `plaid link --item <item-id>`; never link the bank again.
  - Only posted transactions dated on or after `PLAID_SINCE` are returned.
  - After changing a Bitwarden value, restart the Deployment once the ExternalSecret has refreshed.
  - **Bypass**: set Actual's `simplefin_accessKey` secret back to `actual_simplefin_access_url` from Bitwarden (`POST /secret` on the Actual server, as the admin). Accounts linked through SimpleFIN keep working; the Plaid ones stop.
- Media sits on the lab drive (`/mnt/lab`) as local persistent volumes. Navidrome mounts music read-only and rescans on file changes, plus daily. Its liveness probe restarts it when the file watcher covers fewer folders than exist (a start during node boot once left most of the library unwatched).
- nd-simple-rpc is a Discord Rich Presence companion for Navidrome. Its plugin is installed into Navidrome's `/data/plugins` by an init container. Only its public port is routed; the internal port stays in-cluster.
- AudioMuse is reached through a NodePort that a NetworkPolicy limits to warden.
- AudioMuse keeps its settings in its database (`app_config`), and they override env vars. Lyrics analysis is off there (`LYRICS_ENABLED`, `LYRICS_ASR_ENABLE`; SemGrove weights audio 1.0, lyrics 0.0) because Whisper OOM-kills the worker. After Navidrome renames or moves files, run a sweep (`POST /api/servers/<id>/sweep`) so AudioMuse re-matches the new track IDs. Navidrome's `ND_AGENTS` lists `audiomuseai` second so it answers Instant Mix.
- **Samba** has one share, `[homelab]`, covering `/mnt/lab` for `malc` only. A NetworkPolicy limits it to the trusted LAN and the pod network, because ufw can't see this traffic. The tailnet can't reach it. The password comes from Bitwarden through an ExternalSecret.
- **external-secrets** reads Bitwarden Secrets Manager through the `bitwarden-secretsmanager` ClusterSecretStore.
- **cert-manager** issues Let's Encrypt certificates over HTTP-01, only for Ingresses annotated `cert-manager.io/cluster-issuer`. Traefik redirects HTTP to HTTPS except on ACME challenge paths.
- **CoreDNS override** (`k3s/infra/coredns-custom/`): inside the cluster, each public name resolves straight to `chimaera`. The DMZ can't reach its own public address (no hairpin NAT), so cert-manager's self-check would time out. Add each new app's hostname to that file.

### valet

Trusted VLAN 10, not on the tailnet (remote access goes through warden's subnet route). It runs OpenClaw directly on the host, not in Docker, on port 18789. It also runs the career-ops dashboard on port 3000, which has no login of its own. Warden proxies both, and ufw allows both ports from warden only.

### mrgutsy

Public (`$DOMAIN`).

| Service | Route |
|---|---|
| teamspeak | Own subdomain, no Caddy. Raw UDP on 9987, so DNS points straight at the host. |
| girls-server (Minecraft, port 25570) | None |
| herobrines-mansion, mc-sloth-kingdom (Minecraft) | None. Stopped. |

A Caddy container holds the wildcard certificate and aborts every web request, so it serves no site. TeamSpeak is amd64-only and runs under QEMU emulation (see `compose/teamspeak/README.md`). A probe on `chimaera` (`k3s/infra/external-probes/`) tests it every 5 minutes and reports to Healthchecks.

Nothing deploys to `mrgutsy` automatically. It runs a manual checkout of this repo at `~/homelab`; to update, `git pull` there, then `docker compose up -d` in `compose/teamspeak` and `docker compose up -d --build` in `compose/caddy/mrgutsy`. Each stack's `.env` sits untracked beside its `compose.yaml`.

## Storage

`pve` has three pools. None is shared.

| Pool | Backing | Holds |
|---|---|---|
| `local-zfs` | 238 GiB NVMe, ZFS | VM boot disks |
| `truelab` | ~500 GB HDD, LVM-thin | `chimaera`'s lab drive at `/mnt/lab`. Declared in `terraform/chimaera.tf` so applies don't detach it. |
| `pbs-b2-cache` | ~500 GB USB HDD | Two `pbs` virtual disks: the local datastore `backups` and the cache for the B2 datastore `b2-offsite` |

## Backup

Times are nightly. The lab drive is excluded from PBS (`backup=0`, too big for the datastore) and covered by Dropbox.

```mermaid
flowchart LR
    subgraph pbs ["PBS (pve)"]
        vms["warden, valet,<br>chimaera boot disk"] -->|"03:00 vzdump"| local[("backups")]
        local -->|"04:30 sync"| b2[("b2-offsite<br>Backblaze B2")]
    end

    subgraph dropbox ["Dropbox"]
        d[("Homelab/...")]
    end

    lab["chimaera /mnt/lab<br>media libraries"] -->|"01:00 rclone"| d
    pg["Postgres"] -->|"02:30 pg-dump"| dump["dump PVC"]
    dump -->|"VolSync restic"| d
    pvc["k3s app PVCs"] -->|"VolSync restic"| d
    vols["warden volumes"] -->|"03:15 to 04:00 sidecars"| d
```

### Whole VMs (PBS)

- A sync job (`backups-to-b2`) copies `backups` to the B2 datastore `b2-offsite` (bucket `starcliff-lab`). It never removes vanished snapshots, so only B2's own prune job trims B2.
- Both datastores keep 7 daily, 4 weekly and 3 monthly snapshots. Prune runs at 05:30 (`backups`) and 05:45 (`b2-offsite`). Garbage collection, which frees the space prune leaves behind, runs daily at 06:30 (`backups`) and Sundays at 07:00 (`b2-offsite`). Weekly was too rare for `backups`: the disk filled before Sunday and VM backups failed.
- The B2 bucket lifecycle must be "Keep only the last version of the file". With B2's default, PBS deletions free no space.
- Healthchecks monitors the vzdump and sync jobs through webhook notifications.

### Media library

The `media-backup` CronJob (`k3s/apps/media-backup/`) copies `icloud`, `immich` (thumbnails and encoded video excluded), `movies`, `music` and `audiobooks` from `/mnt/lab` to `dropbox:Homelab/<name>` with rclone. Changed and deleted files move to `<name>-deleted/<date>` for 30 days. Each folder has its own Healthchecks check. Dropbox rate-limits small-file writes, so a run with many new iCloud sidecar files can run long.

### k3s app data (VolSync)

VolSync backs up PVCs with restic to `dropbox:Homelab/backups/<app>`, keeping 7 daily, 4 weekly and 3 monthly.

| ReplicationSource | Time |
|---|---|
| `actual`, `immich`, `miniflux` | 03:00 |
| `audiobookshelf` | 03:15 |
| `navidrome-data`, `tandoor-media` | 03:30 |
| `nd-simple-rpc-state` | 03:35 |
| `audiomuse-dump`, `tandoor-dump` | 03:45 |

- Postgres is never backed up by copying its data directory. A `pg-dump` CronJob writes a dump to its own PVC, and VolSync backs up that PVC (Immich, Miniflux, Tandoor at 02:30; AudioMuse at 02:40).
- The Immich ML model cache is not backed up.
- rclone needs the Dropbox app's client ID and secret, because the token is bound to that app.
- Never set `spec.trigger.manual` on a `ReplicationSource`. It pauses the schedule.

### warden volumes

An `offen/docker-volume-backup` sidecar tars each volume to Dropbox, keeping 30 days. Healthchecks monitors each.

| Volume | Time | Dropbox folder |
|---|---|---|
| `adguard-home_config` | 03:15 | `Homelab/adguard-home` |
| `speedtest-tracker` | 03:30 | `Homelab/speedtest-tracker` |
| `icloudpd_sessions` | 03:45 | `Homelab/icloudpd` |
| `music-assistant_data` | 04:00 | `Homelab/music-assistant` |

Not backed up: Grafana and Prometheus data (dashboards come from git, metrics regenerate) and doco-cd's `/data` volume ([#95](https://github.com/laforcem/homelab/issues/95)). `oci-backup` covers OCI resources (see `compose/oci-backup/README.md`).

## Network

```mermaid
flowchart TB
    internet([Internet]) -->|"ports 80, 443"| router[Router]
    tailnet([Tailscale clients]) -->|subnet route| warden

    subgraph v10 ["VLAN 10: Servers"]
        pve
        pbs
        warden
        valet
    end

    subgraph v40 ["VLAN 40: DMZ"]
        chimaera
    end

    subgraph v20 ["VLAN 20: IoT"]
        speakers[Cast speakers]
    end

    router -->|port-forward| chimaera
    speakers -->|"audio stream, port 8097"| warden
    warden -->|"Grafana queries, ports 30090 and 30100"| chimaera
    warden -->|"NFS: icloud"| chimaera
    valet -->|"NFS: music"| chimaera
```

Arrows show who starts the connection. The DMZ never starts one toward VLAN 10.

| VLAN | Bridge | Use |
|---|---|---|
| 10 | `br0` | Servers |
| 20 | `br52` | IoT |
| 30 | `br54` | Guest |
| 40 | `br53` | DMZ |

The router isolates VLANs with custom iptables chains (`IOT_FWD`, `DMZ_FWD`, others). Its config lives on the router (`/jffs/scripts/`), not in this repo.

`warden` is the only Tailscale subnet router, advertising `192.168.10.0/24` and `192.168.40.0/24`. It runs `--accept-dns=false` because Tailscale DNS would conflict with AdGuard Home on port 53.

## Monitoring

- **Grafana** runs once, on warden, and queries `chimaera`'s Prometheus and Loki over NodePorts `30090` and `30100`. A NetworkPolicy and `externalTrafficPolicy: Local` limit both to warden, because ufw can't restrict NodePorts. Nothing is pushed out of the cluster.
- **warden → cluster**: warden's Prometheus remote-writes `up`, `container_last_seen` and root-filesystem series to `chimaera`'s Prometheus (receiver on, same NodePort), labels trimmed to `job`, `instance`, `host`, `name`, `mountpoint`, `fstype`, `device`. warden has no Alertmanager; its alerts are evaluated in the cluster.
- **In-cluster stack** (`k3s/infra/monitoring/`; four Helm releases managed by Flux, see its README): `kube-prometheus-stack` (Prometheus with 10-day retention, Alertmanager, node-exporter, kube-state-metrics; Grafana off), `loki` (14-day retention) and `alloy` (ships container logs to Loki) and `prometheus-blackbox-exporter` (app probes).
- Prometheus scrapes Traefik, cert-manager and VolSync. VolSync's metrics sit behind an auth proxy, so Prometheus's ServiceAccount is bound to `volsync-metrics-reader` (`k3s/infra/volsync/metrics.*`).
- **App probes**: blackbox exporter `Probe` objects (`k3s/infra/monitoring/app-probes.probe.yaml`) check Actual, Audiobookshelf, Immich, Miniflux, Navidrome, simplefin-bridge and Tandoor every minute. The `AppDown` alert fires after 5 minutes of failures.

### Alerting

- **Delivery**: Alertmanager sends everything to a dedicated Telegram bot, one chat, no severity tiers and no paging. The bot token and chat ID come from Bitwarden through the `alertmanager-telegram` ExternalSecret. Messages are short: status, alert name, one sentence (a custom template in `kube-prometheus-stack.values.yaml`). Alertmanager has no volume and no ingress; restarting it loses silences, and firing alerts re-notify once.
- **Rules**: one hand-written `PrometheusRule` (`k3s/infra/monitoring/rules/alerts.prometheusrule.yaml`) with unit tests (`bash rules/test.sh`, needs `promtool` and `yq`). kube-prometheus-stack's default alerts are off; its recording rules stay on because the Grafana dashboards use them. Alerts: crash loops, OOM kills, scrape targets down, app probes, cert-manager not ready or expiring in under 14 days, failed VolSync mover Jobs, no VolSync sync in 30 hours (a kube-state-metrics custom-resource-state metric on `ReplicationSource`), low disk (the `lab` drive under 15% free, chimaera's and warden's root under 20%), and warden: `WardenNotReporting` (no series for 10 minutes) and `WardenContainerDown` (adguard-home, caddy-warden, doco-cd, docker-proxy or icloudpd unseen for 10 minutes).
- **Flux**: kube-state-metrics exports `gotk_resource_info` (ready and suspended state) for GitRepository, HelmRepository, HelmChart, OCIRepository, Kustomization and HelmRelease through a custom-resource-state config. `FluxObjectNotReady` fires after 10 minutes of `Ready=False`, so transient fetch errors that Flux retries itself stay quiet, and Telegram gets a RESOLVED message on recovery. `FluxObjectSuspended` fires after 30 minutes suspended.
- **Watchdog**: an always-firing alert posts to the `Alertmanager Watchdog` Healthchecks check every 5 minutes. If the pings stop, Healthchecks messages Telegram, which covers Prometheus, Alertmanager or chimaera being down.
- **AudioMuse analysis**: the `audiomuse-analysis-probe` CronJob (hourly) reads AudioMuse's `task_status` table and pings the `AudioMuse nightly analysis` check. It reports failure when the latest analysis failed or the last success is over 52 hours old (the analysis runs Sunday to Friday, so a 48-hour gap is normal).
- **Kubeconfig cert**: the `kubeconfig-cert-watch` CronJob (daily) hashes chimaera's k3s admin client cert and posts an alert when it changes, because downstream copies of the kubeconfig do not renew themselves (#101). It records the hash in a ConfigMap on its first run.
- **Still on Healthchecks**: jobs outside the cluster (PBS, vzdump, warden volume backups, the mrgutsy OCI boot-volume backup run by `oci-backup`, the TeamSpeak probe), the media-backup and pinterest-immich CronJob checks, plus the Watchdog and AudioMuse checks above. The free plan allows 20 checks.
- **Not alerted**: a ReplicationSource that has never synced has no `lastSyncTime`, so the 30-hour alert stays silent for it. `volsync_volume_out_of_sync` and the missed-interval metric are untested against a paused schedule and are not used.

## Provisioning

**Terraform** (`terraform/`) provisions `pve` VMs with the `bpg/proxmox` provider: `warden.tf`, `valet.tf`, `chimaera.tf`, cloned from a Debian 13 cloud-init template (VM 103). The API token comes from Bitwarden Secrets Manager. State is local. `chimaera` uses `vlan_id = 40` on `vmbr0`; `warden` and `valet` are untagged (VLAN 10).

**Ansible** (`ansible/`) configures `warden` and `chimaera`. From `ansible/` (see its README):

```
set -a && source ../terraform/.env && set +a
ansible-playbook playbooks/main.yaml
```

| Role | Hosts | Does |
|---|---|---|
| `common` | All | Hostname, `qemu-guest-agent`, unattended upgrades, timezone, NTP. SSH hardening (no passwords, no root). ufw deny-by-default with SSH and Tailscale allowed, plus routing rules for warden's subnet-router role. `monthly-reboot.timer`: first Monday of the month (warden 05:15, chimaera 05:30), reboots only if `/var/run/reboot-required` exists or uptime is over 90 days, which keeps k3s restarting inside its 120-day certificate renewal window. |
| `utility-services` | warden | Frees port 53 from systemd-resolved. Installs Tailscale (reusable Bitwarden auth key, rotated every 90 days), Docker with Compose, and doco-cd (bootstrapped once, then self-managing from git). Automounts `/mnt/lab/icloud` over NFS with `hard`, so an outage blocks writes instead of exposing the empty local mount point. `docker-prune.timer` (Sundays 06:30) removes unused images and build cache older than a week, and trims the BuildKit container doco-cd builds in to 2 GB. |
| `k3s` | chimaera | See below. |
| `cert-manager` | chimaera | cert-manager (Helm), a `letsencrypt` ClusterIssuer (HTTP-01), and Traefik's HTTP-to-HTTPS redirect. |
| `valet-music` | valet | Mounts the music export at `/mnt/music`. Valet otherwise comes from the Moltron repo and skips `common`. |

The `k3s` role:

- Installs k3s with defaults (Traefik, ServiceLB, `local-path-provisioner`) and `--tls-san k3s.lan.$DOMAIN`. That name is a manual AdGuard DNS rewrite to `192.168.40.10`, not tracked in git.
- Sets kubelet image GC to start at 75% root disk and clean down to 65% (drop-in under `/var/lib/rancher/k3s/agent/etc/kubelet.conf.d/`), below `RootDiskLow`'s 80%. Kubelet's 85/80 defaults let Renovate's monthly image bumps hold the disk above the alert line.
- Opens ufw for `6443/tcp` (kube API) from the LAN and Tailscale (`100.64.0.0/10`), and `80/tcp` and `443/tcp` from anywhere.
- Writes the kubeconfig to the operator's `~/.kube/config`, named `starcliff`.
- Mounts the lab drive at `/mnt/lab` (XFS, by UUID) with no `nofail`: a missing drive fails the mount instead of letting volumes land on the 32 GB root disk.
- Exports `/mnt/lab/icloud` to warden and `/mnt/lab/music` to valet over NFS, each to one host only (`all_squash`, uid/gid 1000). Ufw allows `2049/tcp` from those two hosts only.

## Dependency updates

Renovate (Mend hosted app, `.github/renovate.json5`) opens one grouped non-major PR and one Immich PR on the 1st of each month. Majors wait for a tick on its Dependency Dashboard issue. Postgres and Redis majors and Immich's Postgres image are excluded. Merged PRs deploy through Flux (k3s) and doco-cd (warden); `mrgutsy` is not deployed automatically. Host OS packages update through unattended-upgrades on Ansible-managed VMs; `pve` and `pbs` are updated by hand (`apt dist-upgrade`, then a `pve` reboot, which restarts every VM and takes warden's DNS down for a few minutes). Both use Proxmox's no-subscription repository; the enterprise repositories are disabled.

## Known gaps

- **ZFS errors on `pve`** reach no alert. `rpool` is a single NVMe with no redundancy; a scrub runs monthly (Proxmox default) but nothing reports `zpool status` problems. Check `zpool status -x` after any host trouble.
- **valet's kernel** is held back (`linux-image-amd64` marked hold, from the Moltron repo), so it runs an older kernel than the other VMs.

- **AdGuard accounts** for `router-sync` and `monitoring-adguard-exporter` exist only in AdGuard's live config, so a fresh deploy loses them. AdGuard has no read-only role, so the exporter has full API access.
- **speedtest-tracker `/prometheus`** has no IP allowlist. Caddy returns 404 for it on `speedtest.lan.$DOMAIN`, and Prometheus scrapes it container to container.
- **node-exporter** (host port `9100`) is allowed through ufw only from `172.21.0.0/16`, the `caddy-internal` subnet. If Docker recreates that network on a different subnet, Prometheus loses the target until the rule is updated.
- **Unpinned images:** `speedtest-tracker` and `router-sync` run `:latest`. Every k3s image is pinned.
