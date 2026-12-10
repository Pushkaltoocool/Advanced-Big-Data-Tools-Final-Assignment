#!/usr/bin/env bash
# Distributed LSTM on EMR: Spark builds sequences from the S3 series, TorchDistributor runs PyTorch DDP
# ranks as Spark barrier tasks on the core workers (2 executors x 2 cores per m5.xlarge).
# Self-terminating cluster; each step capped with `timeout`.
#   bash aws/run_lstm_ddp.sh 4        # 4 core workers; DDP at 1, 2, 4, 8 processes
set -euo pipefail
N=${1:-4}; REGION=ap-northeast-2; BUCKET=advanced-big-data-pushkal-joden; PREFIX=inferflow
TYPE=m5.xlarge; RELEASE=emr-7.12.0; CORE_BID=${CORE_BID:-0.25}; PROCS=${PROCS:-"1 2 4 8"}
cd "$(dirname "$0")/.."
cat > /tmp/bootstrap_torch.sh <<'B'
#!/bin/bash
sudo python3 -m pip install -q numpy pandas pyarrow
sudo python3 -m pip install -q torch --index-url https://download.pytorch.org/whl/cpu
B
aws s3 cp /tmp/bootstrap_torch.sh s3://$BUCKET/$PREFIX/code/ --region $REGION --only-show-errors
aws s3 cp src/lstm_distributed.py s3://$BUCKET/$PREFIX/code/ --region $REGION --only-show-errors
a="timeout,3600,spark-submit,--deploy-mode,client,--conf,spark.dynamicAllocation.enabled=false,--conf,spark.executor.instances=$((N*2)),--conf,spark.executor.cores=2,--conf,spark.task.cpus=2,--conf,spark.executor.memory=4500m,s3://$BUCKET/$PREFIX/code/lstm_distributed.py,--series,s3://$BUCKET/$PREFIX/out/acc/series_res60,--work,s3://$BUCKET/$PREFIX/out/lstm_seq,--no-local,--out,s3://$BUCKET/$PREFIX/out/lstm_ddp/lstm_ddp_w$N.json,--procs,$(echo $PROCS | tr ' ' ',')"
aws emr create-cluster --region $REGION --name "inferflow-lstm-ddp-w$N" --release-label $RELEASE \
  --applications Name=Spark --log-uri s3://$BUCKET/$PREFIX/emr-logs/ --use-default-roles \
  --bootstrap-actions Path=s3://$BUCKET/$PREFIX/code/bootstrap_torch.sh,Name=torch \
  --ec2-attributes "SubnetId=$(aws ec2 describe-subnets --region $REGION --filters Name=default-for-az,Values=true --query 'Subnets[0].SubnetId' --output text)" \
  --instance-groups "InstanceGroupType=MASTER,InstanceCount=1,InstanceType=$TYPE,Name=primary" \
                    "InstanceGroupType=CORE,InstanceCount=$N,InstanceType=$TYPE,BidPrice=$CORE_BID,Name=core" \
  --steps "Type=CUSTOM_JAR,Name=lstm_ddp_w$N,ActionOnFailure=CONTINUE,Jar=command-runner.jar,Args=[$a]" \
  --auto-terminate --tags project=inferflow --query ClusterId --output text
