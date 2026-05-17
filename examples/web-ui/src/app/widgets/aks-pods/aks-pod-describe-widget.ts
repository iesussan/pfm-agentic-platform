import { Component, ChangeDetectionStrategy, computed, signal } from '@angular/core';
import { BaseWidget, WidgetExpandModalComponent } from '@app/components/widget-core';
import { AksPodDetailWidgetData } from './aks-pods.model';

@Component({
  selector: 'widget-aks-pod-describe',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [WidgetExpandModalComponent],
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-emerald-600 to-teal-600 text-white">
        <i class="fas fa-dharmachakra text-sm"></i>
        <span class="font-semibold text-sm">Pod Detail</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ pod().name }}</span>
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
            <p class="font-medium text-gray-200 mt-0.5">{{ pod().namespace }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Phase</span>
            <p class="mt-0.5">
              @if (pod().phase === 'Running') {
                <span class="inline-flex items-center gap-1 text-xs font-medium text-green-700 bg-green-100 px-2 py-0.5 rounded-full">{{ pod().phase }}</span>
              } @else if (pod().phase === 'Failed') {
                <span class="inline-flex items-center gap-1 text-xs font-medium text-red-700 bg-red-100 px-2 py-0.5 rounded-full">{{ pod().phase }}</span>
              } @else {
                <span class="inline-flex items-center gap-1 text-xs font-medium text-amber-700 bg-amber-100 px-2 py-0.5 rounded-full">{{ pod().phase }}</span>
              }
            </p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">IP</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ pod().ip }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Node</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5 truncate" [title]="pod().nodeName">{{ pod().nodeName }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Service Account</span>
            <p class="font-medium text-gray-200 mt-0.5">{{ pod().serviceAccount }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Start Time</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ pod().startTime }}</p>
          </div>
        </div>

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

        <!-- Containers -->
        <div>
          <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-2">Containers</h4>
          <div class="overflow-x-auto">
            <table class="w-full text-sm">
              <thead>
                <tr class="border-b border-gray-700 bg-gray-800 text-gray-400 text-xs uppercase tracking-wider">
                  <th class="text-left px-3 py-1.5">Name</th>
                  <th class="text-left px-3 py-1.5">Image</th>
                  <th class="text-center px-3 py-1.5">Ready</th>
                  <th class="text-center px-3 py-1.5">Restarts</th>
                  <th class="text-center px-3 py-1.5">State</th>
                </tr>
              </thead>
              <tbody>
                @for (c of pod().containers; track c.name) {
                  <tr class="border-b border-gray-800">
                    <td class="px-3 py-1.5 font-medium text-gray-200">{{ c.name }}</td>
                    <td class="px-3 py-1.5 font-mono text-xs text-gray-400 max-w-60 truncate" [title]="c.image">{{ c.image }}</td>
                    <td class="text-center px-3 py-1.5">
                      @if (c.ready) {
                        <i class="fas fa-check-circle text-green-500 text-xs"></i>
                      } @else {
                        <i class="fas fa-times-circle text-red-500 text-xs"></i>
                      }
                    </td>
                    <td class="text-center px-3 py-1.5">
                      @if (c.restarts === 0) {
                        <span class="text-gray-400">0</span>
                      } @else {
                        <span class="text-red-600 font-semibold">{{ c.restarts }}</span>
                      }
                    </td>
                    <td class="text-center px-3 py-1.5">
                      <span class="text-xs font-medium text-gray-300 bg-gray-700 px-2 py-0.5 rounded-full">{{ c.state }}</span>
                    </td>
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
                </tr>
              </thead>
              <tbody>
                @for (cond of pod().conditions; track cond.type) {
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
export class AksPodDescribeWidget extends BaseWidget<AksPodDetailWidgetData> {
  protected pod = computed(() => this.config().data.data);
  protected labelEntries = computed(() => Object.entries(this.pod().labels ?? {}));
  protected resultJson = computed(() => JSON.stringify(this.config().data));
  isModalOpen = signal(false);
}
