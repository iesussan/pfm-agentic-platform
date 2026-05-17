# =============================================================================
# Kubernetes - Post-Deploy 
# =============================================================================

# -----------------------------------------------------------------------------
# Kubernetes cert-manager  (Helm)
# -----------------------------------------------------------------------------
# Controller + CRDs. crds.enabled upgrades CRDs with the chart (replaces legacy install job).
# -----------------------------------------------------------------------------

resource "helm_release" "cert_manager" {
  name             = "cert-manager"
  repository       = "https://charts.jetstack.io"
  chart            = "cert-manager"
  namespace        = "cert-manager"
  create_namespace = true
  version          = var.cert_manager_version
  wait             = true
  atomic           = true

  values = [
    yamlencode({
      crds = { enabled = true }
    })
  ]

  depends_on = [module.aks, azurerm_role_assignment.aks_cluster_admin]
}

# -----------------------------------------------------------------------------
# Kubernetes - Let's Encrypt ClusterIssuer  (HTTP-01 via Web App Routing NGINX)
# -----------------------------------------------------------------------------
# Requires enable_web_app_routing = true and a public DNS zone.
# -----------------------------------------------------------------------------

resource "kubectl_manifest" "letsencrypt_issuer" {
  yaml_body = <<-YAML
    apiVersion: cert-manager.io/v1
    kind: ClusterIssuer
    metadata:
      name: letsencrypt-prod
    spec:
      acme:
        server: https://acme-v02.api.letsencrypt.org/directory
        email: ${jsonencode(var.letsencrypt_email)}
        privateKeySecretRef:
          name: letsencrypt-prod-key
        solvers:
          - http01:
              ingress:
                ingressClassName: webapprouting.kubernetes.azure.com
  YAML

  depends_on = [helm_release.cert_manager]
}

# -----------------------------------------------------------------------------
# Kubernetes - Namespaces + Workload Identity
# -----------------------------------------------------------------------------

# One Namespace per entry; for_each ensures independent lifecycle per namespace.

resource "kubectl_manifest" "namespaces" {
  for_each = var.kubernetes_namespaces

  yaml_body = <<-YAML
    apiVersion: v1
    kind: Namespace
    metadata:
      name: ${each.key}
      labels:
        managed-by: terraform
        workload-identity: "true"
        ${var.aks_service_mesh_mode == "Istio" ? "istio.io/rev: \"${var.aks_istio_revisions[0]}\"" : ""}
  YAML

  depends_on = [module.aks, azurerm_role_assignment.aks_cluster_admin]
}

# One UAMI per namespace — presented as the Entra ID identity for Workload Identity pods.
resource "azurerm_user_assigned_identity" "namespace" {
  for_each = var.kubernetes_namespaces

  name                = "uami-${local.prefix}-${each.key}"
  location            = module.rg.location
  resource_group_name = module.rg.name
  tags                = local.base_tags
}

# Federated credential — K8s ServiceAccount token ↔ Entra ID UAMI token exchange (OIDC).
# subject must match exactly: system:serviceaccount:<namespace>:<service_account_name>
resource "azurerm_federated_identity_credential" "namespace" {
  for_each = var.kubernetes_namespaces

  name                      = "fedcred-${local.prefix}-${each.key}"
  user_assigned_identity_id = azurerm_user_assigned_identity.namespace[each.key].id

  issuer   = module.aks.oidc_issuer_profile_issuer_url
  subject  = "system:serviceaccount:${each.key}:${each.value.service_account_name}"
  audience = ["api://AzureADTokenExchange"]
}

# Azure RBAC assignments derived from role_assignments in kubernetes_namespaces.
# Key "<ns>::<scope>::<role>" ensures each assignment has an independent lifecycle.
resource "azurerm_role_assignment" "namespace_identity" {
  for_each = local.namespace_role_assignments

  scope                = each.value.scope
  role_definition_name = each.value.role_definition_name
  principal_id         = azurerm_user_assigned_identity.namespace[each.value.namespace_key].principal_id
}

# -----------------------------------------------------------------------------
# Chaos Mesh (Helm) — Chaos Engineering for Kubernetes
# -----------------------------------------------------------------------------
# Compatible with Azure Chaos Studio fault versions 2.1/2.2.
# See: https://learn.microsoft.com/azure/chaos-studio/chaos-studio-versions
# -----------------------------------------------------------------------------

resource "helm_release" "chaos_mesh" {
  name             = "chaos-mesh"
  repository       = "https://charts.chaos-mesh.org"
  chart            = "chaos-mesh"
  namespace        = "chaos-mesh"
  create_namespace = true
  version          = var.chaos_mesh_version
  wait             = true
  atomic           = true

  set {
    name  = "chaosDaemon.runtime"
    value = "containerd"
  }

  set {
    name  = "chaosDaemon.socketPath"
    value = "/run/containerd/containerd.sock"
  }

  set {
    name  = "dashboard.securityMode"
    value = "true"
  }

  # DNSChaos: Chaos DNS Server (declarative — already deployed in cluster)
#  set {
#    name  = "dnsServer.create"
#    value = "true"
#  }

  # KernelChaos: required for kernel-slab/page/bio fault injection
#  set {
#    name  = "chaosDaemon.env[0].name"
#    value = "CHAOS_KERNEL_ENABLED"
#  }
#  set {
#    name  = "chaosDaemon.env[0].value"
#    value = "true"
#  }

  depends_on = [module.aks, azurerm_role_assignment.aks_cluster_admin]
}

# -----------------------------------------------------------------------------
# OpenTelemetry Collector (Helm) — k6 metrics gateway
# -----------------------------------------------------------------------------
# Receives OTLP/gRPC from k6 jobs, exposes Prometheus endpoint for ama-metrics
# scrape. Uses contrib distribution (only one with prometheusexporter).
# Chart defaults handle: health probes (:13133), ConfigMap checksum rollout,
# GOMEMLIMIT (80%), memory_limiter (percentage-based), batch processor.
# -----------------------------------------------------------------------------

resource "helm_release" "otel_collector" {
  name             = "otel-collector"
  repository       = "https://open-telemetry.github.io/opentelemetry-helm-charts"
  chart            = "opentelemetry-collector"
  namespace        = "chaos-mesh"
  create_namespace = false
  version          = var.otel_collector_chart_version
  wait             = true
  atomic           = true

  values = [
    yamlencode({
      mode         = "deployment"
      replicaCount = 3

      fullnameOverride = "otel-collector"

      image = {
        repository = "otel/opentelemetry-collector-contrib"
      }

      config = {
        receivers = {
          otlp = {
            protocols = {
              grpc = {
                max_recv_msg_size_mib = 64
              }
              http = null
            }
          } 
          jaeger     = null
          zipkin     = null
          prometheus = null
        }

        processors = {
          "attributes/delete" = {
            actions = [
              { key = "url", action = "delete" },
              { key = "name", action = "delete" },
              { key = "error", action = "delete" },
              { key = "error_code", action = "delete" },
              { key = "expected_response", action = "delete" },
              { key = "service_name", action = "delete" },
              { key = "service_version", action = "delete" },
              { key = "telemetry.sdk.language", action = "delete" },
              { key = "telemetry.sdk.name", action = "delete" },
              { key = "telemetry.sdk.version", action = "delete" },
            ]
          }
        }

        exporters = {
          prometheus = {
            endpoint = "0.0.0.0:9102"
            resource_to_telemetry_conversion = {
              enabled = true
            }
          }
        }

        service = {
          pipelines = {
            metrics = {
              receivers  = ["otlp"]
              processors = ["memory_limiter", "attributes/delete", "batch"]
              exporters  = ["prometheus"]
            }
            logs   = null
            traces = null
          }
        }
      }

      ports = {
        jaeger-compact = { enabled = false }
        jaeger-thrift  = { enabled = false }
        jaeger-grpc    = { enabled = false }
        zipkin         = { enabled = false }
        otlp-http      = { enabled = false }
        prometheus = {
          enabled       = true
          containerPort = 9102
          servicePort   = 9102
          protocol      = "TCP"
        }
      }

      resources = {
        requests = {
          cpu    = "250m"
          memory = "512Mi"
        }
        limits = {
          cpu    = "1"
          memory = "2Gi"
        }
      }
    })
  ]

  depends_on = [helm_release.chaos_mesh]
}

# -----------------------------------------------------------------------------
# PodMonitor — ama-metrics scrape of OTEL Collector prometheus endpoint
# -----------------------------------------------------------------------------
# Uses Azure Managed Prometheus CRD (azmonitoring.coreos.com/v1), NOT the
# standard Prometheus Operator CRD (monitoring.coreos.com/v1).
# Chart-generated podMonitor uses the wrong API — create manually.
# -----------------------------------------------------------------------------

resource "kubectl_manifest" "k6_pod_monitor" {
  yaml_body = <<-YAML
    apiVersion: azmonitoring.coreos.com/v1
    kind: PodMonitor
    metadata:
      name: otel-collector-k6
      namespace: chaos-mesh
    spec:
      selector:
        matchLabels:
          app.kubernetes.io/name: opentelemetry-collector
          app.kubernetes.io/instance: otel-collector
      podMetricsEndpoints:
        - port: prometheus
          interval: "10s"
          path: /metrics
  YAML

  depends_on = [
    helm_release.otel_collector,
    azurerm_monitor_data_collection_rule_association.prometheus
  ]
}

# -----------------------------------------------------------------------------
# PodMonitor — ama-metrics scrape of Istio sidecar (Envoy) metrics
# -----------------------------------------------------------------------------
# Sidecars expose Envoy metrics on port 15090 (http-envoy-prom).
# Requires namespaceSelector because the monitor lives in aks-istio-system
# but targets reside in spring-app-* namespaces.
# -----------------------------------------------------------------------------

resource "kubectl_manifest" "istio_pod_monitor" {
  yaml_body = <<-YAML
    apiVersion: azmonitoring.coreos.com/v1
    kind: PodMonitor
    metadata:
      name: istio-metrics
      namespace: aks-istio-system
    spec:
      namespaceSelector:
        matchNames: ${jsonencode(keys(var.kubernetes_namespaces))}
      selector:
        matchExpressions:
          - key: security.istio.io/tlsMode
            operator: Exists
      podMetricsEndpoints:
        - path: /stats/prometheus
          port: http-envoy-prom
          interval: "15s"
  YAML

  depends_on = [
    kubectl_manifest.namespaces,
    azurerm_monitor_data_collection_rule_association.prometheus
  ]
}

# -----------------------------------------------------------------------------
# PodMonitor — ama-metrics scrape of Spring Boot Actuator metrics
# -----------------------------------------------------------------------------
# Apps labelled resiliency.credicorp.com/prometheus-scrape: "true" expose
# Micrometer Prometheus metrics on :8080/actuator/prometheus.
# Requires namespaceSelector — monitor lives in chaos-mesh but pods are in
# spring-app-* namespaces.
# -----------------------------------------------------------------------------

resource "kubectl_manifest" "springboot_pod_monitor" {
  yaml_body = <<-YAML
    apiVersion: azmonitoring.coreos.com/v1
    kind: PodMonitor
    metadata:
      name: springboot-metrics
      namespace: chaos-mesh
    spec:
      namespaceSelector:
        matchNames: ${jsonencode(keys(var.kubernetes_namespaces))}
      selector:
        matchLabels:
          resiliency.credicorp.com/prometheus-scrape: "true"
      podMetricsEndpoints:
        - port: http
          path: /actuator/prometheus
          interval: "15s"
          relabelings:
            - action: replace
              sourceLabels: [__meta_kubernetes_pod_label_resiliency_credicorp_com_channel]
              targetLabel: channel
            - action: replace
              sourceLabels: [__meta_kubernetes_pod_label_resiliency_credicorp_com_flow]
              targetLabel: flow
            - action: replace
              sourceLabels: [__meta_kubernetes_pod_label_resiliency_credicorp_com_capability]
              targetLabel: capability
  YAML

  depends_on = [
    kubectl_manifest.namespaces,
    azurerm_monitor_data_collection_rule_association.prometheus
  ]
}

# -----------------------------------------------------------------------------
# PodMonitor — ama-metrics scrape of Chaos Mesh controller metrics
# -----------------------------------------------------------------------------
# Chaos Mesh controller-manager exposes metrics on :10080/metrics.
# Lives in chaos-mesh namespace alongside the collector.
# -----------------------------------------------------------------------------

resource "kubectl_manifest" "chaos_mesh_pod_monitor" {
  yaml_body = <<-YAML
    apiVersion: azmonitoring.coreos.com/v1
    kind: PodMonitor
    metadata:
      name: chaos-mesh-metrics
      namespace: chaos-mesh
    spec:
      selector:
        matchLabels:
          app.kubernetes.io/instance: chaos-mesh
          app.kubernetes.io/component: controller-manager
      podMetricsEndpoints:
        - port: http
          path: /metrics
          interval: "30s"
  YAML

  depends_on = [
    helm_release.chaos_mesh,
    azurerm_monitor_data_collection_rule_association.prometheus
  ]
}

# =============================================================================
# KSM Standalone — Custom Resource State for Chaos Mesh WorkflowNodes
# =============================================================================
# Deploys a lightweight, CRS-only kube-state-metrics instance that watches
# WorkflowNode CRDs and emits per-phase Prometheus gauges. This gives Grafana
# real-time, per-experiment visibility with exact timing (no increase windowing).
#
# Pattern mirrors the OTEL Collector deployment above:
#   Helm release (exporter with built-in CRS config) → PodMonitor (scraping)
#
# The chart natively supports customResourceState: it auto-creates a ConfigMap,
# mounts it, and passes --custom-resource-state-config-file to kube-state-metrics.
# =============================================================================

resource "helm_release" "ksm_chaos" {
  name             = "ksm-chaos"
  repository       = "https://prometheus-community.github.io/helm-charts"
  chart            = "kube-state-metrics"
  namespace        = "chaos-mesh"
  create_namespace = false
  version          = var.ksm_chart_version
  wait             = true
  atomic           = true

  values = [
    yamlencode({
      fullnameOverride = "ksm-chaos"
      replicas         = 1

      # CRS-only mode: only export WorkflowNode metrics, no built-in K8s resources
      extraArgs = ["--custom-resource-state-only=true"]

      # Native CRS support: chart creates ConfigMap + volume mount automatically
      customResourceState = {
        enabled = true
        config = {
          kind = "CustomResourceStateMetrics"
          spec = {
            resources = [
              {
                groupVersionKind = {
                  group   = "chaos-mesh.org"
                  version = "v1alpha1"
                  kind    = "WorkflowNode"
                }
                labelsFromPath = {
                  namespace     = ["metadata", "namespace"]
                  workflownode  = ["metadata", "name"]
                  workflow      = ["metadata", "labels", "chaos-mesh.org/workflow"]
                  template_name = ["spec", "templateName"]
                  template_type = ["spec", "type"]
                  workflow_name = ["spec", "workflowName"]
                }
                metrics = [
                  {
                    name = "chaos_workflownode_active"
                    help = "1 when WorkflowNode condition is True, 0 when False"
                    each = {
                      type = "Gauge"
                      gauge = {
                        path = ["status", "conditions"]
                        labelsFromPath = {
                          condition = ["type"]
                        }
                        valueFrom = ["status"]
                      }
                    }
                  },
                  {
                    name = "chaos_workflownode_info"
                    help = "Info metric: 1 for every existing WorkflowNode (used to detect active Suspend phases)"
                    each = {
                      type = "Info"
                      info = {
                        labelsFromPath = {
                          template_name = ["spec", "templateName"]
                        }
                      }
                    }
                  }
                ]
              },
              {
                groupVersionKind = {
                  group   = "chaos-mesh.org"
                  version = "v1alpha1"
                  kind    = "Workflow"
                }
                labelsFromPath = {
                  namespace  = ["metadata", "namespace"]
                  workflow    = ["metadata", "name"]
                  capability = ["metadata", "labels", "chaos.platform/capability"]
                  channel    = ["metadata", "labels", "chaos.platform/channel"]
                  flow       = ["metadata", "labels", "chaos.platform/flow"]
                  flow_run_id = ["metadata", "labels", "chaos.platform/flow-run-id"]
                }
                metrics = [
                  {
                    name = "chaos_workflow_info"
                    help = "Info metric for Workflow CRD — exposes platform labels (capability, flow, channel)"
                    each = {
                      type = "Info"
                      info = {
                        labelsFromPath = {
                          capability = ["metadata", "labels", "chaos.platform/capability"]
                        }
                      }
                    }
                  }
                ]
              }
            ]
          }
        }
      }

      # RBAC: grant permissions to list/watch WorkflowNode and Workflow CRDs
      rbac = {
        create = true
        extraRules = [
          {
            apiGroups = ["chaos-mesh.org"]
            resources = ["workflownodes", "workflows"]
            verbs     = ["list", "watch"]
          },
          {
            apiGroups = ["apiextensions.k8s.io"]
            resources = ["customresourcedefinitions"]
            verbs     = ["list", "watch"]
          },
        ]
      }

      resources = {
        requests = { cpu = "50m", memory = "64Mi" }
        limits   = { cpu = "200m", memory = "128Mi" }
      }

      customLabels = {
        "app.kubernetes.io/component" = "chaos-workflownode-exporter"
      }

      selfMonitor = { enabled = false }
    })
  ]

  depends_on = [helm_release.chaos_mesh]
}

# -----------------------------------------------------------------------------
# PodMonitor — ama-metrics scrape of KSM Chaos WorkflowNode exporter
# -----------------------------------------------------------------------------

resource "kubectl_manifest" "ksm_chaos_pod_monitor" {
  yaml_body = <<-YAML
    apiVersion: azmonitoring.coreos.com/v1
    kind: PodMonitor
    metadata:
      name: ksm-chaos-workflownodes
      namespace: chaos-mesh
    spec:
      selector:
        matchLabels:
          app.kubernetes.io/name: kube-state-metrics
          app.kubernetes.io/instance: ksm-chaos
      podMetricsEndpoints:
        - port: http
          interval: "15s"
          path: /metrics
  YAML

  depends_on = [
    helm_release.ksm_chaos,
    azurerm_monitor_data_collection_rule_association.prometheus
  ]
}