# Integrator | Offline checks remain isolated from paid model requests
PYTHON ?= .venv/bin/python
export JSII_RUNTIME_PACKAGE_CACHE = disabled
.PHONY: check-1 doctor synth smoke-astra smoke-llm
check-1: synth
	$(PYTHON) -m pytest -q
synth:
	$(PYTHON) -m infra.app
doctor:
	$(PYTHON) -m festiveops.doctor
smoke-llm:
	$(PYTHON) -m festiveops.adapters.llm.smoke
smoke-astra:
	LLM_PROVIDER=openai LLM_MODEL="$${ASTRA_MODEL:-gpt-6.3-astra}" $(PYTHON) -m festiveops.adapters.llm.smoke

.PHONY: check-2 replay
check-2: check-1
	$(PYTHON) -m festiveops.bootstrap parcel-backlog
	$(PYTHON) -m festiveops.bootstrap parcel-frozen
export CASE
replay:
	$(PYTHON) -m festiveops.bootstrap "$$CASE"

.PHONY: check-3 synth-sale lab-up baseline inject demo-reset lab-down
synth-sale:
	$(PYTHON) -m infra.sale
check-3: check-2 synth-sale
	mvn -B -ntp -f lab/shop/pom.xml "-Dmaven.repo.local=$(CURDIR)/.m2-cache" package
lab-up baseline inject demo-reset lab-down:
	$(PYTHON) -m infra.operator $@

.PHONY: aws-preflight
aws-preflight:
	$(PYTHON) -m infra.preflight

.PHONY: sale-report
sale-report:
	@for file in docs/branches/faults-*.json; do $(PYTHON) -m festiveops.adapters.sale_report "$$file" || exit 1; done

.PHONY: check-4 incident-replay timeline
check-4: check-3 incident-replay
incident-replay:
	$(PYTHON) -m festiveops.intake replay docs/branches/faults-*.json
timeline:
	$(PYTHON) -m festiveops.intake timeline

.PHONY: sale-preview
sale-preview:
	$(PYTHON) -m festiveops.adapters.sale_policy docs/branches/faults-20261220.json 03:52
