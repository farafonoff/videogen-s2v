#!/bin/bash
# Launch the setup instance. Fill in the variables first.
# Needs: the stack deployed (see README), an AMI id for the Deep Learning Base
# OSS Nvidia Driver GPU AMI (Ubuntu 22.04) in your region, and the stack outputs.
set -euo pipefail
REGION=us-east-2
AMI=ami-xxxxxxxx
SUBNET_ID=subnet-xxxxxxxx     # stack output SubnetId
SG_ID=sg-xxxxxxxx             # stack output SgId
VOLUME_ID=vol-xxxxxxxx        # stack output VolumeId
PROFILE=your-ssm-instance-profile   # optional, for SSM access

IID=$(aws ec2 run-instances --region $REGION --image-id $AMI --instance-type t3a.large \
  --subnet-id $SUBNET_ID --security-group-ids $SG_ID \
  --iam-instance-profile Name=$PROFILE \
  --block-device-mappings 'DeviceName=/dev/sda1,Ebs={VolumeSize=100,VolumeType=gp3,Encrypted=true,DeleteOnTermination=true}' \
  --metadata-options HttpTokens=required,HttpEndpoint=enabled \
  --user-data file://"$(dirname "$0")/userdata.sh" \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=videogen}]' \
  --query 'Instances[0].InstanceId' --output text)
aws ec2 wait instance-running --region $REGION --instance-ids "$IID"
aws ec2 attach-volume --region $REGION --volume-id $VOLUME_ID --instance-id "$IID" --device /dev/sdf
echo "$IID"
# The Tailscale login URL is printed to the console log:
#   aws ec2 get-console-output --region $REGION --instance-id $IID --latest --query Output --output text | grep -o 'https://login.tailscale.com/a/[A-Za-z0-9]*'
