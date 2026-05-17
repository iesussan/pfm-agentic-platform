import { Component, ChangeDetectionStrategy, computed } from '@angular/core';
import { BaseWidget } from '@app/components/widget-core';
import { AksPodsWidgetData } from './aks-pods.model';

@Component({
  selector: 'widget-aks-pods',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-emerald-600 to-teal-600 text-white">
        <i class="fas fa-dharmachakra text-sm"></i>
        <span class="font-semibold text-sm">AKS Pods</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ pods().length }}</span>
      </div>

      <!-- Table -->
      <div class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead>
            <tr class="border-b border-gray-700 bg-gray-800 text-gray-400 text-xs uppercase tracking-wider">
              <th class="text-left px-4 py-2">Name</th>
              <th class="text-center px-4 py-2">Phase</th>
              <th class="text-center px-4 py-2">IP</th>
              <th class="text-center px-4 py-2">Containers</th>
              <th class="text-center px-4 py-2">Restarts</th>
              <th class="text-center px-4 py-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            @for (pod of pods(); track pod.name) {
              <tr class="border-b border-gray-800 hover:bg-gray-800/50 transition-colors">
                <td class="px-4 py-2.5 font-medium text-gray-200">
                  <div class="flex items-center gap-2">
                    <i class="fas fa-circle text-[8px]" [class]="phaseColor(pod.phase)"></i>
                    {{ pod.name }}
                  </div>
                </td>
                <td class="text-center px-4 py-2.5">
                  @switch (pod.phase) {
                    @case ('Running') {
                      <span class="inline-flex items-center gap-1 text-xs font-medium text-green-700 bg-green-100 px-2 py-0.5 rounded-full">
                        {{ pod.phase }}
                      </span>
                    }
                    @case ('Pending') {
                      <span class="inline-flex items-center gap-1 text-xs font-medium text-amber-700 bg-amber-100 px-2 py-0.5 rounded-full">
                        {{ pod.phase }}
                      </span>
                    }
                    @case ('Failed') {
                      <span class="inline-flex items-center gap-1 text-xs font-medium text-red-700 bg-red-100 px-2 py-0.5 rounded-full">
                        {{ pod.phase }}
                      </span>
                    }
                    @default {
                      <span class="inline-flex items-center gap-1 text-xs font-medium text-gray-300 bg-gray-700 px-2 py-0.5 rounded-full">
                        {{ pod.phase }}
                      </span>
                    }
                  }
                </td>
                <td class="text-center px-4 py-2.5 text-gray-400 font-mono text-xs">{{ pod.ip }}</td>
                <td class="text-center px-4 py-2.5 text-gray-400 font-mono text-xs">{{ pod.containerCount }}</td>
                <td class="text-center px-4 py-2.5">
                  @if (pod.restarts === 0) {
                    <span class="text-gray-400">0</span>
                  } @else {
                    <span class="text-red-600 font-semibold">{{ pod.restarts }}</span>
                  }
                </td>
                <td class="text-center px-4 py-2.5">
                  <div class="flex items-center justify-center gap-1">
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Describe el pod ' + pod.name + ' del namespace ' + namespace() })"
                      class="p-1.5 rounded-lg text-gray-400 hover:text-emerald-600 hover:bg-emerald-900/30 transition-colors" title="Ver detalle">
                      <i class="fas fa-info-circle text-xs"></i>
                    </button>
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Muéstrame los logs del pod ' + pod.name + ' del namespace ' + namespace() })"
                      class="p-1.5 rounded-lg text-gray-400 hover:text-blue-600 hover:bg-blue-900/30 transition-colors" title="Ver logs">
                      <i class="fas fa-file-alt text-xs"></i>
                    </button>
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Muéstrame los eventos del pod ' + pod.name + ' del namespace ' + namespace() })"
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
export class AksPodsWidget extends BaseWidget<AksPodsWidgetData> {
  protected pods = computed(() => this.config().data.data);
  protected namespace = computed(() => this.config().data.namespace);

  protected phaseColor(phase: string): string {
    switch (phase) {
      case 'Running':  return 'text-green-500';
      case 'Pending':  return 'text-amber-500';
      case 'Failed':   return 'text-red-500';
      default:         return 'text-gray-400';
    }
  }
}
