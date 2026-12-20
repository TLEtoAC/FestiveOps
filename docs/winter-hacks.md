<!-- Winter Hacks | Phase 3 | Submission draft -->
# FestiveOps · Can customers still buy their gifts?

## Submission write-up

A gift seller has one hour left before the Christmas shipping cutoff. Checkout looks fast. But is anyone actually buying? In one of our AWS experiments, the worst full-minute p95 was just 9.3 ms and **all 1,200 checkouts failed**. A fast error can hide a broken shop.

FestiveOps puts successful orders, failures, response times, CPU and an independent test purchase on the same timeline. It uses rules to suggest where to look first. A person decides how to respond. After a reset, FestiveOps checks three consecutive minutes of fresh measurements before reporting recovery.

We built a synthetic shop in Mumbai using AWS CDK and CloudFormation. A Locust task on ECS Fargate sends purchases through an internal Application Load Balancer. Checkout calls a payment service and records orders in DynamoDB. CloudWatch captures metrics and alarm transitions. We stopped payments, added a delay and increased demand in separate experiments. No real customers or payment details were involved.

[Open the local demo](../demo/index.html) after downloading the repo. It replays measured data and requires no AWS credentials. Select **Payment outage** and compare failed orders with latency. Then switch to **Slow payment**. In that trial, all 795 measured purchases succeeded but p95 exceeded 1.5 seconds. The seller has a different problem and needs a different response.

## Evidence and limits

- [Live run notes](branches/phase-3.md), [AWS service snapshot](branches/deployment-20261220.json) and [first CloudWatch export](branches/faults-20261219.json).
- The report uses measured signals without trial labels. The viewer adds the operator's labels for comparison. These are diagnostic hypotheses. The operator reset services and returned traffic to baseline manually.
- The charts compare full UTC minutes. The gap between a fault and the recovery run is omitted from the plot. This does not demonstrate recovery under sustained high load or an autonomous repair.
- The local parcel simulator is a separate experiment. The sale replay does not call a language model.

## Credits and submission notes

AI coding tools used during development include OpenAI Codex and T3 Code. Check the team's full tool list before submission. Core dependencies include [AWS CDK](https://github.com/aws/aws-cdk), [Boto3](https://github.com/boto/boto3), [Spring Boot](https://github.com/spring-projects/spring-boot) and [Strands Agents](https://github.com/strands-agents/sdk-python) under Apache-2.0, plus [Locust](https://github.com/locustio/locust) and [Pydantic](https://github.com/pydantic/pydantic) under MIT. Versions are pinned in the repository's build and dependency files.

The [official event page](https://www.wemakedevs.org/aws/winter) and [rules](https://www.wemakedevs.org/aws/winter/rules) require a public repository, a short write-up, and a public or unlisted YouTube demo under three minutes. Verify both links signed out before submitting.

## Higher demand and safe decisions

At 200 synthetic users, one trial reached 95.3% checkout CPU and a 1.398 s peak p95. The next trial at the same setting stayed healthy. Across the two recovery runs, all 2,400 measured purchases completed. The dry run suggests reviewing an increase from one checkout replica to two for the overloaded minute. We did not scale the live service. The [second export](branches/faults-20261220.json) lets reviewers reproduce both outcomes.
