import { Component, ChangeDetectionStrategy, computed } from '@angular/core';
import { BaseWidget } from '@app/components/widget-core';
import { AksServicesWidgetData } from './aks-services.model';

@Component({
  selector: 'widget-aks-services',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-cyan-600 to-sky-600 text-white">
        <i class="fas fa-network-wired text-sm"></i>
        <span class="font-semibold text-sm">AKS Services</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ services().length }}</span>
      </div>

      <!-- Table -->
      <div class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead>
            <tr class="border-b border-gray-700 bg-gray-800 text-gray-400 text-xs uppercase tracking-wider">
              <th class="text-left px-4 py-2">Name</th>
              <th class="text-center px-4 py-2">Type</th>
              <th class="text-center px-4 py-2">Cluster IP</th>
              <th class="text-center px-4 py-2">External IP</th>
              <th class="text-center px-4 py-2">Ports</th>
              <th class="text-center px-4 py-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            @for (svc of services(); track svc.name) {
              <tr class="border-b border-gray-800 hover:bg-gray-800/50 transition-colors">
                <td class="px-4 py-2.5 font-medium text-gray-200">
                  <div class="flex items-center gap-2">
                    <i class="fas fa-plug text-cyan-400 text-xs"></i>
                    {{ svc.name }}
                  </div>
                </td>
                <td class="text-center px-4 py-2.5">
                  @switch (svc.type) {
                    @case ('LoadBalancer') {
                      <span class="inline-flex items-center text-xs font-medium text-blue-700 bg-blue-100 px-2 py-0.5 rounded-full">
                        {{ svc.type }}
                      </span>
                    }
                    @case ('NodePort') {
                      <span class="inline-flex items-center text-xs font-medium text-purple-700 bg-purple-100 px-2 py-0.5 rounded-full">
                        {{ svc.type }}
                      </span>
                    }
                    @default {
                      <span class="inline-flex items-center text-xs font-medium text-gray-300 bg-gray-700 px-2 py-0.5 rounded-full">
                        {{ svc.type }}
                      </span>
                    }
                  }
                </td>
                <td class="text-center px-4 py-2.5 text-gray-400 font-mono text-xs">{{ svc.clusterIP }}</td>
                <td class="text-center px-4 py-2.5 font-mono text-xs">
                  @if (!svc.externalIP) {
                    <span class="text-gray-400">N/A</span>
                  } @else {
                    <span class="text-green-600">{{ svc.externalIP }}</span>
                  }
                </td>
                <td class="text-center px-4 py-2.5 text-gray-400 font-mono text-xs">{{ svc.ports }}</td>
                <td class="text-center px-4 py-2.5">
                  <div class="flex items-center justify-center gap-1">
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Describe el servicio ' + svc.name + ' del namespace ' + namespace() })"
                      class="p-1.5 rounded-lg text-gray-400 hover:text-cyan-600 hover:bg-cyan-900/30 transition-colors" title="Ver detalle">
                      <i class="fas fa-info-circle text-xs"></i>
                    </button>
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Muéstrame los eventos del servicio ' + svc.name + ' del namespace ' + namespace() })"
                      class="p-1.5 rounded-lg text-gray-400 hover:text-amber-600 hover:bg-amber-900/30 transition-colors" title="Ver eventos">
                      <i class="fas fa-stream text-xs"></i>
                    </button>
                  </div>
                </td>
              </tr>
            }
          </tbody>
        </table>
      </div>
    </div>
  `,
})
export class AksServicesWidget extends BaseWidget<AksServicesWidgetData> {
  protected services = computed(() => this.config().data.data);
  protected namespace = computed(() => this.config().data.namespace);
}
