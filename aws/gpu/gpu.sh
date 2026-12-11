#!/usr/bin/env bash
# InferFlow GPU replicas on EC2 (Seoul). Instances are tagged project=inferflow-gpu.
#   [SPOT=1] bash aws/gpu/gpu.sh launch [type] # g6.xlarge default; SPOT=1: persistent spot (stop on interruption); installs vLLM + Qwen3.5-9B (user-data)
#   bash aws/gpu/gpu.sh wait <iid>             # until vLLM answers /health; prints URL
#   bash aws/gpu/gpu.sh bake <iid>             # stop + create AMI "inferflow-qwen35-9b"
#   bash aws/gpu/gpu.sh clone <ami> <n> [type] # n replicas from the AMI, warmed once, left stopped
#   bash aws/gpu/gpu.sh coldstart <iid> [reps] # stop/start cycles: start->running->healthy + vLLM phases
#   bash aws/gpu/gpu.sh ssh <iid> [cmd]
#   bash aws/gpu/gpu.sh cap <iid> [hours]       # OS shutdown after N hours (on-demand: terminates)
#   bash aws/gpu/gpu.sh list | stopall | terminateall
set -euo pipefail
REGION=ap-northeast-2; TAG=inferflow-gpu; KEY=inferflow-gpu; PEM=~/.ssh/inferflow-gpu.pem; SG_NAME=inferflow-gpu
cd "$(dirname "$0")/../.."
A() { aws --region $REGION "$@"; }
log() { echo "$(date +%T) $*" >&2; }
ip_of() { A ec2 describe-instances --instance-ids $1 --query 'Reservations[0].Instances[0].PublicIpAddress' --output text; }
SSH() { local ip; ip=$(ip_of $1); shift; ssh -i $PEM -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 ubuntu@$ip "$@"; }

ensure_net() {
  if ! A ec2 describe-key-pairs --key-names $KEY >/dev/null 2>&1; then
    A ec2 create-key-pair --key-name $KEY --query KeyMaterial --output text > $PEM; chmod 600 $PEM; fi
  SG=$(A ec2 describe-security-groups --filters Name=group-name,Values=$SG_NAME --query 'SecurityGroups[0].GroupId' --output text)
  if [ "$SG" = None ]; then
    SG=$(A ec2 create-security-group --group-name $SG_NAME --description "InferFlow vLLM replicas" --query GroupId --output text); fi
  MYIP=$(curl -s https://checkip.amazonaws.com)/32
  for port in 22 8000 8080; do
    A ec2 authorize-security-group-ingress --group-id $SG --protocol tcp --port $port --cidr $MYIP >/dev/null 2>&1 || true; done
  echo $SG
}
base_ami() {
  A ec2 describe-images --owners amazon --filters "Name=name,Values=Deep Learning Base OSS Nvidia Driver GPU AMI (Ubuntu 24.04)*" \
    Name=state,Values=available --query 'reverse(sort_by(Images,&CreationDate))[0].ImageId' --output text
}
run() {  # ami type userdata-file|- name
  local sg; sg=$(ensure_net)
  local ud=(); [ "$3" != - ] && ud=(--user-data file://$3)
  local mk=(); [ "${SPOT:-0}" = 1 ] && mk=(--instance-market-options 'MarketType=spot,SpotOptions={SpotInstanceType=persistent,InstanceInterruptionBehavior=stop}')
  local sd=(); [ "${SPOT:-0}" = 1 ] || sd=(--instance-initiated-shutdown-behavior terminate)   # on-demand: OS shutdown = terminate
  A ec2 run-instances "${mk[@]}" "${sd[@]}" --image-id $1 --instance-type $2 --key-name $KEY --security-group-ids $sg \
    --block-device-mappings 'DeviceName=/dev/sda1,Ebs={VolumeSize=120,VolumeType=gp3,Iops=6000,Throughput=500}' \
    "${ud[@]}" --tag-specifications "ResourceType=instance,Tags=[{Key=project,Value=$TAG},{Key=Name,Value=$4}]" \
    --query 'Instances[0].InstanceId' --output text
}
spot_settle() {  # a stopped spot instance can only be started once its request leaves marked-for-stop
  while [ "$(A ec2 describe-spot-instance-requests --filters Name=instance-id,Values=$1 --query 'SpotInstanceRequests[0].Status.Code' --output text)" = marked-for-stop ]; do sleep 5; done
}
health() { curl -sf -m 3 http://$(ip_of $1):8000/health >/dev/null 2>&1; }

case "${1:-}" in
launch) iid=$(run $(base_ami) ${2:-g6.xlarge} aws/gpu/setup_replica.sh inferflow-builder); log "launched $iid"; echo $iid ;;
wait)   until health $2; do sleep 10; done; echo "http://$(ip_of $2):8000" ;;
bake)
  A ec2 stop-instances --instance-ids $2 >/dev/null; A ec2 wait instance-stopped --instance-ids $2
  ami=$(A ec2 create-image --instance-id $2 --name "inferflow-qwen35-9b-$(date +%m%d%H%M)" --query ImageId --output text)
  A ec2 wait image-available --image-ids $ami; echo $ami ;;
clone)
  ids=(); for i in $(seq 1 $3); do ids+=($(run $2 ${4:-g6.xlarge} - inferflow-replica-$i)); done
  log "replicas ${ids[*]}: first boot (EBS blocks are lazily restored from the snapshot: slow, measured)"
  t0=$(date +%s)
  for id in "${ids[@]}"; do until health $id; do sleep 5; done; log "$id healthy after $(( $(date +%s) - t0 ))s (fresh from AMI)"; done
  A ec2 stop-instances --instance-ids "${ids[@]}" >/dev/null; A ec2 wait instance-stopped --instance-ids "${ids[@]}"
  echo "${ids[*]}" | tr ' ' ',' ;;
coldstart)   # restart of a stopped replica = what the autoscaler pays on every scale-out
  mkdir -p out/serving; f=out/serving/coldstart_$2.tsv; echo -e "rep\tstart_to_running_s\tstart_to_healthy_s\tboot_log" > $f
  for r in $(seq 1 ${3:-3}); do
    if [ "$(A ec2 describe-instances --instance-ids $2 --query 'Reservations[0].Instances[0].State.Name' --output text)" != stopped ]; then
      A ec2 stop-instances --instance-ids $2 >/dev/null; A ec2 wait instance-stopped --instance-ids $2; fi
    spot_settle $2
    t0=$(date +%s.%N); A ec2 start-instances --instance-ids $2 >/dev/null
    A ec2 wait instance-running --instance-ids $2; t1=$(date +%s.%N)
    until health $2; do sleep 1; done; t2=$(date +%s.%N)
    bl=$(SSH $2 "tail -2 /var/log/inferflow-boot.log; journalctl -u vllm -b --no-pager | grep -iE 'Loading weights took|Model loading took|compil.*took|torch.compile|Graph capturing finished|init engine' | tail -6" | tr '\n' '|')
    echo -e "$r\t$(python -c "print(round($t1-$t0,1))")\t$(python -c "print(round($t2-$t0,1))")\t$bl" | tee -a $f
  done ;;
ssh) iid=$2; shift 2; SSH $iid "$@" ;;
cap) SSH $2 "sudo shutdown -h +$(( ${3:-6} * 60 ))" && log "$2 shuts down in ${3:-6} h" ;;   # hard runtime cap
list) A ec2 describe-instances --filters Name=tag:project,Values=$TAG Name=instance-state-name,Values=pending,running,stopping,stopped \
        --query 'Reservations[].Instances[].[InstanceId,InstanceType,State.Name,PublicIpAddress,Tags[?Key==`Name`]|[0].Value]' --output text ;;
stopall) ids=$(A ec2 describe-instances --filters Name=tag:project,Values=$TAG Name=instance-state-name,Values=running,pending --query 'Reservations[].Instances[].InstanceId' --output text)
         [ -n "$ids" ] && A ec2 stop-instances --instance-ids $ids --query 'StoppingInstances[].InstanceId' --output text || true ;;
terminateall) ids=$(A ec2 describe-instances --filters Name=tag:project,Values=$TAG Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text)
         [ -n "$ids" ] && A ec2 terminate-instances --instance-ids $ids --query 'TerminatingInstances[].InstanceId' --output text || true ;;
*) sed -n 2,10p "$0"; exit 1 ;;
esac
