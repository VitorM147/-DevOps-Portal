"""
Orchestrator — coordenação de operações entre microservices.

Implements:
  - State machine for request lifecycle
  - Sequential operation execution with partial failure handling
  - Timeout controls per operation type
  - Rollback support for failed requests
"""
