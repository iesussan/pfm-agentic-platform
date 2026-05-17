import { Component, ChangeDetectionStrategy, computed, signal } from '@angular/core';
import { BaseWidget, WidgetExpandModalComponent } from '@app/components/widget-core';
import { AksDeploymentDetailWidgetData } from './aks-deployments.model';

@Component({
  selector: 'widget-aks-deployment-describe',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [WidgetExpandModalComponent],
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-blue-600 to-indigo-600 text-white">
        <i class="fas fa-cubes text-sm"></i>
        <span class="font-semibold text-sm">Deployment Detail</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ dep().name }}</span>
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
            <p class="font-medium text-gray-200 mt-0.5">{{ dep().namespace }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Strategy</span>
            <p class="font-medium text-gray-200 mt-0.5">{{ dep().strategy }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Status</span>
            <p class="mt-0.5">
              @if (dep().availableReplicas === dep().totalReplicas) {
                <span class="inline-flex items-center gap-1 text-xs font-medium text-green-700 bg-green-100 px-2 py-0.5 rounded-full">
                  <i class="fas fa-check-circle text-[10px]"></i> Healthy
                </span>
              } @else {
                <span class="inline-flex items-center gap-1 text-xs font-medium text-amber-700 bg-amber-100 px-2 py-0.5 rounded-full">
                  <i class="fas fa-exclamation-triangle text-[10px]"></i> Degraded
                </span>
              }
            </p>
          </div>
        </div>

        <!-- Replicas -->
        <div>
          <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-2">Replicas</h4>
          <div class="grid grid-cols-4 gap-2">
            @for (r of replicaStats(); track r.label) {
              <div class="bg-gray-800 rounded-lg p-2 text-center">
                <div class="text-lg font-bold text-gray-200">{{ r.value }}</div>
                <div class="text-[10px] text-gray-500 uppercase">{{ r.label }}</div>
              </div>
            }
          </div>
        </div>

        <!-- Labels & Selector -->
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

        @if (selectorEntries().length) {
          <div>
            <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-1">Selector</h4>
            <div class="flex flex-wrap gap-1">
              @for (entry of selectorEntries(); track entry[0]) {
                <span class="text-xs font-mono bg-blue-50 text-blue-700 px-2 py-0.5 rounded">{{ entry[0] }}={{ entry[1] }}</span>
              }
            </div>
          </div>
        }

        <!-- Containers -->
        <div>
          <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-2">Containers</h4>
          <div class="overflow-x-auto">
            <table class="w-full text-sm">
              <thead>
                <tr class="border-b border-gray-700 bg-gray-800 text-gray-400 text-xs uppercase tracking-wider">
                  <th class="text-left px-3 py-1.5">Name</th>
                  <th class="text-left px-3 py-1.5">Image</th>
                  <th class="text-left px-3 py-1.5">Ports</th>
                </tr>
              </thead>
              <tbody>
                @for (c of dep().containers; track c.name) {
                  <tr class="border-b border-gray-800">
                    <td class="px-3 py-1.5 font-medium text-gray-200">{{ c.name }}</td>
                    <td class="px-3 py-1.5 font-mono text-xs text-gray-400 max-w-60 truncate" [title]="c.image">{{ c.image }}</td>
                    <td class="px-3 py-1.5 text-gray-400 text-xs">{{ c.ports.join(', ') }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </div>

        <!-- Conditions -->
        <div>
          <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-2">Conditions</h4>
          <div class="overflow-x-auto">
            <table class="w-full text-sm">
              <thead>
                <tr class="border-b border-gray-700 bg-gray-800 text-gray-400 text-xs uppercase tracking-wider">
                  <th class="text-left px-3 py-1.5">Type</th>
                  <th class="text-center px-3 py-1.5">Status</th>
                  <th class="text-left px-3 py-1.5">Reason</th>
                  <th class="text-left px-3 py-1.5">Message</th>
                </tr>
              </thead>
              <tbody>
                @for (cond of dep().conditions; track cond.type) {
                  <tr class="border-b border-gray-800">
                    <td class="px-3 py-1.5 font-medium text-gray-200">{{ cond.type }}</td>
                    <td class="text-center px-3 py-1.5">
                      @if (cond.status === 'True') {
                        <span class="text-xs font-medium text-green-700 bg-green-100 px-2 py-0.5 rounded-full">True</span>
                      } @else {
                        <span class="text-xs font-medium text-red-700 bg-red-100 px-2 py-0.5 rounded-full">{{ cond.status }}</span>
                      }
                    </td>
                    <td class="px-3 py-1.5 text-gray-400 text-xs">{{ cond.reason }}</td>
                    <td class="px-3 py-1.5 text-gray-500 text-xs">{{ cond.message }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
    @if (isModalOpen()) {
      <widget-expand-modal [toolType]="config().type" [resultJson]="resultJson()" (close)="isModalOpen.set(false)" />
    }
  `,
})
export class AksDeploymentDescribeWidget extends BaseWidget<AksDeploymentDetailWidgetData> {
  protected dep = computed(() => this.config().data.data);
  protected labelEntries = computed(() => Object.entries(this.dep().labels ?? {}));
  protected selectorEntries = computed(() => Object.entries(this.dep().selector ?? {}));
  protected resultJson = computed(() => JSON.stringify(this.config().data));
  isModalOpen = signal(false);
  protected replicaStats = computed(() => {
    const d = this.dep();
    return [
      { label: 'Total', value: d.totalReplicas },
      { label: 'Available', value: d.availableReplicas },
      { label: 'Ready', value: d.readyReplicas },
      { label: 'Updated', value: d.updatedReplicas },
    ];
  });
}
