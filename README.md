# Homelab

> [!NOTE]
> An AI agent wrote this README. I plan to replace it with one I write myself.

My photos, music, budget, recipes, and more, served from one small computer at home.

This repo holds the configuration behind it. Merging an app change to `main` puts it live at home within minutes.

## What it runs

| App | What it does |
|---|---|
| [Immich](https://immich.app) | Stores and organizes photos |
| [Navidrome](https://www.navidrome.org) | Streams music |
| [AudioMuse-AI](https://github.com/NeptuneHub/AudioMuse-AI) | Finds similar songs and builds playlists |
| [Music Assistant](https://www.music-assistant.io) | Plays music on speakers around the house |
| [Audiobookshelf](https://www.audiobookshelf.org) | Streams audiobooks |
| [Actual Budget](https://actualbudget.org) | Tracks spending |
| [Tandoor](https://tandoor.dev) | Keeps recipes |
| [Miniflux](https://miniflux.app) | Reads RSS feeds |
| [AdGuard Home](https://adguard.com/adguard-home/overview.html) | Blocks ads and answers DNS for the network |
| [TeamSpeak](https://www.teamspeak.com) | Hosts voice chat |

Smaller tools are listed in [the full inventory](docs/current-state.md#workloads).

## How it fits together

The computer is an HP ProDesk 400 G5 Mini with a six-core Intel i5-9500T and 64 GB of RAM. [Proxmox](https://www.proxmox.com) divides it into virtual machines, each with its own job:

| Server | Where | Job |
|---|---|---|
| `chimaera` | Home, isolated network | Runs the public apps on Kubernetes ([k3s](https://k3s.io)) |
| `warden` | Home, trusted network | Runs private services on Docker Compose |
| `valet` | Home, trusted network | Runs a personal AI assistant |
| `pbs` | Home, trusted network | Backs up the other virtual machines |
| `mrgutsy` | Oracle Cloud | Runs voice chat and game servers, away from the home network |

At home, only `chimaera` accepts web traffic from the internet, and the router stops it from opening connections to the trusted network. A compromised public app has no direct path to the private services.

## How a change goes live

```mermaid
flowchart LR
    pr["Pull request"] -->|merge| main["main branch"]
    main -->|Flux| chimaera["chimaera<br>public apps"]
    main -->|Doco-CD| warden["warden<br>private services"]
```

[Flux](https://fluxcd.io) and [Doco-CD](https://github.com/kimdre/doco-cd) check this repo every five minutes and apply what changed. [Renovate](https://docs.renovatebot.com) opens pull requests for new app versions once a month.

[Terraform](https://developer.hashicorp.com/terraform) creates the virtual machines and [Ansible](https://docs.ansible.com) sets them up. I run both by hand, and I update `mrgutsy` by hand too.

Passwords and keys live in [Bitwarden Secrets Manager](https://bitwarden.com/products/secrets-manager/), not in this repo.

## When something breaks

- **Backups** run every night. The home virtual machines go to Backblaze B2; media and app data go to Dropbox.
- **Monitoring** uses Prometheus for metrics, Loki for logs, and Grafana for dashboards.
- **Alerts** arrive on Telegram. [Healthchecks](https://healthchecks.io) watches from outside, so I still hear about it if the whole lab goes down.

## Find your way around

| Folder | Contents |
|---|---|
| [`k3s/`](k3s) | Kubernetes apps and the services that support them |
| [`compose/`](compose) | Docker Compose services, one per folder |
| [`terraform/`](terraform) | Virtual machine definitions |
| [`ansible/`](ansible) | Server setup |
| [`docs/`](docs) | [Current state](docs/current-state.md): hosts, network, storage, backups, and known gaps |

To add an app or rebuild the cluster, start with the [cluster guide](k3s/clusters/starcliff/README.md).

This is my working setup, not a template. It won't run elsewhere unchanged, but I hope it gives you ideas for your own.
