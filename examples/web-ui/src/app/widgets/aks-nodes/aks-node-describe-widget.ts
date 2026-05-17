import { Component, ChangeDetectionStrategy, computed, signal } from '@angular/core';
import { BaseWidget, WidgetExpandModalComponent } from '@app/components/widget-core';
import { AksNodeDetailWidgetData } from './aks-nodes.model';

@Component({
  selector: 'widget-aks-node-describe',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [WidgetExpandModalComponent],
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-violet-600 to-purple-600 text-white">
        <i class="fas fa-server text-sm"></i>
        <span class="font-semibold text-sm">Node Detail</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ node().name }}</span>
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
            <span class="text-gray-400 uppercase tracking-wider">Status</span>
            <p class="mt-0.5">
              @if (node().status === 'Ready') {
                <span class="inline-flex items-center gap-1 text-xs font-medium text-green-700 bg-green-100 px-2 py-0.5 rounded-full">
                  <i class="fas fa-check-circle text-[10px]"></i> Ready
                </span>
              } @else {
                <span class="inline-flex items-center gap-1 text-xs font-medium text-red-700 bg-red-100 px-2 py-0.5 rounded-full">
                  <i class="fas fa-times-circle text-[10px]"></i> {{ node().status }}
                </span>
              }
            </p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Roles</span>
            <p class="font-medium text-gray-200 mt-0.5">{{ node().roles.join(', ') }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Kubelet</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ node().kubeletVersion }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Internal IP</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ node().internalIP }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">External IP</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ node().externalIP }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">OS / Arch</span>
            <p class="font-medium text-gray-200 mt-0.5">{{ node().os }}/{{ node().architecture }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Runtime</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ node().containerRuntime }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Kernel</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ node().kernelVersion }}</p>
          </div>
        </div>

        <!-- Resources -->
        <div>
          <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-2">Resources</h4>
          <div class="grid grid-cols-2 gap-3">
            <div class="bg-gray-800 rounded-lg p-3">
              <div class="text-xs text-gray-500 mb-1">CPU</div>
              <div class="flex items-baseline gap-1">
                <span class="text-lg font-bold text-gray-200">{{ node().allocatableCpu }}</span>
                <span class="text-xs text-gray-400">/ {{ node().capacityCpu }}</span>
              </div>
              <div class="text-[10px] text-gray-400 mt-0.5">allocatable / capacity</div>
            </div>
            <div class="bg-gray-800 rounded-lg p-3">
              <div class="text-xs text-gray-500 mb-1">Memory</div>
              <div class="flex items-baseline gap-1">
                <span class="text-lg font-bold text-gray-200">{{ node().allocatableMemory }}</span>
                <span class="text-xs text-gray-400">/ {{ node().capacityMemory }}</span>
              </div>
              <div class="text-[10px] text-gray-400 mt-0.5">allocatable / capacity</div>
            </div>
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

        <!-- Taints -->
        @if (node().taints.length) {
          <div>
            <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-1">Taints</h4>
            <div class="flex flex-wrap gap-1">
              @for (taint of node().taints; track taint) {
                <span class="text-xs font-mono bg-amber-100 text-amber-800 px-2 py-0.5 rounded">{{ taint }}</span>
              }
            </div>
          </div>
        }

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
                @for (cond of node().conditions; track cond.type) {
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
export class AksNodeDescribeWidget extends BaseWidget<AksNodeDetailWidgetData> {
  protected node = computed(() => this.config().data.data);
  protected labelEntries = computed(() => Object.entries(this.node().labels ?? {}));
  protected resultJson = computed(() => JSON.stringify(this.config().data));
  isModalOpen = signal(false);
}
