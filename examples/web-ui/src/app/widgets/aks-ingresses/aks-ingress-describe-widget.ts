import { Component, ChangeDetectionStrategy, computed, signal } from '@angular/core';
import { BaseWidget, WidgetExpandModalComponent } from '@app/components/widget-core';
import { AksIngressDetailWidgetData } from './aks-ingresses.model';

@Component({
  selector: 'widget-aks-ingress-describe',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [WidgetExpandModalComponent],
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-orange-500 to-amber-500 text-white">
        <i class="fas fa-globe text-sm"></i>
        <span class="font-semibold text-sm">Ingress Detail</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ ing().name }}</span>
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
            <p class="font-medium text-gray-200 mt-0.5">{{ ing().namespace }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Class</span>
            <p class="mt-0.5">
              <span class="inline-flex items-center text-xs font-medium text-orange-700 bg-orange-100 px-2 py-0.5 rounded-full">{{ ing().ingressClassName }}</span>
            </p>
          </div>
        </div>

        <!-- Rules -->
        <div>
          <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-2">Rules</h4>
          @for (rule of ing().rules; track rule.host) {
            <div class="mb-3 rounded-lg border border-gray-700 overflow-hidden">
              <div class="bg-gray-800 px-3 py-1.5 text-xs font-mono font-medium text-gray-300">
                <i class="fas fa-globe text-orange-400 mr-1"></i> {{ rule.host }}
              </div>
              <table class="w-full text-sm">
                <thead>
                  <tr class="border-b border-gray-700 text-gray-500 text-xs uppercase tracking-wider">
                    <th class="text-left px-3 py-1">Path</th>
                    <th class="text-center px-3 py-1">Type</th>
                    <th class="text-left px-3 py-1">Service</th>
                    <th class="text-center px-3 py-1">Port</th>
                  </tr>
                </thead>
                <tbody>
                  @for (p of rule.paths; track p.path) {
                    <tr class="border-b border-gray-800">
                      <td class="px-3 py-1.5 font-mono text-gray-200">{{ p.path }}</td>
                      <td class="text-center px-3 py-1.5 text-gray-400 text-xs">{{ p.pathType }}</td>
                      <td class="px-3 py-1.5 font-medium text-gray-200">{{ p.serviceName }}</td>
                      <td class="text-center px-3 py-1.5 font-mono text-gray-400">{{ p.servicePort }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </div>

        <!-- TLS -->
        @if (ing().tls.length) {
          <div>
            <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-2">TLS</h4>
            @for (tls of ing().tls; track tls.secretName) {
              <div class="flex items-center gap-2 text-xs mb-1">
                <i class="fas fa-lock text-green-500"></i>
                <span class="font-mono text-gray-300">{{ tls.secretName }}</span>
                <span class="text-gray-400">→</span>
                @for (h of tls.hosts; track h) {
                  <span class="font-mono bg-green-50 text-green-700 px-2 py-0.5 rounded">{{ h }}</span>
                }
              </div>
            }
          </div>
        }

        <!-- Annotations -->
        @if (annotationEntries().length) {
          <div>
            <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-1">Annotations</h4>
            <div class="space-y-0.5">
              @for (entry of annotationEntries(); track entry[0]) {
                <div class="text-xs font-mono">
                  <span class="text-gray-500">{{ entry[0] }}:</span>
                  <span class="text-gray-200 ml-1">{{ entry[1] }}</span>
                </div>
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
export class AksIngressDescribeWidget extends BaseWidget<AksIngressDetailWidgetData> {
  protected ing = computed(() => this.config().data.data);
  protected labelEntries = computed(() => Object.entries(this.ing().labels ?? {}));
  protected annotationEntries = computed(() => Object.entries(this.ing().annotations ?? {}));
  protected resultJson = computed(() => JSON.stringify(this.config().data));
  isModalOpen = signal(false);
}
