# Integrator | Offline checks remain isolated from paid model requests
PYTHON ?= .venv/bin/python
export JSII_RUNTIME_PACKAGE_CACHE = disabled
.PHONY: check-1 doctor synth smoke-astra
check-1: synth
	$(PYTHON) -m pytest -q
synth:
	$(PYTHON) -m infra.app
doctor:
	$(PYTHON) -m festiveops.doctor
smoke-astra:
	$(PYTHON) -m festiveops.adapters.astra.smoke
