"""Phase 3 | Mumbai CloudFormation execution permissions for the sale template only."""


def execution_statements():
    """Build stack-role grants for the synthesized resource types and CDK assets."""
    def _sub(value):
        return {"Fn::Sub": value}

    def _regional(service, actions, resources="*", **conditions):
        condition = {"StringEquals": {"aws:RequestedRegion": "ap-south-1"}, **conditions}
        if resources != "*":
            resources = [_sub(f"arn:aws:{service}:ap-south-1:${{AWS::AccountId}}:{path}")
                         for path in resources.split()]
        return dict(Effect="Allow", Action=[f"{service}:{a}" for a in actions.split()],
                    Resource=resources, Condition=condition)

    role = _sub("arn:aws:iam::${AWS::AccountId}:role/FestiveOps-Sale-*")
    boundary = _sub("arn:aws:iam::${AWS::AccountId}:policy/FestiveOpsTaskBoundary-ap-south-1")
    assets = "arn:aws:s3:::cdk-hnb659fds-assets-${AWS::AccountId}-ap-south-1"
    return [
        dict(Effect="Allow", Action=["iam:CreateRole"], Resource=role,
             Condition={"ArnEquals": {"iam:PermissionsBoundary": boundary}}),
        dict(Effect="Allow", Action=["iam:GetRole", "iam:ListAttachedRolePolicies", "iam:ListRolePolicies",
             "iam:TagRole", "iam:UntagRole", "iam:GetRolePolicy", "iam:PutRolePolicy",
             "iam:DeleteRolePolicy", "iam:DeleteRole"], Resource=role),
        dict(Effect="Allow", Action=["iam:PassRole"], Resource=role,
             Condition={"StringEquals": {"iam:PassedToService": "ecs-tasks.amazonaws.com"}}),
        *[dict(Effect="Allow", Action=["iam:CreateServiceLinkedRole"],
               Resource=_sub(f"arn:aws:iam::${{AWS::AccountId}}:role/aws-service-role/{service}.amazonaws.com/AWSServiceRoleFor{name}"),
               Condition={"StringEquals": {"iam:AWSServiceName": f"{service}.amazonaws.com"}})
          for service, name in (("ecs", "ECS"), ("elasticloadbalancing", "ElasticLoadBalancing"))],
        dict(Effect="Allow", Action=["s3:GetObject", "s3:GetObjectVersion"], Resource=_sub(assets + "/*")),
        _regional("ssm", "GetParameter GetParameters", "parameter/cdk-bootstrap/hnb659fds/version"),
        _regional("ec2", "DescribeVpcs DescribeVpcAttribute DescribeSubnets DescribeRouteTables "
                  "DescribeInternetGateways DescribeNetworkAcls DescribeNetworkInterfaces DescribeSecurityGroups "
                  "DescribeSecurityGroupRules DescribeAvailabilityZones DescribeVpcEncryptionControls "
                  "GetSecurityGroupsForVpc ValidateSecurityGroupQuotasForInterface"),
        _regional("ec2", "CreateVpc CreateInternetGateway CreateSubnet CreateRouteTable CreateSecurityGroup "
                  "CreateTags", "vpc/* internet-gateway/* subnet/* route-table/* security-group/* security-group-rule/*"),
        _regional("ec2", "ModifyVpcAttribute ModifySubnetAttribute DeleteTags DeleteVpc DeleteSubnet "
                  "DeleteRouteTable DeleteInternetGateway DeleteSecurityGroup AttachInternetGateway "
                  "DetachInternetGateway AssociateRouteTable DisassociateRouteTable CreateRoute DeleteRoute "
                  "ReplaceRoute AuthorizeSecurityGroupIngress AuthorizeSecurityGroupEgress "
                  "RevokeSecurityGroupIngress RevokeSecurityGroupEgress",
                  "vpc/* subnet/* internet-gateway/* route-table/* security-group/*",
                  StringLike={"ec2:ResourceTag/aws:cloudformation:stack-name": "FestiveOps-Sale"}),
        _regional("ecs", "RegisterTaskDefinition DescribeTaskDefinition ListTaskDefinitions ListClusters "
                  "ListServices DescribeClusters DescribeServices ListServiceDeployments DescribeServiceDeployments"),
        # ECS evaluates deregistration against "*" even for a single revision.
        _regional("ecs", "DeregisterTaskDefinition"),
        _regional("ecs", "CreateCluster DeleteCluster UpdateCluster UpdateClusterSettings CreateService "
                  "UpdateService DeleteService TagResource UntagResource ListTagsForResource",
                  "cluster/FestiveOps-Sale-* service/FestiveOps-Sale-*/* task-definition/FestiveOpsSale*:*"),
        _regional("elasticloadbalancing", "DescribeListeners DescribeListenerAttributes DescribeLoadBalancerAttributes "
                  "DescribeLoadBalancers DescribeTags DescribeTargetGroups DescribeTargetGroupAttributes "
                  "DescribeTargetHealth DescribeCapacityReservation"),
        _regional("elasticloadbalancing", "CreateLoadBalancer CreateTargetGroup CreateListener AddTags RemoveTags "
                  "ModifyLoadBalancerAttributes ModifyTargetGroupAttributes ModifyListener ModifyListenerAttributes "
                  "DeleteListener DeleteTargetGroup DeleteLoadBalancer",
                  "loadbalancer/app/* targetgroup/* listener/app/*"),
        _regional("servicediscovery", "CreateHttpNamespace GetNamespace GetOperation ListNamespaces "
                  "ListTagsForResource TagResource UntagResource DeleteNamespace"),
        _regional("dynamodb", "CreateTable DeleteTable DescribeTable DescribeContinuousBackups DescribeTimeToLive "
                  "DescribeContributorInsights DescribeKinesisStreamingDestination GetResourcePolicy "
                  "TagResource UntagResource ListTagsOfResource", "table/FestiveOps-Sale-*"),
        _regional("logs", "DescribeLogGroups"),
        _regional("logs", "CreateLogGroup DeleteLogGroup PutRetentionPolicy TagResource UntagResource "
                  "ListTagsForResource", "log-group:FestiveOps-Sale-*"),
        _regional("cloudwatch", "DescribeAlarms"),
        _regional("cloudwatch", "PutMetricAlarm DeleteAlarms ListTagsForResource TagResource UntagResource",
                  "alarm:FestiveOps-Sale-*"),
    ]
