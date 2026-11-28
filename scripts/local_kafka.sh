#!/usr/bin/env bash
# A local Kafka broker configured like the Condense sandbox (SASL_PLAINTEXT + SCRAM-SHA-512 only),
# for testing the real Kafka code path without the shared cluster.
#   ./scripts/local_kafka.sh start   -> broker on localhost:19093, topics created
#   ./scripts/local_kafka.sh env     -> prints the env vars to point ThermaGuard at it
#   ./scripts/local_kafka.sh stop
# It uses its OWN generated test user (data/local_kafka.env, git-ignored), never the Condense login.
set -euo pipefail
cd "$(dirname "$0")/.."
NAME=thermaguard-local-kafka
IMAGE=apache/kafka:3.9.0
ENVF=data/local_kafka.env
PORT="${LOCAL_KAFKA_PORT:-19093}"

case "${1:-start}" in
start)
  mkdir -p data
  if [ ! -f "${ENVF}" ]; then
    PW="$(openssl rand -hex 16)"
    printf 'STREAM_MODE=condense\nKAFKA_BOOTSTRAP_SERVERS=127.0.0.1:%s\nKAFKA_SECURITY_PROTOCOL=SASL_PLAINTEXT\nKAFKA_SASL_MECHANISM=SCRAM-SHA-512\nKAFKA_USERNAME=vortex_local\nKAFKA_PASSWORD=%s\nKAFKA_TOPIC_PREFIX=vortex_\n' "${PORT}" "${PW}" > "${ENVF}"
    chmod 600 "${ENVF}"
  fi
  PW="$(grep '^KAFKA_PASSWORD=' "${ENVF}" | cut -d= -f2)"
  docker rm -f "${NAME}" >/dev/null 2>&1 || true
  docker run -d --name "${NAME}" -p "127.0.0.1:${PORT}:9093" -e LOCAL_PW="${PW}" --entrypoint bash "${IMAGE}" -c '
    set -e
    cat > /tmp/server.properties <<PROPS
process.roles=broker,controller
node.id=1
controller.quorum.voters=1@localhost:9095
listeners=INTERNAL://:9092,EXTERNAL://:9093,CONTROLLER://:9095
advertised.listeners=INTERNAL://localhost:9092,EXTERNAL://127.0.0.1:'"${PORT}"'
listener.security.protocol.map=INTERNAL:PLAINTEXT,EXTERNAL:SASL_PLAINTEXT,CONTROLLER:PLAINTEXT
inter.broker.listener.name=INTERNAL
controller.listener.names=CONTROLLER
sasl.enabled.mechanisms=SCRAM-SHA-512
listener.name.external.scram-sha-512.sasl.jaas.config=org.apache.kafka.common.security.scram.ScramLoginModule required;
offsets.topic.replication.factor=1
transaction.state.log.replication.factor=1
transaction.state.log.min.isr=1
auto.create.topics.enable=false
log.dirs=/tmp/kraft-logs
PROPS
    /opt/kafka/bin/kafka-storage.sh format -t "$(/opt/kafka/bin/kafka-storage.sh random-uuid)" \
      -c /tmp/server.properties --add-scram "SCRAM-SHA-512=[name=vortex_local,password=${LOCAL_PW}]" >/dev/null
    exec /opt/kafka/bin/kafka-server-start.sh /tmp/server.properties' >/dev/null
  for _ in $(seq 1 60); do
    docker exec "${NAME}" /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --list >/dev/null 2>&1 && break
    sleep 1
  done
  for t in telemetry_raw telemetry_rejected risk_decisions system_health; do
    docker exec "${NAME}" /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 \
      --create --if-not-exists --topic "vortex_${t}" --partitions 3 --replication-factor 1 >/dev/null
  done
  echo "local Kafka (SCRAM-SHA-512) on 127.0.0.1:${PORT} with 4 vortex_ topics"
  ;;
env)
  grep -v '^#' "${ENVF}" | sed 's/^/export /'
  ;;
stop)
  docker rm -f "${NAME}" >/dev/null 2>&1 && echo "stopped" || echo "not running"
  ;;
*)
  echo "usage: $0 start|env|stop" >&2; exit 2 ;;
esac
