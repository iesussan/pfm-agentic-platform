import { Component, ChangeDetectionStrategy, computed } from '@angular/core';
import { BaseWidget } from '@app/components/widget-core';
import { AksDeploymentsWidgetData } from './aks-deployments.model';

@Component({
  selector: 'widget-aks-deployments',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-blue-600 to-indigo-600 text-white">
        <i class="fas fa-cubes text-sm"></i>
        <span class="font-semibold text-sm">AKS Deployments</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ deployments().length }}</span>
      </div>

      <!-- Table -->
      <div class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead>
            <tr class="border-b border-gray-700 bg-gray-800 text-gray-400 text-xs uppercase tracking-wider">
              <th class="text-left px-4 py-2">Name</th>
              <th class="text-center px-4 py-2">Available</th>
              <th class="text-center px-4 py-2">Total</th>
              <th class="text-center px-4 py-2">Status</th>
              <th class="text-center px-4 py-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            @for (dep of deployments(); track dep.name) {
              <tr class="border-b border-gray-800 hover:bg-gray-800/50 transition-colors">
                <td class="px-4 py-2.5 font-medium text-gray-200">
                  <div class="flex items-center gap-2">
                    <i class="fas fa-box text-blue-400 text-xs"></i>
                    {{ dep.name }}
                  </div>
                </td>
                <td class="text-center px-4 py-2.5 text-gray-400">{{ dep.availableReplicas }}</td>
                <td class="text-center px-4 py-2.5 text-gray-400">{{ dep.totalReplicas }}</td>
                <td class="text-center px-4 py-2.5">
                  @if (dep.availableReplicas === dep.totalReplicas) {
                    <span class="inline-flex items-center gap-1 text-xs font-medium text-green-700 bg-green-100 px-2 py-0.5 rounded-full">
                      <i class="fas fa-check-circle text-[10px]"></i> Healthy
                    </span>
                  } @else {
                    <span class="inline-flex items-center gap-1 text-xs font-medium text-amber-700 bg-amber-100 px-2 py-0.5 rounded-full">
                      <i class="fas fa-exclamation-triangle text-[10px]"></i> {{ dep.availableReplicas }}/{{ dep.totalReplicas }}
                    </span>
                  }
                </td>
                <td class="text-center px-4 py-2.5">
                  <div class="flex items-center justify-center gap-1">
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Describe el deployment ' + dep.name + ' del namespace ' + namespace() })"
                      class="p-1.5 rounded-lg text-gray-400 hover:text-blue-600 hover:bg-blue-900/30 transition-colors" title="Ver detalle">
                      <i class="fas fa-info-circle text-xs"></i>
                    </button>
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Muéstrame los eventos del deployment ' + dep.name + ' del namespace ' + namespace() })"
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
export class AksDeploymentsWidget extends BaseWidget<AksDeploymentsWidgetData> {
  protected deployments = computed(() => this.config().data.data);
  protected namespace = computed(() => this.config().data.namespace);
}
