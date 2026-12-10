#!/usr/bin/env bash
# Optional: WAIT_FOR=<cluster-id> waits for a running cluster first (spot quota).
# Run self-terminating EMR scaling clusters one after another (spot quota fits one large cluster),
# retrying a size once if its spot workers are reclaimed, then sync results.
#   bash aws/run_sequence.sh 6 3
set -uo pipefail
REGION=ap-northeast-2; BUCKET=advanced-big-data-pushkal-joden; PREFIX=inferflow
cd "$(dirname "$0")/.."
log() { echo "$(date +%T) $*"; }
state() { aws emr describe-cluster --region $REGION --cluster-id $1 --query Cluster.Status.State --output text 2>/dev/null || echo UNKNOWN; }
[ -n "${WAIT_FOR:-}" ] && until case $(state $WAIT_FOR) in TERMINATED*) true;; *) false;; esac; do sleep 60; done
for N in "$@"; do
  for try in 1 2; do
    CID=$(CORE_BID=${CORE_BID:-0.25} bash aws/run_unattended.sh $N | tail -1); log "w$N try $try: $CID"
    until case $(state $CID) in TERMINATED*) true;; *) false;; esac; do sleep 60; done
    aws emr list-steps --region $REGION --cluster-id $CID --query 'Steps[].[Name,Status.State,Status.Timeline.StartDateTime,Status.Timeline.EndDateTime]' --output text >> out/emr_final_steps.tsv
    r=$(aws emr describe-cluster --region $REGION --cluster-id $CID --query Cluster.Status.StateChangeReason.Message --output text); log "w$N $(state $CID): $r"
    [ "$(state $CID)" = TERMINATED ] && break
  done
done
aws s3 sync s3://$BUCKET/$PREFIX/out/final/ out/emr/final/ --region $REGION \
  --exclude "*features_res*" --exclude "*series_res*" --only-show-errors && log "synced"
