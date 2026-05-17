import { EnvironmentProviders, inject, makeEnvironmentProviders, provideAppInitializer } from '@angular/core';
import { WidgetRegistry } from '@app/components/widget-core';
import { AksCertificateDescribeWidget } from './aks-certificates/aks-certificate-describe-widget';
import { AksCertificatesWidget } from './aks-certificates/aks-certificates-widget';
import { AksDeploymentDescribeWidget } from './aks-deployments/aks-deployment-describe-widget';
import { AksDeploymentEventsWidget } from './aks-deployments/aks-deployment-events-widget';
import { AksDeploymentsWidget } from './aks-deployments/aks-deployments-widget';
import { AksIngressDescribeWidget } from './aks-ingresses/aks-ingress-describe-widget';
import { AksIngressEventsWidget } from './aks-ingresses/aks-ingress-events-widget';
import { AksIngressesWidget } from './aks-ingresses/aks-ingresses-widget';
import { AksNodeDescribeWidget } from './aks-nodes/aks-node-describe-widget';
import { AksNodeEventsWidget } from './aks-nodes/aks-node-events-widget';
import { AksNodesWidget } from './aks-nodes/aks-nodes-widget';
import { AksPodDescribeWidget } from './aks-pods/aks-pod-describe-widget';
import { AksPodEventsWidget } from './aks-pods/aks-pod-events-widget';
import { AksPodLogsWidget } from './aks-pods/aks-pod-logs-widget';
import { AksPodsWidget } from './aks-pods/aks-pods-widget';
import { AksServiceDescribeWidget } from './aks-services/aks-service-describe-widget';
import { AksServiceEventsWidget } from './aks-services/aks-service-events-widget';
import { AksServicesWidget } from './aks-services/aks-services-widget';

/**
 * Registers all concrete widgets in the WidgetRegistry.
 * Call `provideWidgets()` inside the app providers array.
 */
export function provideWidgets(): EnvironmentProviders {
  return makeEnvironmentProviders([
    provideAppInitializer(() => {
      const registry = inject(WidgetRegistry);

      // Pods
      registry.register('listPodsWidget', AksPodsWidget);
      registry.register('describePodWidget', AksPodDescribeWidget);
      registry.register('getPodLogsWidget', AksPodLogsWidget);
      registry.register('getPodEventsWidget', AksPodEventsWidget);

      // Nodes
      registry.register('listNodesWidget', AksNodesWidget);
      registry.register('describeNodeWidget', AksNodeDescribeWidget);
      registry.register('getNodeEventsWidget', AksNodeEventsWidget);

      // Deployments
      registry.register('listDeploymentsWidget', AksDeploymentsWidget);
      registry.register('describeDeploymentWidget', AksDeploymentDescribeWidget);
      registry.register('getDeploymentEventsWidget', AksDeploymentEventsWidget);

      // Services
      registry.register('listServicesWidget', AksServicesWidget);
      registry.register('describeServiceWidget', AksServiceDescribeWidget);
      registry.register('getServiceEventsWidget', AksServiceEventsWidget);

      // Ingresses
      registry.register('listIngressesWidget', AksIngressesWidget);
      registry.register('describeIngressWidget', AksIngressDescribeWidget);
      registry.register('getIngressEventsWidget', AksIngressEventsWidget);

      // Certificates
      registry.register('listCertificatesWidget', AksCertificatesWidget);
      registry.register('describeCertificateWidget', AksCertificateDescribeWidget);
    }),
  ]);
}
