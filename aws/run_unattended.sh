#!/usr/bin/env bash
# One fixed-size cluster that needs no laptop: steps are submitted at launch, each step is capped
# with `timeout`, and the cluster terminates itself when the last step ends (--auto-terminate).
# Cost is bounded by (start-up + sum of caps) x cluster price, whatever happens to the login.
#   bash aws/run_unattended.sh 4                  # request + per-second runs on 4 workers
set -euo pipefail
N=${1:-4}; REGION=ap-northeast-2; BUCKET=advanced-big-data-pushkal-joden; PREFIX=inferflow
TYPE=m5.xlarge; RELEASE=emr-7.12.0; GBT_ITER=${GBT_ITER:-60}
CORE_BID=${CORE_BID:-ondemand}   # e.g. CORE_BID=0.25 for spot core workers (on-demand quota fits <=3 workers)
REQ_CAP=${REQ_CAP:-5400}; SEC_CAP=${SEC_CAP:-2400}     # seconds per step
TASKS=${TASKS:-"req sec"}                               # e.g. TASKS=req to rerun only the per-request step
REP=${REP:-1}                                           # repeat number: r2, r3 write to req_w<N>_r<REP>/
cd "$(dirname "$0")/.."
# spot reclaims killed w3/w6 in ap-northeast-2b (placement score 1/10); 2a scores 3
AZ=${AZ:-ap-northeast-2a}
SUBNET=$(aws ec2 describe-subnets --region $REGION --filters Name=default-for-az,Values=true Name=availability-zone,Values=$AZ --query 'Subnets[0].SubnetId' --output text)
aws s3 cp src/inferflow_spark.py s3://$BUCKET/$PREFIX/code/ --region $REGION --only-show-errors
aws s3 cp aws/bootstrap.sh s3://$BUCKET/$PREFIX/code/ --region $REGION --only-show-errors

step() {  # name cap extra-args...
  local name=$1 cap=$2; shift 2
  local a="timeout,$cap,spark-submit,--deploy-mode,client,--conf,spark.dynamicAllocation.enabled=false,--conf,spark.executor.instances=$((N*2)),--conf,spark.executor.cores=2,--conf,spark.executor.memory=4500m,--conf,spark.driver.memory=6g,s3://$BUCKET/$PREFIX/code/inferflow_spark.py,--input,s3://$BUCKET/$PREFIX/raw,--with-bgp3,--workers,$N,--gbt-iter,$GBT_ITER,--tag,$name"
  for x in "$@"; do a="$a,$x"; done
  echo "Type=CUSTOM_JAR,Name=$name,ActionOnFailure=CONTINUE,Jar=command-runner.jar,Args=[$a]"
}

STEPS=()
[[ " $TASKS " == *" req "* ]] && STEPS+=("$(step req_w${N}_r$REP $REQ_CAP --task,requests,--output,s3://$BUCKET/$PREFIX/out/final/req_w$N$([ $REP = 1 ] || echo _r$REP),--models,lr+lr_log+gbt_log)")
[[ " $TASKS " == *" sec "* ]] && STEPS+=("$(step sec_w${N}_r$REP $SEC_CAP --task,series,--res,1,--horizon,180,--label-window,60,--output,s3://$BUCKET/$PREFIX/out/final/sec_w$N$([ $REP = 1 ] || echo _r$REP),--models,lr+lr_log+gbt_log)")

aws emr create-cluster --region $REGION --name "inferflow-final-w$N$([ $REP = 1 ] || echo -r$REP)" --release-label $RELEASE \
  --applications Name=Spark --log-uri s3://$BUCKET/$PREFIX/emr-logs/ --use-default-roles \
  --bootstrap-actions Path=s3://$BUCKET/$PREFIX/code/bootstrap.sh,Name=numpy \
  --ec2-attributes "SubnetId=$SUBNET" \
  --instance-groups "InstanceGroupType=MASTER,InstanceCount=1,InstanceType=$TYPE,Name=primary" \
                    "InstanceGroupType=CORE,InstanceCount=$N,InstanceType=$TYPE$([ "$CORE_BID" = ondemand ] || echo ",BidPrice=$CORE_BID"),Name=core" \
  --steps "${STEPS[@]}" \
  --auto-terminate --tags project=inferflow --query ClusterId --output text
