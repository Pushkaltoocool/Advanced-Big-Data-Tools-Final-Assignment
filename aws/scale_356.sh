#!/usr/bin/env bash
# Completes the 1/3/4/5/6-worker study: waits for the given self-terminating clusters (w3, w5),
# then launches w6 (spot quota fits 32 vCPU: w3+w5 together, w6 alone), waits, and syncs results.
#   bash aws/scale_356.sh <cid-w3> <cid-w5>
set -uo pipefail
REGION=ap-northeast-2; BUCKET=advanced-big-data-pushkal-joden; PREFIX=inferflow
cd "$(dirname "$0")/.."
log() { echo "$(date +%T) $*"; }
state() { aws emr describe-cluster --region $REGION --cluster-id $1 --query Cluster.Status.State --output text 2>/dev/null || echo UNKNOWN; }
wait_done() { for c in "$@"; do until case $(state $c) in TERMINATED*) true;; *) false;; esac; do sleep 60; done; log "$c $(state $c)"; done; }
steps() { aws emr list-steps --region $REGION --cluster-id $1 --query 'Steps[].[Name,Status.State,Status.Timeline.StartDateTime,Status.Timeline.EndDateTime]' --output text; }

wait_done "$@"
CID6=$(CORE_BID=${CORE_BID:-0.25} bash aws/run_unattended.sh 6 | tail -1); log "w6 cluster $CID6"
wait_done $CID6
for c in "$@" $CID6; do steps $c; done >> out/emr_final_steps.tsv
aws s3 sync s3://$BUCKET/$PREFIX/out/final/ out/emr/final/ --region $REGION \
  --exclude "*features_res*" --exclude "*series_res*" --only-show-errors && log "synced"
