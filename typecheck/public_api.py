from typing import TYPE_CHECKING

from docmesh_py_core import (
    HealthCheckResult,
    PostgresConfig,
    ProvisioningResult,
    ServiceClientProtocol,
    ServiceConfigs,
    ServiceHealthStatus,
)

if TYPE_CHECKING:
    def check_public_types(
        configs: ServiceConfigs,
        provisioning: ProvisioningResult,
        health: HealthCheckResult,
        status: ServiceHealthStatus,
        client: ServiceClientProtocol,
    ) -> None:
        postgres: PostgresConfig = configs.require_postgres()
        _ = (postgres, provisioning, health, status, client)
