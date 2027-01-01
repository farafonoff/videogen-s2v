#!/bin/bash
# Change the instance size in place: switch-type.sh <instance-id> <type> [region]
# The root disk stays, so Tailscale identity, services and /data come back unchanged.
set -euo pipefail
IID=$1; TYPE=$2; REGION=${3:-us-east-2}
aws ec2 stop-instances --region "$REGION" --instance-ids "$IID" >/dev/null
aws ec2 wait instance-stopped --region "$REGION" --instance-ids "$IID"
aws ec2 modify-instance-attribute --region "$REGION" --instance-id "$IID" --instance-type "{\"Value\":\"$TYPE\"}"
# g6e capacity is patchy: retry the start.
for i in $(seq 1 10); do
  aws ec2 start-instances --region "$REGION" --instance-ids "$IID" >/dev/null 2>&1 && break
  echo "no capacity, retry $i"; sleep 30
done
aws ec2 wait instance-running --region "$REGION" --instance-ids "$IID"
echo "running as $TYPE"
