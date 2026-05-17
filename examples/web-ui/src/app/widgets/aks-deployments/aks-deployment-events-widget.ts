import { Component, ChangeDetectionStrategy, computed, signal } from '@angular/core';
import { BaseWidget, WidgetExpandModalComponent } from '@app/components/widget-core';
import { DiagnosticResponse } from '../shared/diagnostic-response.model';

@Component({
  selector: 'widget-aks-deployment-events',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [WidgetExpandModalComponent],
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-blue-600 to-indigo-600 text-white">
        <i class="fas fa-stream text-sm"></i>
        <span class="font-semibold text-sm">Deployment Events</span>
        @if (!expanded()) {
          <button (click)="isModalOpen.set(true)" class="ml-auto w-6 h-6 flex items-center justify-center rounded-md hover:bg-white/20 transition-colors" title="Expand">
            <i class="fas fa-expand-alt text-xs"></i>
          </button>
        }
      </div>
      <div class="bg-gray-900 p-4 overflow-x-auto" [class.max-h-60]="!expanded()">
        <pre class="text-xs text-gray-300 font-mono whitespace-pre-wrap leading-relaxed">{{ content() }}</pre>
      </div>
    </div>
    @if (isModalOpen()) {
      <widget-expand-modal [toolType]="config().type" [resultJson]="resultJson()" (close)="isModalOpen.set(false)" />
    }
  `,
})
export class AksDeploymentEventsWidget extends BaseWidget<DiagnosticResponse<string>> {
  protected content = computed(() => this.config().data.data);
  protected resultJson = computed(() => JSON.stringify(this.config().data));
  isModalOpen = signal(false);
}
