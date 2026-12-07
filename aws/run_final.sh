#!/usr/bin/env bash
# Scale-out study for the final: per-request model + per-second series on all 54.8M requests,
# at 1 -> 2 -> 4 core workers on one cluster. Downloads results and terminates when done, and
# terminates anyway after MAX_H hours (budget guard).
#   bash aws/run_final.sh                # launches a new cluster
#   bash aws/run_final.sh <cluster-id>   # reuse a running one
set -uo pipefail
REGION=ap-northeast-2; BUCKET=advanced-big-data-pushkal-joden; PREFIX=inferflow
REPS=${REPS:-1}; MAX_H=${MAX_H:-6}; GBT_ITER=${GBT_ITER:-60}
cd "$(dirname "$0")/.."
log() { echo "$(date +%T) $*"; }
T0=$(date +%s)

aws s3 cp src/inferflow_spark.py s3://$BUCKET/$PREFIX/code/ --region $REGION --only-show-errors
# on-demand workers: a spot reclaim killed the first attempt (all core nodes lost mid-run)
CID=${1:-$(CORE_BID=ondemand bash aws/emr_benchmark.sh launch | tail -1)}
log "cluster $CID"

finish() {
  aws emr list-steps --region $REGION --cluster-id $CID --query 'Steps[].[Name,Status.State,Status.Timeline.StartDateTime,Status.Timeline.EndDateTime]' --output text > out/emr_final_steps.tsv
  aws s3 sync s3://$BUCKET/$PREFIX/out/final/ out/emr/final/ --region $REGION \
    --exclude "*features_res*" --exclude "*series_res*" --only-show-errors && log "synced"
  aws emr terminate-clusters --region $REGION --cluster-ids $CID && log "terminate requested"
}
alive() {     # exit (after saving what exists) if the cluster has died
  st=$(aws emr describe-cluster --region $REGION --cluster-id $CID --query Cluster.Status.State --output text) || return 0
  case $st in TERMINAT*) log "cluster $st"; finish; exit 1;; esac
}
over_budget() { [ $(( $(date +%s) - T0 )) -gt $(( MAX_H * 3600 )) ]; }

wait_idle() {   # only a successful, empty answer counts as idle
  while true; do
    over_budget && { log "time cap ${MAX_H}h reached"; finish; exit 1; }
    s=$(aws emr list-steps --region $REGION --cluster-id $CID --step-states PENDING RUNNING --query 'Steps[].Id' --output text) \
      || { log "list-steps failed (login?)"; sleep 60; continue; }
    alive; [ -z "$s" ] && return; sleep 30
  done
}
wait_cluster() {
  while true; do
    over_budget && { finish; exit 1; }
    st=$(aws emr describe-cluster --region $REGION --cluster-id $CID --query Cluster.Status.State --output text) || { sleep 60; continue; }
    case $st in WAITING|RUNNING) return;; TERMINAT*) log "cluster $st"; exit 1;; esac; sleep 30
  done
}
resize() {
  IG=$(aws emr describe-cluster --region $REGION --cluster-id $CID --query "Cluster.InstanceGroups[?InstanceGroupType=='CORE'].Id" --output text)
  aws emr modify-instance-groups --region $REGION --cluster-id $CID --instance-groups InstanceGroupId=$IG,InstanceCount=$1 || true
  until [ "$(aws emr describe-cluster --region $REGION --cluster-id $CID --query "Cluster.InstanceGroups[?InstanceGroupType=='CORE'].RunningInstanceCount" --output text)" = "$1" ]; do
    over_budget && { finish; exit 1; }; alive; sleep 20; done
}
step() {  # name workers extra-args...
  local name=$1 n=$2; shift 2
  local args="--deploy-mode,client,--conf,spark.dynamicAllocation.enabled=false,--conf,spark.executor.instances=$((n*2)),--conf,spark.executor.cores=2,--conf,spark.executor.memory=4500m,--conf,spark.driver.memory=6g,s3://$BUCKET/$PREFIX/code/inferflow_spark.py,--input,s3://$BUCKET/$PREFIX/raw,--with-bgp3,--workers,$n,--gbt-iter,$GBT_ITER,--tag,$name"
  for x in "$@"; do args="$args,$x"; done
  echo "Type=Spark,Name=$name,ActionOnFailure=CONTINUE,Args=[$args]"
}

wait_cluster; log "cluster ready"
for N in 1 2 4; do
  [ $N -gt 1 ] && { resize $N; log "$N workers running"; }
  STEPS=()
  for r in $(seq 1 $REPS); do
    STEPS+=("$(step req_w${N}_r$r $N --task,requests,--output,s3://$BUCKET/$PREFIX/out/final/req_w$N,--models,lr+lr_log+gbt_log)")
    STEPS+=("$(step sec_w${N}_r$r $N --task,series,--res,1,--horizon,180,--label-window,60,--output,s3://$BUCKET/$PREFIX/out/final/sec_w$N,--models,lr+lr_log+gbt_log)")
  done
  aws emr add-steps --region $REGION --cluster-id $CID --steps "${STEPS[@]}" --query StepIds --output text
  wait_idle; log "w$N done"
done
finish
