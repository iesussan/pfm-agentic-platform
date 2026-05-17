import { Component, ChangeDetectionStrategy, computed } from '@angular/core';
import { BaseWidget } from '@app/components/widget-core';
import { AksIngressesWidgetData } from './aks-ingresses.model';

@Component({
  selector: 'widget-aks-ingresses',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-orange-500 to-amber-500 text-white">
        <i class="fas fa-globe text-sm"></i>
        <span class="font-semibold text-sm">AKS Ingresses</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ ingresses().length }}</span>
      </div>

      <!-- Table -->
      <div class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead>
            <tr class="border-b border-gray-700 bg-gray-800 text-gray-400 text-xs uppercase tracking-wider">
              <th class="text-left px-4 py-2">Name</th>
              <th class="text-center px-4 py-2">Class</th>
              <th class="text-left px-4 py-2">Hosts</th>
              <th class="text-center px-4 py-2">Address</th>
              <th class="text-center px-4 py-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            @for (ing of ingresses(); track ing.name) {
              <tr class="border-b border-gray-800 hover:bg-gray-800/50 transition-colors">
                <td class="px-4 py-2.5 font-medium text-gray-200">
                  <div class="flex items-center gap-2">
                    <i class="fas fa-route text-orange-400 text-xs"></i>
                    {{ ing.name }}
                  </div>
                </td>
                <td class="text-center px-4 py-2.5">
                  <span class="inline-flex items-center text-xs font-medium text-orange-700 bg-orange-100 px-2 py-0.5 rounded-full">
                    {{ ing.ingressClassName }}
                  </span>
                </td>
                <td class="px-4 py-2.5">
                  <div class="flex flex-wrap gap-1">
                    @for (host of ing.hosts; track host) {
                      <span class="inline-flex items-center text-xs font-mono text-gray-300 bg-gray-700 px-2 py-0.5 rounded">
                        {{ host }}
                      </span>
                    }
                  </div>
                </td>
                <td class="text-center px-4 py-2.5 text-gray-400 font-mono text-xs">{{ ing.address }}</td>
                <td class="text-center px-4 py-2.5">
                  <div class="flex items-center justify-center gap-1">
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Describe el ingress ' + ing.name + ' del namespace ' + namespace() })"
                      class="p-1.5 rounded-lg text-gray-400 hover:text-orange-600 hover:bg-orange-50 transition-colors" title="Ver detalle">
                      <i class="fas fa-info-circle text-xs"></i>
                    </button>
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Muéstrame los eventos del ingress ' + ing.name + ' del namespace ' + namespace() })"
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
export class AksIngressesWidget extends BaseWidget<AksIngressesWidgetData> {
  protected ingresses = computed(() => this.config().data.data);
  protected namespace = computed(() => this.config().data.namespace);
}
