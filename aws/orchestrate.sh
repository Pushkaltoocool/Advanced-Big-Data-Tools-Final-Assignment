#!/usr/bin/env bash
# Runs the remaining scaling sequence on an existing cluster, then downloads results and terminates.
#   bash aws/orchestrate.sh <cluster-id>
set -uo pipefail
CID=$1; REGION=ap-northeast-2; BUCKET=advanced-big-data-pushkal-joden; PREFIX=inferflow
cd "$(dirname "$0")/.."

wait_idle() {   # until no PENDING/RUNNING steps
  while [ -n "$(aws emr list-steps --region $REGION --cluster-id $CID --step-states PENDING RUNNING --query 'Steps[].Id' --output text)" ]; do sleep 30; done
}
log() { echo "$(date +%T) $*"; }

wait_idle; log "w1 done"
bash aws/emr_benchmark.sh run 2 $CID; log "w2 submitted"
wait_idle; log "w2 done"
bash aws/emr_benchmark.sh run 4 $CID; log "w4 submitted"
# accuracy run: every model variant, predictions saved for the simulator and figures
aws emr add-steps --region $REGION --cluster-id $CID --steps "Type=Spark,Name=acc_w4,ActionOnFailure=CONTINUE,Args=[--deploy-mode,client,--conf,spark.dynamicAllocation.enabled=false,--conf,spark.executor.instances=8,--conf,spark.executor.cores=2,--conf,spark.executor.memory=4500m,s3://$BUCKET/$PREFIX/code/inferflow_spark.py,--input,s3://$BUCKET/$PREFIX/raw,--output,s3://$BUCKET/$PREFIX/out/acc,--tag,acc_w4,--workers,4,--save-preds]" --query StepIds --output text
wait_idle; log "w4 + acc done"
aws emr list-steps --region $REGION --cluster-id $CID --query 'Steps[].[Name,Status.State,Status.Timeline.StartDateTime,Status.Timeline.EndDateTime]' --output text > out/emr_steps.tsv
aws s3 sync s3://$BUCKET/$PREFIX/out/ out/emr/ --region $REGION --exclude "*features_res60*" --exclude "*series_res60*" --only-show-errors
bash aws/emr_benchmark.sh terminate $CID; log "terminated"
