#!/usr/bin/env bash
# Wait for all EMR steps to finish (only a successful, empty answer counts as idle), download results, terminate.
#   bash aws/finish.sh <cluster-id>
set -uo pipefail
CID=$1; REGION=ap-northeast-2; BUCKET=advanced-big-data-pushkal-joden; PREFIX=inferflow
cd "$(dirname "$0")/.."
log() { echo "$(date +%T) $*"; }
while true; do
  s=$(aws emr list-steps --region $REGION --cluster-id $CID --step-states PENDING RUNNING --query 'Steps[].Id' --output text) || { log "list-steps failed (login?)"; sleep 60; continue; }
  [ -z "$s" ] && break; sleep 30
done
log "all steps done"
aws emr list-steps --region $REGION --cluster-id $CID --query 'Steps[].[Name,Status.State,Status.Timeline.StartDateTime,Status.Timeline.EndDateTime]' --output text > out/emr_steps.tsv
aws s3 sync s3://$BUCKET/$PREFIX/out/ out/emr/ --region $REGION --exclude "*features_res60*" --exclude "*series_res60*" --only-show-errors && log "synced"
aws emr terminate-clusters --region $REGION --cluster-ids $CID && log "terminate requested"
aws emr describe-cluster --region $REGION --cluster-id $CID --query Cluster.Status.State --output text
