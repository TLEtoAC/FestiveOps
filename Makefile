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
