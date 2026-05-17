import { Component, ChangeDetectionStrategy, computed, signal } from '@angular/core';
import { BaseWidget, WidgetExpandModalComponent } from '@app/components/widget-core';
import { AksCertificateDetailWidgetData } from './aks-certificates.model';

@Component({
  selector: 'widget-aks-certificate-describe',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [WidgetExpandModalComponent],
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-rose-600 to-pink-600 text-white">
        <i class="fas fa-shield-alt text-sm"></i>
        <span class="font-semibold text-sm">Certificate Detail</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ cert().name }}</span>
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
            <p class="font-medium text-gray-200 mt-0.5">{{ cert().namespace }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Type</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ cert().type }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Status</span>
            <p class="mt-0.5">
              @if (cert().isExpired) {
                <span class="inline-flex items-center gap-1 text-xs font-medium text-red-700 bg-red-100 px-2 py-0.5 rounded-full">
                  <i class="fas fa-times-circle text-[10px]"></i> Expired
                </span>
              } @else if (cert().daysUntilExpiration <= 30) {
                <span class="inline-flex items-center gap-1 text-xs font-medium text-amber-700 bg-amber-100 px-2 py-0.5 rounded-full">
                  <i class="fas fa-exclamation-triangle text-[10px]"></i> {{ cert().daysUntilExpiration }}d left
                </span>
              } @else {
                <span class="inline-flex items-center gap-1 text-xs font-medium text-green-700 bg-green-100 px-2 py-0.5 rounded-full">
                  <i class="fas fa-check-circle text-[10px]"></i> {{ cert().daysUntilExpiration }}d left
                </span>
              }
            </p>
          </div>
        </div>

        <!-- Certificate info -->
        <div class="grid grid-cols-2 gap-3">
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Subject</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ cert().subject }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Issuer</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ cert().issuer }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Not Before</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ cert().notBefore }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Not After</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ cert().notAfter }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Serial Number</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ cert().serialNumber }}</p>
          </div>
          <div class="text-xs">
            <span class="text-gray-400 uppercase tracking-wider">Signature Algorithm</span>
            <p class="font-mono font-medium text-gray-200 mt-0.5">{{ cert().signatureAlgorithm }}</p>
          </div>
        </div>

        <!-- Domains -->
        <div>
          <h4 class="text-xs text-gray-400 uppercase tracking-wider mb-1">Domains (SANs)</h4>
          <div class="flex flex-wrap gap-1">
            @for (domain of cert().domains; track domain) {
              <span class="text-xs font-mono bg-rose-900/30 text-rose-700 px-2 py-0.5 rounded">{{ domain }}</span>
            }
          </div>
        </div>

        <!-- Parse error -->
        @if (cert().parseError) {
          <div class="bg-red-50 border border-red-200 rounded-lg p-3">
            <div class="flex items-center gap-2 text-red-700 text-xs font-medium">
              <i class="fas fa-exclamation-circle"></i>
              Parse Error
            </div>
            <p class="text-xs text-red-600 mt-1">{{ cert().errorMessage }}</p>
          </div>
        }
      </div>
    </div>
    @if (isModalOpen()) {
      <widget-expand-modal [toolType]="config().type" [resultJson]="resultJson()" (close)="isModalOpen.set(false)" />
    }
  `,
})
export class AksCertificateDescribeWidget extends BaseWidget<AksCertificateDetailWidgetData> {
  protected cert = computed(() => this.config().data.data);
  protected resultJson = computed(() => JSON.stringify(this.config().data));
  isModalOpen = signal(false);
}
