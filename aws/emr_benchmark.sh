#!/usr/bin/env bash
# InferFlow EMR strong-scaling benchmark: same data, same code, 1 -> 2 -> 4 core workers.
# Usage:  bash aws/emr_benchmark.sh launch      # create cluster (1 core worker)
#         bash aws/emr_benchmark.sh run <N> <cluster-id>   # resize to N workers and run 3 repeats
#         bash aws/emr_benchmark.sh terminate <cluster-id>
set -euo pipefail
REGION=ap-northeast-2
BUCKET=advanced-big-data-pushkal-joden
PREFIX=inferflow
TYPE=m5.xlarge          # 4 vCPU / 16 GiB, same type for primary and workers
RELEASE=emr-7.12.0      # Spark 3.5.x
CORE_BID=${CORE_BID:-0.25}   # spot bid for core workers; CORE_BID=ondemand for on-demand

case "$1" in
launch)
  aws s3 cp aws/bootstrap.sh s3://$BUCKET/$PREFIX/code/ --region $REGION
  aws s3 cp src/inferflow_spark.py s3://$BUCKET/$PREFIX/code/ --region $REGION
  aws emr create-cluster --region $REGION --name "inferflow-scaling" --release-label $RELEASE \
    --applications Name=Spark \
    --log-uri s3://$BUCKET/$PREFIX/emr-logs/ \
    --use-default-roles \
    --bootstrap-actions Path=s3://$BUCKET/$PREFIX/code/bootstrap.sh,Name=numpy \
    --ec2-attributes "SubnetId=$(aws ec2 describe-subnets --region $REGION --filters Name=default-for-az,Values=true --query 'Subnets[0].SubnetId' --output text)" \
    --instance-groups \
      "InstanceGroupType=MASTER,InstanceCount=1,InstanceType=$TYPE,Name=primary" \
      "InstanceGroupType=CORE,InstanceCount=1,InstanceType=$TYPE$([ "$CORE_BID" = ondemand ] || echo ",BidPrice=$CORE_BID"),Name=core" \
    --auto-termination-policy IdleTimeout=2400 \
    --tags project=inferflow --query ClusterId --output text
  ;;
run)
  N=$2; CID=$3
  IG=$(aws emr describe-cluster --region $REGION --cluster-id $CID --query "Cluster.InstanceGroups[?InstanceGroupType=='CORE'].Id" --output text)
  aws emr modify-instance-groups --region $REGION --cluster-id $CID --instance-groups InstanceGroupId=$IG,InstanceCount=$N || true
  echo "waiting for $N running core nodes..."
  until [ "$(aws emr describe-cluster --region $REGION --cluster-id $CID --query "Cluster.InstanceGroups[?InstanceGroupType=='CORE'].RunningInstanceCount" --output text)" = "$N" ]; do sleep 20; done
  STEPS=""
  for rep in ${REPS:-1 2 3}; do
    STEPS="$STEPS Type=Spark,Name=w${N}_r${rep},ActionOnFailure=CONTINUE,Args=[--deploy-mode,client,--conf,spark.dynamicAllocation.enabled=false,--conf,spark.executor.instances=$((N*2)),--conf,spark.executor.cores=2,--conf,spark.executor.memory=4500m,s3://$BUCKET/$PREFIX/code/inferflow_spark.py,--input,s3://$BUCKET/$PREFIX/raw,--output,s3://$BUCKET/$PREFIX/out/w${N},--tag,w${N}_r${rep},--workers,$N,--models,lr+rf+gbt+gbt_req]"
  done
  aws emr add-steps --region $REGION --cluster-id $CID --steps $STEPS --query StepIds --output text
  ;;
terminate)
  aws emr terminate-clusters --region $REGION --cluster-ids $2
  ;;
esac
