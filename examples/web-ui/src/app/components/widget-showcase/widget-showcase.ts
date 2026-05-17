import { Component, ChangeDetectionStrategy, inject, viewChildren, ViewContainerRef, signal, AfterViewInit } from '@angular/core';
import { WidgetAction, WidgetFactory, WidgetRegistry } from '@app/components/widget-core';
import { NavToolbarComponent } from '@app/components/common/nav-toolbar-component/nav-toolbar-component';

/** Shared envelope fields for all sample diagnostic responses */
const ENVELOPE = { resourceGroup: 'rg-aks-demo', clusterName: 'aks-demo-cluster', namespace: 'kube-system' };

const SAMPLE_DATA: Record<string, string> = {
  // ── Pods ──────────────────────────────────────────────
  listPodsWidget: JSON.stringify({
    ...ENVELOPE,
    data: [
      { name: 'azure-cns-tds8q', phase: 'Running', ip: '10.224.0.4', restarts: 0 },
      { name: 'azure-ip-masq-agent-9zlbx', phase: 'Running', ip: '10.224.0.4', restarts: 0 },
      { name: 'coredns-7b4b7c8c8b-abc12', phase: 'Running', ip: '10.224.0.5', restarts: 2 },
      { name: 'pending-job-xyz', phase: 'Pending', ip: '', restarts: 0 },
      { name: 'failed-pod-err', phase: 'Failed', ip: '10.224.0.9', restarts: 5 },
    ],
  }),
  describePodWidget: JSON.stringify({
    ...ENVELOPE,
    data: {
      name: 'coredns-7b4b7c8c8b-abc12',
      namespace: 'kube-system',
      phase: 'Running',
      reason: null,
      ip: '10.224.0.5',
      nodeName: 'aks-nodepool1-12345678-vmss000000',
      serviceAccount: 'coredns',
      startTime: '2026-04-15T08:00:00Z',
      labels: { 'k8s-app': 'kube-dns', 'pod-template-hash': '7b4b7c8c8b' },
      containers: [
        { name: 'coredns', image: 'mcr.microsoft.com/oss/kubernetes/coredns:v1.9.4', ready: true, restarts: 2, state: 'Running' },
      ],
      conditions: [
        { type: 'Initialized', status: 'True', reason: null, message: null },
        { type: 'Ready', status: 'True', reason: null, message: null },
        { type: 'PodScheduled', status: 'True', reason: null, message: null },
      ],
    },
  }),
  getPodLogsWidget: JSON.stringify({
    ...ENVELOPE,
    data: {
      content: `2026-04-15T08:00:01Z INFO  Application started on port 8080
2026-04-15T08:00:02Z INFO  Connected to database
2026-04-15T08:00:03Z INFO  Health check endpoint registered at /healthz
2026-04-15T08:05:30Z ERROR Connection timeout to external service
2026-04-15T08:05:31Z WARN  Retrying connection (attempt 1/3)
2026-04-15T08:05:35Z INFO  Connection re-established
2026-04-15T08:10:00Z INFO  Processed 1520 requests in last 5 minutes`,
    },
  }),
  getPodEventsWidget: JSON.stringify({
    ...ENVELOPE,
    data: `Events for Pod/coredns-7b4b7c8c8b-abc12 in namespace kube-system:
---
[2026-04-15T08:00:00Z] Normal   Scheduled                Successfully assigned kube-system/coredns-7b4b7c8c8b-abc12 to aks-nodepool1-vmss000000 (count: 1)
[2026-04-15T08:00:01Z] Normal   Pulling                  Pulling image "mcr.microsoft.com/oss/kubernetes/coredns:v1.9.4" (count: 1)
[2026-04-15T08:00:05Z] Normal   Pulled                   Container image already present on machine (count: 1)
[2026-04-15T08:00:05Z] Normal   Created                  Created container coredns (count: 1)
[2026-04-15T08:00:05Z] Normal   Started                  Started container coredns (count: 1)`,
  }),

  // ── Nodes ─────────────────────────────────────────────
  listNodesWidget: JSON.stringify({
    ...ENVELOPE, namespace: '',
    data: [
      { name: 'aks-nodepool1-12345678-vmss000000', status: 'Ready', roles: ['agent'], kubeletVersion: 'v1.29.2', internalIP: '10.240.0.4', os: 'linux', architecture: 'amd64' },
      { name: 'aks-nodepool1-12345678-vmss000001', status: 'Ready', roles: ['agent'], kubeletVersion: 'v1.29.2', internalIP: '10.240.0.5', os: 'linux', architecture: 'amd64' },
      { name: 'aks-nodepool1-12345678-vmss000002', status: 'NotReady', roles: ['agent'], kubeletVersion: 'v1.29.2', internalIP: '10.240.0.6', os: 'linux', architecture: 'arm64' },
    ],
  }),
  describeNodeWidget: JSON.stringify({
    ...ENVELOPE, namespace: '',
    data: {
      name: 'aks-nodepool1-12345678-vmss000000',
      status: 'Ready',
      roles: ['agent'],
      kubeletVersion: 'v1.29.2',
      internalIP: '10.240.0.4',
      externalIP: null,
      os: 'linux',
      architecture: 'amd64',
      containerRuntime: 'containerd://1.7.7',
      kernelVersion: '5.15.0-1054-azure',
      allocatableCpu: '1900m',
      allocatableMemory: '5617168Ki',
      capacityCpu: '2',
      capacityMemory: '7113776Ki',
      labels: { 'kubernetes.io/os': 'linux', 'node.kubernetes.io/instance-type': 'Standard_D2s_v3' },
      taints: [],
      conditions: [
        { type: 'Ready', status: 'True', reason: 'KubeletReady', message: 'kubelet is posting ready status' },
        { type: 'MemoryPressure', status: 'False', reason: 'KubeletHasSufficientMemory', message: 'kubelet has sufficient memory available' },
      ],
    },
  }),
  getNodeEventsWidget: JSON.stringify({
    ...ENVELOPE, namespace: '',
    data: `Events for Node/aks-nodepool1-12345678-vmss000000:
---
[2026-04-15T06:00:00Z] Normal   Starting                 Starting kubelet (count: 1)
[2026-04-15T06:00:02Z] Normal   NodeHasSufficientMemory  Node aks-nodepool1-vmss000000 status is now: NodeHasSufficientMemory (count: 1)
[2026-04-15T06:00:02Z] Normal   NodeHasNoDiskPressure    Node aks-nodepool1-vmss000000 status is now: NodeHasNoDiskPressure (count: 1)
[2026-04-15T06:00:05Z] Normal   NodeReady                Node aks-nodepool1-vmss000000 status is now: NodeReady (count: 1)`,
  }),

  // ── Deployments ───────────────────────────────────────
  listDeploymentsWidget: JSON.stringify({
    ...ENVELOPE,
    data: [
      { name: 'coredns', availableReplicas: 2, totalReplicas: 2 },
      { name: 'coredns-autoscaler', availableReplicas: 1, totalReplicas: 1 },
      { name: 'konnectivity-agent', availableReplicas: 2, totalReplicas: 2 },
      { name: 'konnectivity-agent-autoscaler', availableReplicas: 1, totalReplicas: 1 },
      { name: 'metrics-server', availableReplicas: 2, totalReplicas: 2 },
      { name: 'microsoft-defender-collector-misc', availableReplicas: 0, totalReplicas: 1 },
    ],
  }),
  describeDeploymentWidget: JSON.stringify({
    ...ENVELOPE,
    data: {
      name: 'coredns',
      namespace: 'kube-system',
      availableReplicas: 2,
      totalReplicas: 2,
      readyReplicas: 2,
      updatedReplicas: 2,
      strategy: 'RollingUpdate',
      labels: { 'k8s-app': 'kube-dns', 'addonmanager.kubernetes.io/mode': 'Reconcile' },
      selector: { 'k8s-app': 'kube-dns' },
      containers: [
        { name: 'coredns', image: 'mcr.microsoft.com/oss/kubernetes/coredns:v1.9.4', ports: ['53/UDP', '53/TCP', '9153/TCP'] },
      ],
      conditions: [
        { type: 'Available', status: 'True', reason: 'MinimumReplicasAvailable', message: 'Deployment has minimum availability.' },
        { type: 'Progressing', status: 'True', reason: 'NewReplicaSetAvailable', message: 'ReplicaSet "coredns-7b4b7c8c8b" has successfully progressed.' },
      ],
    },
  }),
  getDeploymentEventsWidget: JSON.stringify({
    ...ENVELOPE,
    data: `Events for Deployment/coredns in namespace kube-system:
---
[2026-04-15T06:00:10Z] Normal   ScalingReplicaSet        Scaled up replica set coredns-7b4b7c8c8b to 2 (count: 1)
[2026-04-15T06:00:15Z] Normal   DeploymentRollout        Deployment coredns successfully rolled out (count: 1)`,
  }),

  // ── Services ──────────────────────────────────────────
  listServicesWidget: JSON.stringify({
    ...ENVELOPE, namespace: 'production',
    data: [
      { name: 'my-app-svc', type: 'LoadBalancer', clusterIP: '10.0.0.50', externalIP: '20.50.100.200', ports: '80/TCP,443/TCP' },
      { name: 'backend-api', type: 'ClusterIP', clusterIP: '10.0.0.120', externalIP: null, ports: '8080/TCP' },
      { name: 'redis-master', type: 'ClusterIP', clusterIP: '10.0.0.88', externalIP: null, ports: '6379/TCP' },
      { name: 'monitoring-svc', type: 'NodePort', clusterIP: '10.0.0.200', externalIP: null, ports: '9090/TCP' },
    ],
  }),
  describeServiceWidget: JSON.stringify({
    ...ENVELOPE, namespace: 'production',
    data: {
      name: 'my-app-svc',
      namespace: 'production',
      type: 'LoadBalancer',
      clusterIP: '10.0.0.50',
      externalIPs: [],
      ports: [
        { name: 'http', port: 80, targetPort: '8080', protocol: 'TCP', nodePort: 30080 },
        { name: 'https', port: 443, targetPort: '8443', protocol: 'TCP', nodePort: 30443 },
      ],
      selector: { app: 'my-app' },
      sessionAffinity: 'None',
      labels: { app: 'my-app', tier: 'frontend' },
    },
  }),
  getServiceEventsWidget: JSON.stringify({
    ...ENVELOPE, namespace: 'production',
    data: `Events for Service/my-app-svc in namespace production:
---
[2026-04-15T07:00:00Z] Normal   EnsuringLoadBalancer     Ensuring load balancer (count: 1)
[2026-04-15T07:00:30Z] Normal   EnsuredLoadBalancer      Ensured load balancer with IP 20.50.100.200 (count: 1)`,
  }),

  // ── Ingresses ─────────────────────────────────────────
  listIngressesWidget: JSON.stringify({
    ...ENVELOPE, namespace: 'production',
    data: [
      { name: 'my-app-ingress', ingressClassName: 'nginx', hosts: ['app.example.com', 'api.example.com'], address: '20.50.100.200' },
      { name: 'admin-ingress', ingressClassName: 'nginx', hosts: ['admin.example.com'], address: '20.50.100.201' },
      { name: 'internal-ingress', ingressClassName: 'azure-application-gateway', hosts: ['internal.corp.net'], address: '10.0.0.50' },
    ],
  }),
  describeIngressWidget: JSON.stringify({
    ...ENVELOPE, namespace: 'production',
    data: {
      name: 'my-app-ingress',
      namespace: 'production',
      ingressClassName: 'nginx',
      rules: [
        { host: 'app.example.com', paths: [{ path: '/', pathType: 'Prefix', serviceName: 'my-app-svc', servicePort: 80 }] },
        { host: 'api.example.com', paths: [{ path: '/v1', pathType: 'Prefix', serviceName: 'backend-api', servicePort: 8080 }] },
      ],
      tls: [
        { hosts: ['app.example.com'], secretName: 'app-tls-secret' },
        { hosts: ['api.example.com'], secretName: 'api-tls-secret' },
      ],
      labels: { app: 'my-app' },
      annotations: { 'nginx.ingress.kubernetes.io/rewrite-target': '/', 'nginx.ingress.kubernetes.io/ssl-redirect': 'true' },
    },
  }),
  getIngressEventsWidget: JSON.stringify({
    ...ENVELOPE, namespace: 'production',
    data: `Events for Ingress/my-app-ingress in namespace production:
---
[2026-04-15T07:00:00Z] Normal   Sync                     Scheduled for sync (count: 3)
[2026-04-15T07:00:01Z] Normal   UpdatedLoadBalancer      Updated load balancer with new configuration (count: 1)`,
  }),

  // ── Certificates ──────────────────────────────────────
  listCertificatesWidget: JSON.stringify({
    ...ENVELOPE, namespace: 'production',
    data: [
      { name: 'app-tls-secret', namespace: 'production', type: 'kubernetes.io/tls', domains: ['app.example.com', '*.example.com'], issuer: "CN=Let's Encrypt Authority X3", subject: 'CN=app.example.com', notBefore: '2026-01-01T00:00:00Z', notAfter: '2026-07-01T00:00:00Z', isExpired: false, daysUntilExpiration: 77, serialNumber: '03:a1:b2:c3:d4:e5:f6', signatureAlgorithm: 'SHA256withRSA', parseError: false, errorMessage: null },
      { name: 'admin-tls-secret', namespace: 'production', type: 'kubernetes.io/tls', domains: ['admin.example.com'], issuer: 'CN=DigiCert Global G2', subject: 'CN=admin.example.com', notBefore: '2025-11-01T00:00:00Z', notAfter: '2026-05-01T00:00:00Z', isExpired: false, daysUntilExpiration: 16, serialNumber: '04:b2:c3:d4:e5:f6:a7', signatureAlgorithm: 'SHA256withRSA', parseError: false, errorMessage: null },
      { name: 'old-cert-secret', namespace: 'production', type: 'kubernetes.io/tls', domains: ['legacy.example.com'], issuer: "CN=Let's Encrypt Authority X3", subject: 'CN=legacy.example.com', notBefore: '2025-07-15T00:00:00Z', notAfter: '2026-01-15T00:00:00Z', isExpired: true, daysUntilExpiration: 0, serialNumber: '05:c3:d4:e5:f6:a7:b8', signatureAlgorithm: 'SHA256withRSA', parseError: false, errorMessage: null },
    ],
  }),
  describeCertificateWidget: JSON.stringify({
    ...ENVELOPE, namespace: 'production',
    data: {
      name: 'app-tls-secret',
      namespace: 'production',
      type: 'kubernetes.io/tls',
      domains: ['app.example.com', '*.example.com'],
      issuer: "CN=Let's Encrypt Authority X3",
      subject: 'CN=app.example.com',
      notBefore: '2026-01-01T00:00:00Z',
      notAfter: '2026-07-01T00:00:00Z',
      isExpired: false,
      daysUntilExpiration: 77,
      serialNumber: '03:a1:b2:c3:d4:e5:f6',
      signatureAlgorithm: 'SHA256withRSA',
      parseError: false,
      errorMessage: null,
    },
  }),
};

@Component({
  selector: 'app-widget-showcase',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [NavToolbarComponent],
  template: `
    <div class="min-h-screen bg-gray-950">
      <app-nav-toolbar-component>
        <i class="fas fa-puzzle-piece"></i>
        <span>Widget Showcase</span>
      </app-nav-toolbar-component>

      <div class="max-w-5xl mx-auto p-6 space-y-8">
        <div class="text-center">
          <h2 class="text-2xl font-bold text-gray-100">Registered Widgets</h2>
          <p class="text-gray-400 text-sm mt-1">Preview of all widgets available in the WidgetRegistry</p>
        </div>

        <!-- Action messages panel -->
        @if (actionMessages().length) {
          <div class="rounded-xl border border-indigo-700/50 bg-gray-900 shadow-sm overflow-hidden">
            <div class="flex items-center justify-between px-4 py-3 bg-linear-to-r from-indigo-600 to-purple-600 text-white">
              <div class="flex items-center gap-2">
                <i class="fas fa-comment-dots text-sm"></i>
                <span class="font-semibold text-sm">Widget Actions</span>
                <span class="text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ actionMessages().length }}</span>
              </div>
              <button (click)="clearMessages()" class="text-xs bg-white/20 hover:bg-white/30 px-2 py-1 rounded-lg transition-colors">
                Clear
              </button>
            </div>
            <div class="divide-y divide-gray-800 max-h-60 overflow-y-auto">
              @for (msg of actionMessages(); track $index) {
                <div class="px-4 py-2.5 flex items-start gap-3 text-sm">
                  <i class="fas fa-paper-plane text-indigo-400 text-xs mt-1"></i>
                  <span class="text-gray-300">{{ msg }}</span>
                </div>
              }
            </div>
          </div>
        }

        @for (key of registeredKeys(); track key; let i = $index) {
          <section class="space-y-2">
            <h3 class="text-sm font-semibold text-gray-400 uppercase tracking-wider">
              Tool: <code class="text-indigo-400">{{ key }}</code>
            </h3>
            <ng-container #widgetHost></ng-container>
          </section>
        }

        @if (registeredKeys().length === 0) {
          <div class="text-center py-20 text-gray-500">
            <i class="fas fa-inbox text-4xl mb-3"></i>
            <p>No widgets registered</p>
          </div>
        }
      </div>
    </div>
  `,
})
export class WidgetShowcaseComponent implements AfterViewInit {
  private registry = inject(WidgetRegistry);
  private factory = inject(WidgetFactory);

  protected registeredKeys = signal<string[]>([]);
  protected actionMessages = signal<string[]>([]);

  private widgetHosts = viewChildren('widgetHost', { read: ViewContainerRef });

  constructor() {
    this.registeredKeys.set(this.registry.keys());
  }

  ngAfterViewInit(): void {
    this.renderWidgets();
  }

  protected clearMessages(): void {
    this.actionMessages.set([]);
  }

  private onAction(action: WidgetAction): void {
    const payload = action.payload as { message?: string };
    const text = payload?.message ?? JSON.stringify(action);
    this.actionMessages.update(msgs => [...msgs, text]);
  }

  private renderWidgets(): void {
    const hosts = this.widgetHosts();
    const keys = this.registeredKeys();

    for (let i = 0; i < keys.length; i++) {
      const container = hosts[i];
      const sampleJson = SAMPLE_DATA[keys[i]];
      if (container && sampleJson) {
        const ref = this.factory.create(keys[i], sampleJson, container);
        if (ref) {
          ref.instance.widgetAction.subscribe((action: WidgetAction) => this.onAction(action));
        }
      }
    }
  }
}
