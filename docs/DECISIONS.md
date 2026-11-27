# Technical decisions (contest build)

Plain-language reasons for the choices that shape this build.

### D-01 · The pipeline is our own services on Condense's Kafka
The Condense workspace we were given (`kafka-sandbox.condense.io`) offers Kafka management only: topics, messaging, consumer groups. It has no connector or transform builder. So the stream processing runs as our own small services that read and write Kafka topics on that cluster:
simulator → `vortex_telemetry_raw` → risk processor → `vortex_risk_decisions` → backend → dashboard. Invalid packets go to `vortex_telemetry_rejected` with reasons, and pipeline metrics go to `vortex_system_health`.
Topic and consumer-group names start with `vortex_` because the cluster's ACLs only allow that prefix for our identity.

### D-02 · Connection: SASL_PLAINTEXT + SCRAM-SHA-512, via aiokafka
The broker (`20.219.168.118:9093`) has no TLS and only enables SCRAM-SHA-512. We checked this with a TLS probe and Kafka's unauthenticated SASL handshake, and the Condense UI confirms it. `aiokafka` supports SCRAM and suits the async FastAPI backend. Because the link is unencrypted, only synthetic data is sent.

### D-03 · Local fallback bus
`MemoryBus` has the same interface as `KafkaBus`. Tests and offline demos run without the cluster, and the dashboard reports which mode is active (`stream_mode`).

### D-04 · Run from the repo root (`uv run python -m …`)
macOS marks the editable-install `.pth` file in `~/Documents` as hidden, and Python 3.12 skips hidden `.pth` files. Rather than fight that, the project isn't installed as a package (`[tool.uv] package = false`): pytest uses `pythonpath = ["."]` and scripts run as modules.

### D-05 · Secrets
Credentials live only in `.env` (git-ignored). `KafkaSettings` hides username and password from its `repr`, and scripts print only non-secret results.

### D-06 · Simulator: a simple heat-balance model per cell group
Each of a pack's 4 cell groups gains heat from I²R and from an injected fault, loses it to ambient, and shares it with its neighbours. Fault scenarios add heat and a voltage sag to one group. This produces localizable signals: a rising slope, a growing spread, and a voltage outlier in that group. The physics is illustrative and the data is labelled synthetic. Faults build over about 90 s; `intensity` scales them (×0.25–×3, and above ×1 is labelled "exaggerated demo setting"). The control API binds to 127.0.0.1 and is reached only through the backend's admin endpoints.
