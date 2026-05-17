import { Component, ChangeDetectionStrategy, computed } from '@angular/core';
import { BaseWidget } from '@app/components/widget-core';
import { AksNodesWidgetData } from './aks-nodes.model';

@Component({
  selector: 'widget-aks-nodes',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-violet-600 to-purple-600 text-white">
        <i class="fas fa-server text-sm"></i>
        <span class="font-semibold text-sm">AKS Nodes</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ nodes().length }}</span>
      </div>

      <!-- Table -->
      <div class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead>
            <tr class="border-b border-gray-700 bg-gray-800 text-gray-400 text-xs uppercase tracking-wider">
              <th class="text-left px-4 py-2">Name</th>
              <th class="text-center px-4 py-2">Status</th>
              <th class="text-center px-4 py-2">Roles</th>
              <th class="text-center px-4 py-2">Version</th>
              <th class="text-center px-4 py-2">IP</th>
              <th class="text-center px-4 py-2">OS / Arch</th>
              <th class="text-center px-4 py-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            @for (node of nodes(); track node.name) {
              <tr class="border-b border-gray-800 hover:bg-gray-800/50 transition-colors">
                <td class="px-4 py-2.5 font-medium text-gray-200">
                  <div class="flex items-center gap-2">
                    <i class="fas fa-hdd text-violet-400 text-xs"></i>
                    {{ node.name }}
                  </div>
                </td>
                <td class="text-center px-4 py-2.5">
                  @if (node.status === 'Ready') {
                    <span class="inline-flex items-center gap-1 text-xs font-medium text-green-700 bg-green-100 px-2 py-0.5 rounded-full">
                      <i class="fas fa-check-circle text-[10px]"></i> Ready
                    </span>
                  } @else {
                    <span class="inline-flex items-center gap-1 text-xs font-medium text-red-700 bg-red-100 px-2 py-0.5 rounded-full">
                      <i class="fas fa-times-circle text-[10px]"></i> {{ node.status }}
                    </span>
                  }
                </td>
                <td class="text-center px-4 py-2.5 text-gray-400 text-xs">{{ node.roles.join(', ') }}</td>
                <td class="text-center px-4 py-2.5 text-gray-400 font-mono text-xs">{{ node.kubeletVersion }}</td>
                <td class="text-center px-4 py-2.5 text-gray-400 font-mono text-xs">{{ node.internalIP }}</td>
                <td class="text-center px-4 py-2.5 text-gray-400 text-xs">{{ node.os }}/{{ node.architecture }}</td>
                <td class="text-center px-4 py-2.5">
                  <div class="flex items-center justify-center gap-1">
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Describe el nodo ' + node.name })"
                      class="p-1.5 rounded-lg text-gray-400 hover:text-violet-600 hover:bg-violet-900/30 transition-colors" title="Ver detalle">
                      <i class="fas fa-info-circle text-xs"></i>
                    </button>
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Muéstrame los eventos del nodo ' + node.name })"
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
export class AksNodesWidget extends BaseWidget<AksNodesWidgetData> {
  protected nodes = computed(() => this.config().data.data);
}
