# Service Health service map

Maps the `ImpactedService` names used in Azure Service Health events to the Azure Resource Manager resource types that are exposed when that service has an issue. Used by Step 3 of the `azure_service_health_triage` skill.

## Lookup rules

1. Trim the service name and compare case-insensitively. Some names come with trailing spaces.
2. Names with a sub-service use ` \ ` (for example `ExpressRoute \ ExpressRoute Circuits`). Look up the full name first. If it is not in the map, look up the part before ` \ `.
3. `tenant-wide` means exposure = every subscription in scope, marked `potential (tenant-wide)`. Use it for identity, management-plane and other non-resource services. For a regional `tenant-wide` event, the exposure is every workload in the event's regions.
4. A service that is still not found is **unmapped**: mark the event `unmapped – needs review`. Add the service here once it is reviewed; do not guess at run time.
5. Resource types are lower case, as stored in Resource Graph. Where a type is shared by several services, the **Notes** column says which `kind` to keep.
6. Global resources (location `global`, for example DNS zones, Front Door, Traffic Manager) are kept by the Step 3 query whatever the event region.

## Compute

| Service Health name | Resource types | Notes |
|---|---|---|
| Virtual Machines | microsoft.compute/virtualmachines | |
| Virtual Machine Scale Sets | microsoft.compute/virtualmachinescalesets | |
| Azure Dedicated Host | microsoft.compute/hostgroups, microsoft.compute/hostgroups/hosts | |
| Azure Kubernetes Service (AKS) | microsoft.containerservice/managedclusters | Node pools also appear as `virtualmachinescalesets` in the `MC_` resource group. |
| Azure Red Hat OpenShift | microsoft.redhatopenshift/openshiftclusters | |
| Azure Arc enabled Kubernetes | microsoft.kubernetes/connectedclusters | |
| Azure Container Apps | microsoft.app/containerapps, microsoft.app/managedenvironments, microsoft.app/jobs | |
| Container Instances | microsoft.containerinstance/containergroups | |
| Container Registry | microsoft.containerregistry/registries | |
| Service Fabric | microsoft.servicefabric/clusters, microsoft.servicefabric/managedclusters | |
| Cloud Services | microsoft.compute/cloudservices | Extended support. Classic Cloud Services is retired. |
| Batch | microsoft.batch/batchaccounts | |
| Azure VMware Solution | microsoft.avs/privateclouds | |
| Windows Virtual Desktop | microsoft.desktopvirtualization/hostpools, microsoft.desktopvirtualization/workspaces, microsoft.desktopvirtualization/applicationgroups | Same as Azure Virtual Desktop. |
| Azure Virtual Desktop | microsoft.desktopvirtualization/hostpools, microsoft.desktopvirtualization/workspaces, microsoft.desktopvirtualization/applicationgroups | |
| Azure Lab Services | microsoft.labservices/labs, microsoft.labservices/labplans | |
| Azure DevTest Labs | microsoft.devtestlab/labs | |
| Azure Stack | microsoft.azurestack/registrations | |
| Azure Stack HCI | microsoft.azurestackhci/clusters | |

## Web and integration

| Service Health name | Resource types | Notes |
|---|---|---|
| App Service | microsoft.web/sites, microsoft.web/serverfarms, microsoft.web/hostingenvironments | Includes Functions and Logic Apps Standard, which are `sites` too. |
| App Service \ Web Apps | microsoft.web/sites, microsoft.web/serverfarms | |
| App Service (Linux) | microsoft.web/sites, microsoft.web/serverfarms | Keep `kind` containing `linux`. |
| App Service (Linux) \ Web Apps | microsoft.web/sites, microsoft.web/serverfarms | Keep `kind` containing `linux`. |
| Functions | microsoft.web/sites, microsoft.web/serverfarms | Keep sites with `kind` containing `functionapp`. |
| Logic Apps | microsoft.logic/workflows, microsoft.web/sites | Sites: keep `kind` containing `workflowapp` (Standard). |
| Static Web Apps | microsoft.web/staticsites | |
| API Management | microsoft.apimanagement/service | |
| App Configuration | microsoft.appconfiguration/configurationstores | |
| Azure SignalR Service | microsoft.signalrservice/signalr, microsoft.signalrservice/webpubsub | |
| Service Bus | microsoft.servicebus/namespaces | |
| Event Hubs | microsoft.eventhub/namespaces | |
| Event Grid | microsoft.eventgrid/topics, microsoft.eventgrid/systemtopics, microsoft.eventgrid/domains, microsoft.eventgrid/namespaces | |
| Notification Hubs | microsoft.notificationhubs/namespaces | |
| Azure Communication Services | microsoft.communication/communicationservices | |
| Azure Spring Apps | microsoft.appplatform/spring | |

## Storage and databases

| Service Health name | Resource types | Notes |
|---|---|---|
| Storage | microsoft.storage/storageaccounts | Includes Blob, Files, Queue, Table and Data Lake Storage Gen2. |
| Data Lake Store | microsoft.storage/storageaccounts | Gen1 is retired. Keep accounts with `properties.isHnsEnabled == true` (Gen2). |
| Azure NetApp Files | microsoft.netapp/netappaccounts | |
| Azure HPC Cache | microsoft.storagecache/caches | |
| Azure Managed Lustre | microsoft.storagecache/amlfilesystems | |
| Backup | microsoft.recoveryservices/vaults, microsoft.dataprotection/backupvaults | |
| Site Recovery | microsoft.recoveryservices/vaults | |
| SQL Database | microsoft.sql/servers, microsoft.sql/servers/databases | |
| SQL Managed Instance | microsoft.sql/managedinstances | |
| Azure SQL Managed Instance | microsoft.sql/managedinstances | |
| Azure Database for PostgreSQL flexible servers | microsoft.dbforpostgresql/flexibleservers | |
| Azure Database for PostgreSQL | microsoft.dbforpostgresql/flexibleservers, microsoft.dbforpostgresql/servers | |
| Azure Database for MySQL flexible servers | microsoft.dbformysql/flexibleservers | |
| Azure Database for MySQL | microsoft.dbformysql/flexibleservers, microsoft.dbformysql/servers | |
| Azure Database for MariaDB | microsoft.dbformariadb/servers | Retired service; usually empty. |
| Azure Cosmos DB | microsoft.documentdb/databaseaccounts | |
| Redis Cache | microsoft.cache/redis, microsoft.cache/redisenterprise | |
| Azure Cache for Redis | microsoft.cache/redis, microsoft.cache/redisenterprise | |
| Azure Managed Redis | microsoft.cache/redisenterprise | |
| Azure Database Migration Service | microsoft.datamigration/services, microsoft.datamigration/sqlmigrationservices | |

## Networking

| Service Health name | Resource types | Notes |
|---|---|---|
| Network Infrastructure | tenant-wide | Regional platform networking. Exposure is every workload in the event's regions. |
| Virtual Network | microsoft.network/virtualnetworks | |
| Load Balancer | microsoft.network/loadbalancers | |
| Application Gateway | microsoft.network/applicationgateways | |
| Azure Firewall | microsoft.network/azurefirewalls | |
| Azure Firewall Manager | microsoft.network/firewallpolicies | |
| VPN Gateway | microsoft.network/virtualnetworkgateways, microsoft.network/vpngateways | `virtualnetworkgateways`: keep `properties.gatewayType == 'Vpn'`. |
| VPN Gateway \ Virtual WAN | microsoft.network/virtualwans, microsoft.network/virtualhubs, microsoft.network/vpngateways, microsoft.network/p2svpngateways | |
| ExpressRoute | microsoft.network/expressroutecircuits, microsoft.network/virtualnetworkgateways, microsoft.network/expressroutegateways | `virtualnetworkgateways`: keep `properties.gatewayType == 'ExpressRoute'`. |
| ExpressRoute \ ExpressRoute Circuits | microsoft.network/expressroutecircuits | |
| ExpressRoute \ ExpressRoute Gateways | microsoft.network/virtualnetworkgateways, microsoft.network/expressroutegateways | `virtualnetworkgateways`: keep `properties.gatewayType == 'ExpressRoute'`. |
| Azure Private Link | microsoft.network/privateendpoints, microsoft.network/privatelinkservices | |
| Azure DNS | microsoft.network/dnszones, microsoft.network/privatednszones, microsoft.network/dnsresolvers | Zones are `global`. |
| Azure Frontdoor | microsoft.network/frontdoors, microsoft.cdn/profiles | `cdn/profiles`: keep `sku.name` starting with `Standard_AzureFrontDoor` or `Premium_AzureFrontDoor`. |
| Azure Front Door | microsoft.network/frontdoors, microsoft.cdn/profiles | Same as Azure Frontdoor. |
| Content Delivery Network | microsoft.cdn/profiles | |
| Traffic Manager | microsoft.network/trafficmanagerprofiles | `global`. |
| Azure Bastion | microsoft.network/bastionhosts | |
| Network Watcher | microsoft.network/networkwatchers | |
| Azure Route Server | microsoft.network/virtualhubs | Keep `kind == 'RouteServer'`. |
| NAT Gateway | microsoft.network/natgateways | |
| Azure DDoS Protection | microsoft.network/ddosprotectionplans | |

## Monitoring and management

| Service Health name | Resource types | Notes |
|---|---|---|
| Log Analytics | microsoft.operationalinsights/workspaces | |
| Application Insights | microsoft.insights/components | |
| Azure Monitor | tenant-wide | Alerts, metrics and diagnostics pipeline. Our own alerting may be delayed: say so in the message. |
| Action Groups | microsoft.insights/actiongroups | `global`. Alert notifications may be delayed. |
| AutoScale | microsoft.insights/autoscalesettings | |
| Azure Managed Grafana | microsoft.dashboard/grafana | |
| Automation | microsoft.automation/automationaccounts | |
| Azure Sentinel | microsoft.operationalinsights/workspaces | Keep workspaces that have a `microsoft.operationsmanagement/solutions` resource named `SecurityInsights(<workspace>)`. |
| Microsoft Sentinel | microsoft.operationalinsights/workspaces | Same as Azure Sentinel. |
| Azure Managed Applications | microsoft.solutions/applications | |
| Azure Chaos Studio | microsoft.chaos/experiments | |
| Azure Resource Mover | microsoft.migrate/movecollections | |
| Azure Migrate | microsoft.migrate/migrateprojects, microsoft.migrate/assessmentprojects | |
| Azure Load Testing | microsoft.loadtestservice/loadtests | |

## Data and analytics

| Service Health name | Resource types | Notes |
|---|---|---|
| Azure Databricks | microsoft.databricks/workspaces | |
| Azure Synapse Analytics | microsoft.synapse/workspaces | |
| Data Factory | microsoft.datafactory/factories | |
| HDInsight | microsoft.hdinsight/clusters | |
| Azure Data Explorer | microsoft.kusto/clusters | |
| Stream Analytics | microsoft.streamanalytics/streamingjobs | |
| Azure Analysis Services | microsoft.analysisservices/servers | |
| Azure Data Share | microsoft.datashare/accounts | |
| Azure Purview | microsoft.purview/accounts | |
| Microsoft Purview | microsoft.purview/accounts | |

## AI and machine learning

| Service Health name | Resource types | Notes |
|---|---|---|
| Azure OpenAI Service | microsoft.cognitiveservices/accounts | Keep `kind` in (`OpenAI`, `AIServices`). |
| Foundry Models | microsoft.cognitiveservices/accounts | Keep `kind` in (`OpenAI`, `AIServices`). |
| Foundry Agent Service | microsoft.cognitiveservices/accounts, microsoft.machinelearningservices/workspaces | Accounts: keep `kind == 'AIServices'`. |
| Cognitive Services | microsoft.cognitiveservices/accounts | For a sub-service (`Cognitive Services \ Face API`, `\ Computer Vision API`, `\ Translator Text API`, `\ Text Analytics API`, `\ Content Moderator API`, `\ Language Understanding (LUIS)`), keep the matching `kind` (`Face`, `ComputerVision`, `TextTranslation`, `TextAnalytics`, `ContentModerator`, `LUIS`) plus `CognitiveServices` and `AIServices`. |
| Azure AI Search | microsoft.search/searchservices | |
| Machine Learning Services | microsoft.machinelearningservices/workspaces | Includes `Machine Learning Services \ Machine Learning Model Management`. |
| Azure Machine Learning | microsoft.machinelearningservices/workspaces | |

## IoT and health

| Service Health name | Resource types | Notes |
|---|---|---|
| Azure IoT Hub | microsoft.devices/iothubs | |
| IoT Hub | microsoft.devices/iothubs | |
| IoT Hub \ IoT Hub Device Provisioning Service | microsoft.devices/provisioningservices | |
| Device Update for IoT Hub | microsoft.deviceupdate/accounts | |
| Azure Digital Twins | microsoft.digitaltwins/digitaltwinsinstances | |
| Azure API for FHIR | microsoft.healthcareapis/services | |
| Azure Health Data Services | microsoft.healthcareapis/workspaces | |

## Identity, security and tenant-wide services

| Service Health name | Resource types | Notes |
|---|---|---|
| Azure Active Directory | tenant-wide | Microsoft Entra ID sign-in and tokens. |
| Microsoft Entra ID | tenant-wide | |
| Multi-Factor Authentication | tenant-wide | |
| Azure Active Directory Domain Services | microsoft.aad/domainservices | |
| Microsoft Entra Domain Services | microsoft.aad/domainservices | |
| Key Vault | microsoft.keyvault/vaults, microsoft.keyvault/managedhsms | |
| Microsoft Defender for Cloud | tenant-wide | Security posture and alerts, not workload availability. |
| Azure Resource Manager | tenant-wide | Management operations (create, update, scale). Running workloads are usually not affected. |
| Azure Resource Graph | tenant-wide | This skill's own queries may be incomplete: say so in the digest. |
| Azure Portal | tenant-wide | |
| Azure Policy | tenant-wide | |
| Cost Management | tenant-wide | No runtime impact. |

## Schema notes

- Resource Health `availabilitystatuses` in Resource Graph carries only `availabilityState`, `previousAvailabilityState`, `occurredTime`, `targetResourceId` and `targetResourceType`. Customer- versus platform-initiated cause comes from `resourceannotations`: `context` is `Customer Initiated` or `Platform Initiated`, `category` is `Unplanned` or `Not Applicable`.
- `HealthResourceChanges` keeps about 14 days of history, keyed by `<resource id>/providers/Microsoft.ResourceHealth/availabilityStatuses/current`.
