<!-- Winter Hacks | Phase 3 sale lab and live remediation | Submission draft -->
# FestiveOps

## What does your project do?

A checkout can be fast because every order fails immediately. In one of our AWS payment outage tests, p95 response time was just 9.3 milliseconds and all 1,200 purchases failed. For an online store during a holiday sale, the question that matters is whether customers can actually buy their gifts.

FestiveOps helps e-commerce operators, developers and on-call engineers investigate checkout incidents and test recovery safely. It checks completed orders, failures, latency, CPU, payment health and an independent test purchase. That helps distinguish an overloaded checkout from a slow or unavailable payment service.

When an alarm fires, the worker collects evidence and asks Qwen through Groq for a proposed action with a short explanation. Code checks the evidence, service version and permitted limits before a separate actuator can apply the change. Checkout can scale one replica at a time, up to three. Switching payment traffic to a standby requires human approval. Recovery requires three consecutive healthy minutes.

We tested automatic scaling in an isolated AWS shop with 155 simulated customers. The system scaled checkout from one replica to two and then three. All 27,900 purchases in the final three full minutes succeeded. Across the entire measured run, 3,321 of 157,070 attempts failed. A task needed replacement, and overlapping alarms left some incidents unfinished despite service recovery. These findings give us concrete targets for improving startup reliability and incident tracking.

To try it without cloud credentials, download the [repository](https://github.com/TLEtoAC/FestiveOps) and open [the simulator](../demo/simulator.html). Adjust traffic, payment delay and errors, compare response modes, or approve a simulated failover. The simulator uses local rules. The [replay viewer](../demo/index.html) shows recorded AWS trials, and the [live run report](branches/aws-remediation-20261220.md) documents automatic scaling.

## How did you use AWS in your project?

**AWS open source.** We defined infrastructure in Python with the AWS Cloud Development Kit (AWS CDK). We used the Strands Agents SDK to connect the incident investigator to Qwen through Groq, Boto3 and Botocore to collect metrics and sign operator requests, and the AWS SDK for Java 2.x to read payment routing and store synthetic orders in DynamoDB.

**AWS services.** AWS CloudFormation provisioned an isolated lab in Mumbai. Amazon ECR stored container images. Amazon ECS on AWS Fargate ran the Spring Boot checkout and payment services and a Locust traffic generator behind an internal Application Load Balancer. Amazon CloudWatch collected telemetry and raised alarms. Amazon EventBridge routed alarm changes to Amazon SQS. A scheduled AWS Lambda worker processed them and stored incident history in Amazon DynamoDB. A separate Lambda actuator checked each proposed change and recorded execution receipts. Amazon API Gateway exposed IAM-authenticated incident and approval endpoints. AWS Secrets Manager held the Groq configuration. AWS IAM separated deployment, investigation and execution permissions. AWS Budgets and an EventBridge Scheduler expiry timer helped control lab costs.

## Team leader’s contributions

**Sagar Santhosh** led project planning, designed the incident response loop and built the AWS CDK infrastructure, synthetic shop and load tests. He implemented the initial incident intake, telemetry analysis and policy previews, configured model providers, and ran the live AWS experiments. He also built the interactive simulator and replay demo, documented the measured results and verified cleanup of the disposable stacks.

## Second team member’s contributions

**Vaidehi** built the restart-safe state store, operator API, approval and stop controls, AWS telemetry observer and Strands decision provider. She implemented the isolated actuator with safeguards against duplicate and stale actions, connected the worker to SQS and DynamoDB, and added recovery verification, payment routing, integration tests and the implementation guide.

## Supporting material

[Demo video](../demo/FestiveOps-demo.mp4) · [Trial measurements](branches/trial-results.csv) · [Implementation guide](guide/README.md) · [Local verification](local-acceptance.md)

Development tools included OpenAI Codex and T3 Code. Core dependencies include [AWS CDK](https://github.com/aws/aws-cdk), [Boto3](https://github.com/boto/boto3), [Spring Boot](https://github.com/spring-projects/spring-boot), [Strands Agents](https://github.com/strands-agents/sdk-python), [Locust](https://github.com/locustio/locust) and [Pydantic](https://github.com/pydantic/pydantic).

The [event page](https://www.wemakedevs.org/aws/winter) and [rules](https://www.wemakedevs.org/aws/winter/rules) provide submission details.
