import { Component, ChangeDetectionStrategy, computed, signal } from '@angular/core';
import { BaseWidget, WidgetExpandModalComponent } from '@app/components/widget-core';
import { AksServiceDetailWidgetData } from './aks-services.model';

@Component({
  selector: 'widget-aks-service-describe',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [WidgetExpandModalComponent],
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-cyan-600 to-sky-600 text-white">
        <i class="fas fa-network-wired text-sm"></i>
        <span class="font-semibold text-sm">Service Detail</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ svc().name }}</span>
        @if (!expanded()) {
          <button (click)="isModalOpen.set(true)" class="w-6 h-6 flex items-center justify-center rounded-md hover:bg-white/20 transition-colors" title="Expand">
            <i class="fas fa-expand-alt text-xs"></i>
          </button>
        }
      </div>

      <div class="p-4 space-y-4">
        <!-- Overview -->
        <div class="grid grid-cols-2 md:grid-cols-3 gap-3">
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Namespace</span>
            <p class="font-medium text-gray-200 mt-0.5">{{ svc().namespace }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Type</span>
            <p class="mt-0.5">
              @switch (svc().type) {
                @case ('LoadBalancer') {
                  <span class="inline-flex items-center text-xs font-medium text-blue-700 bg-blue-100 px-2 py-0.5 rounded-full">{{ svc().type }}</span>
                }
                @case ('NodePort') {
                  <span class="inline-flex items-center text-xs font-medium text-purple-700 bg-purple-100 px-2 py-0.5 rounded-full">{{ svc().type }}</span>
                }
                @default {
                  <span class="inline-flex items-center text-xs font-medium text-gray-300 bg-gray-700 px-2 py-0.5 rounded-full">{{ svc().type }}</span>
                }
              }
            </p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Cluster IP</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ svc().clusterIP }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">External IPs</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ svc().externalIPs.length ? svc().externalIPs.join(', ') : 'N/A' }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Session Affinity</span>
            <p class="font-medium text-gray-200 mt-0.5">{{ svc().sessionAffinity }}</p>
          </div>
        </div>

        <!-- Ports -->
        <div>
          <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-2">Ports</h4>
          <div class="overflow-x-auto">
            <table class="w-full text-sm">
              <thead>
                <tr class="border-b border-gray-700 bg-gray-800 text-gray-400 text-xs uppercase tracking-wider">
                  <th class="text-left px-3 py-1.5">Name</th>
                  <th class="text-center px-3 py-1.5">Port</th>
                  <th class="text-center px-3 py-1.5">Target</th>
                  <th class="text-center px-3 py-1.5">Node Port</th>
                  <th class="text-center px-3 py-1.5">Protocol</th>
                </tr>
              </thead>
              <tbody>
                @for (p of svc().ports; track p.name) {
                  <tr class="border-b border-gray-800">
                    <td class="px-3 py-1.5 font-medium text-gray-200">{{ p.name }}</td>
                    <td class="text-center px-3 py-1.5 font-mono text-gray-400">{{ p.port }}</td>
                    <td class="text-center px-3 py-1.5 font-mono text-gray-400">{{ p.targetPort }}</td>
                    <td class="text-center px-3 py-1.5 font-mono text-gray-400">{{ p.nodePort || '—' }}</td>
                    <td class="text-center px-3 py-1.5 text-gray-400">{{ p.protocol }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </div>

        <!-- Selector -->
        @if (selectorEntries().length) {
          <div>
            <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-1">Selector</h4>
            <div class="flex flex-wrap gap-1">
              @for (entry of selectorEntries(); track entry[0]) {
                <span class="text-xs font-mono bg-cyan-900/30 text-cyan-300 px-2 py-0.5 rounded">{{ entry[0] }}={{ entry[1] }}</span>
              }
            </div>
          </div>
        }

        <!-- Labels -->
        @if (labelEntries().length) {
          <div>
            <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-1">Labels</h4>
            <div class="flex flex-wrap gap-1">
              @for (entry of labelEntries(); track entry[0]) {
                <span class="text-xs font-mono bg-gray-700 text-gray-300 px-2 py-0.5 rounded">{{ entry[0] }}={{ entry[1] }}</span>
              }
            </div>
          </div>
        }
      </div>
    </div>
    @if (isModalOpen()) {
      <widget-expand-modal [toolType]="config().type" [resultJson]="resultJson()" (close)="isModalOpen.set(false)" />
    }
  `,
})
export class AksServiceDescribeWidget extends BaseWidget<AksServiceDetailWidgetData> {
  protected svc = computed(() => this.config().data.data);
  protected labelEntries = computed(() => Object.entries(this.svc().labels ?? {}));
  protected selectorEntries = computed(() => Object.entries(this.svc().selector ?? {}));
  protected resultJson = computed(() => JSON.stringify(this.config().data));
  isModalOpen = signal(false);
}
