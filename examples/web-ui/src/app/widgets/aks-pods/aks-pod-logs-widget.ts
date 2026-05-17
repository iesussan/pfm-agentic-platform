import { Component, ChangeDetectionStrategy, computed, signal } from '@angular/core';
import { BaseWidget, WidgetExpandModalComponent } from '@app/components/widget-core';
import { AksPodLogsWidgetData } from './aks-pods.model';

@Component({
  selector: 'widget-aks-pod-logs',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [WidgetExpandModalComponent],
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-gray-700 to-gray-900 text-white">
        <i class="fas fa-terminal text-sm"></i>
        <span class="font-semibold text-sm">Pod Logs</span>
        @if (!expanded()) {
          <button (click)="isModalOpen.set(true)" class="ml-auto w-6 h-6 flex items-center justify-center rounded-md hover:bg-white/20 transition-colors" title="Expand">
            <i class="fas fa-expand-alt text-xs"></i>
          </button>
        }
      </div>
      <div class="bg-gray-950 p-4 overflow-x-auto overflow-y-auto" [class.max-h-96]="!expanded()">
        <pre class="text-xs text-gray-300 font-mono whitespace-pre-wrap leading-relaxed">{{ content() }}</pre>
      </div>
    </div>
    @if (isModalOpen()) {
      <widget-expand-modal [toolType]="config().type" [resultJson]="resultJson()" (close)="isModalOpen.set(false)" />
    }
  `,
})
export class AksPodLogsWidget extends BaseWidget<AksPodLogsWidgetData> {
  protected content = computed(() => {
    const data = this.config().data.data;
    return data.content ?? (typeof data === 'string' ? data : JSON.stringify(data, null, 2));
  });
  protected resultJson = computed(() => JSON.stringify(this.config().data));
  isModalOpen = signal(false);
}
