"""Lab | Synthesize an opt-in sale stack with isolated synthetic traffic."""

import hashlib
import os
import tomllib
from pathlib import Path

from aws_cdk import App, CfnOutput, Duration, Environment, RemovalPolicy, Stack, Tags
from aws_cdk import aws_cloudwatch as cw
from aws_cdk import aws_dynamodb as db
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecr_assets as assets
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_elasticloadbalancingv2 as elb
from aws_cdk import aws_iam as iam
from aws_cdk import aws_logs as logs
from aws_cdk import aws_servicediscovery as discovery
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

ROOT = Path(__file__).resolve().parents[1]


class Lab(BaseModel):
    """Validate operator-owned topology, integer metric units and traffic caps."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    stack: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9-]{1,40}$")
    port: int = Field(ge=1024, le=65535)
    task_cpu: PositiveInt
    task_memory_mib: PositiveInt
    checkout_work: PositiveInt
    payment_timeout_ms: PositiveInt
    slow_payment_ms: PositiveInt
    baseline_users: int = Field(ge=1, le=100)
    surge_users: int = Field(ge=1, le=200)
    spawn_rate: int = Field(ge=1, le=50)
    run_seconds: int = Field(ge=180, le=1200)
    window_seconds: int = Field(ge=60, multiple_of=60)
    p95_ms_max: PositiveInt
    cpu_percent_max: int = Field(ge=1, le=100)
    failed_requests_max: int = Field(ge=0)


def digest(config: Lab) -> str:
    """Identify the exact deployed traffic and capacity profile without any secrets."""
    return hashlib.sha256(config.model_dump_json().encode()).hexdigest()


def settings() -> Lab:
    """Load the repository lab profile and reject contradictory calibration settings."""
    config = Lab.model_validate(tomllib.loads((ROOT / "environments/sale-lab/lab.toml").read_text()))
    if (config.baseline_users >= config.surge_users
            or not config.p95_ms_max < config.slow_payment_ms < config.payment_timeout_ms):
        raise ValueError("invalid traffic or payment timing")
    return config


def synthesize(config: Lab, outdir: Path, owner: str, expires: str,
               environment: Environment | None = None) -> None:
    """Write templates and image build contexts only. Use a private output directory."""
    app = App(outdir=str(outdir), auto_synth=False)
    stack = Stack(app, config.stack, env=environment)
    for key, value in {"Owner": owner, "Expires": expires, "Purpose": "synthetic-sale-lab"}.items():
        Tags.of(stack).add(key, value)
    vpc = ec2.Vpc(stack, "Network", max_azs=2, nat_gateways=0,
                  subnet_configuration=[ec2.SubnetConfiguration(name="Tasks", subnet_type=ec2.SubnetType.PUBLIC)])
    public = ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC)
    cluster = ecs.Cluster(stack, "Cluster", vpc=vpc)
    namespace = discovery.HttpNamespace(stack, "Discovery", name=config.stack.lower())
    security = {name: ec2.SecurityGroup(stack, name+"SG", vpc=vpc, allow_all_outbound=False)
                for name in ("Driver", "Balancer", "Checkout", "Payment")}
    for name in ("Driver", "Checkout", "Payment"):
        security[name].add_egress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(443), "AWS APIs and image pulls")
    security["Driver"].connections.allow_to(security["Balancer"], ec2.Port.tcp(80))
    security["Balancer"].connections.allow_to(security["Checkout"], ec2.Port.tcp(config.port))
    security["Checkout"].connections.allow_to(security["Payment"], ec2.Port.tcp(config.port))
    table = db.Table(stack, "SyntheticOrders", billing_mode=db.BillingMode.PAY_PER_REQUEST,
                     partition_key=db.Attribute(name="orderId", type=db.AttributeType.STRING),
                     removal_policy=RemovalPolicy.DESTROY)
    group = logs.LogGroup(stack, "Logs", retention=logs.RetentionDays.THREE_DAYS,
                          removal_policy=RemovalPolicy.DESTROY)
    images = {name: ecs.ContainerImage.from_asset(str(ROOT / "lab" / name),
              platform=assets.Platform.LINUX_AMD64, exclude=["target", "__pycache__", ".env*"])
              for name in ("shop", "load")}
    metric_namespace = f"FestiveOps/{config.stack}"

    def _task(name, env, driver=False):
        definition = ecs.FargateTaskDefinition(stack, name+"Task", cpu=config.task_cpu,
            memory_limit_mib=config.task_memory_mib, runtime_platform=ecs.RuntimePlatform(
                cpu_architecture=ecs.CpuArchitecture.X86_64, operating_system_family=ecs.OperatingSystemFamily.LINUX))
        container = definition.add_container(name, image=images["load" if driver else "shop"],
            environment={key: str(value) for key, value in env.items()},
            logging=ecs.LogDrivers.aws_logs(stream_prefix=name, log_group=group))
        if not driver:
            container.add_port_mappings(ecs.PortMapping(name="http", container_port=config.port))
        return definition

    def _service(name, definition, checkout=False):
        endpoints = [] if checkout else [ecs.ServiceConnectService(
            port_mapping_name="http", dns_name=name.lower(), discovery_name=name.lower(), port=config.port)]
        return ecs.FargateService(stack, name, cluster=cluster, task_definition=definition,
            desired_count=1, assign_public_ip=True, vpc_subnets=public,
            security_groups=[security["Checkout" if checkout else "Payment"]],
            circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True),
            service_connect_configuration=ecs.ServiceConnectProps(
                namespace=namespace.namespace_arn, services=endpoints))

    def _payment(name, delay):
        return _task(name, dict(APP_ROLE="payment", SERVER_PORT=config.port, PAYMENT_DELAY_MS=delay))

    primary_task = _payment("Primary", 0)
    # Faults select a separate registered revision. They never enter the model context.
    slow_task = _payment("Alternate", config.slow_payment_ms)
    primary = _service("Primary", primary_task)
    standby = _service("Standby", _payment("Standby", 0))
    checkout_task = _task("Checkout", dict(APP_ROLE="checkout", SERVER_PORT=config.port,
        PAYMENT_URL=f"http://primary:{config.port}", ORDERS_TABLE=table.table_name,
        PAYMENT_TIMEOUT_MS=config.payment_timeout_ms, CHECKOUT_WORK=config.checkout_work))
    checkout_task.add_to_task_role_policy(iam.PolicyStatement(
        actions=["dynamodb:GetItem", "dynamodb:PutItem"], resources=[table.table_arn]))
    checkout = _service("Checkout", checkout_task, True)
    checkout.node.add_dependency(primary, standby)
    alb = elb.ApplicationLoadBalancer(stack, "Internal", vpc=vpc, internet_facing=False,
        vpc_subnets=public, security_group=security["Balancer"])
    listener = alb.add_listener("HTTP", port=80, open=False)
    targets = listener.add_targets("CheckoutTargets", port=config.port, protocol=elb.ApplicationProtocol.HTTP,
        targets=[checkout], health_check=elb.HealthCheck(path="/health"),
        deregistration_delay=Duration.seconds(30))
    driver = _task("Driver", dict(CHECKOUT_URL="http://"+alb.load_balancer_dns_name,
        METRIC_NAMESPACE=metric_namespace, LAB_ID=config.stack, USERS=config.baseline_users,
        SPAWN_RATE=config.spawn_rate, RUN_SECONDS=config.run_seconds), True)
    driver.add_to_task_role_policy(iam.PolicyStatement(actions=["cloudwatch:PutMetricData"],
        resources=["*"], conditions={"StringEquals": {"cloudwatch:namespace": metric_namespace}}))
    period = Duration.seconds(config.window_seconds)
    metrics = {
        "Latency": (alb.metrics.target_response_time(statistic="p95", period=period), config.p95_ms_max / 1000),
        "CPU": (checkout.metric_cpu_utilization(period=period), config.cpu_percent_max),
        "Errors": (cw.Metric(namespace=metric_namespace, metric_name="Failed", statistic="Sum",
                   dimensions_map={"LabId": config.stack}, period=period), config.failed_requests_max)}
    for name, (metric, threshold) in metrics.items():
        alarm = cw.Alarm(stack, name+"Alarm", metric=metric, threshold=threshold, evaluation_periods=1,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.MISSING)
        CfnOutput(stack, name+"AlarmName", value=alarm.alarm_name)
    outputs = dict(ProfileDigest=digest(config), ClusterName=cluster.cluster_name, PrimaryService=primary.service_name,
        StandbyService=standby.service_name, CheckoutService=checkout.service_name,
        NormalTask=primary_task.task_definition_arn, SlowTask=slow_task.task_definition_arn,
        DriverTaskArn=driver.task_definition_arn, DriverGroup=security["Driver"].security_group_id,
        Subnets=",".join(s.subnet_id for s in vpc.public_subnets), Targets=targets.target_group_arn,
        MetricNamespace=metric_namespace, LogGroupName=group.log_group_name)
    for name, value in outputs.items():
        CfnOutput(stack, name, value=value)
    app.synth()


if __name__ == "__main__":
    synthesize(settings(), Path("cdk.sale.out"), os.getenv("LAB_OWNER", "offline"),
               os.getenv("LAB_EXPIRES", "undeployed"))
