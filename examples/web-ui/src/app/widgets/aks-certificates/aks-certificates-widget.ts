import { Component, ChangeDetectionStrategy, computed } from '@angular/core';
import { BaseWidget } from '@app/components/widget-core';
import { AksCertificatesWidgetData } from './aks-certificates.model';

@Component({
  selector: 'widget-aks-certificates',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="rounded-xl border border-gray-700/50 bg-gray-900 shadow-sm overflow-hidden">
      <!-- Header -->
      <div class="flex items-center gap-2 px-4 py-3 bg-linear-to-r from-rose-600 to-pink-600 text-white">
        <i class="fas fa-shield-alt text-sm"></i>
        <span class="font-semibold text-sm">AKS Certificates</span>
        <span class="ml-auto text-xs bg-white/20 px-2 py-0.5 rounded-full">{{ certificates().length }}</span>
      </div>

      <!-- Table -->
      <div class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead>
            <tr class="border-b border-gray-700 bg-gray-800 text-gray-400 text-xs uppercase tracking-wider">
              <th class="text-left px-4 py-2">Name</th>
              <th class="text-left px-4 py-2">Domains</th>
              <th class="text-left px-4 py-2">Issuer</th>
              <th class="text-center px-4 py-2">Expires</th>
              <th class="text-center px-4 py-2">Status</th>
              <th class="text-center px-4 py-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            @for (cert of certificates(); track cert.name) {
              <tr class="border-b border-gray-800 hover:bg-gray-800/50 transition-colors">
                <td class="px-4 py-2.5 font-medium text-gray-200">
                  <div class="flex items-center gap-2">
                    <i class="fas fa-lock text-rose-400 text-xs"></i>
                    {{ cert.name }}
                  </div>
                </td>
                <td class="px-4 py-2.5">
                  <div class="flex flex-wrap gap-1">
                    @for (domain of cert.domains; track domain) {
                      <span class="inline-flex items-center text-xs font-mono text-gray-300 bg-gray-700 px-2 py-0.5 rounded">
                        {{ domain }}
                      </span>
                    }
                  </div>
                </td>
                <td class="px-4 py-2.5 text-gray-400 text-xs max-w-48 truncate" [title]="cert.issuer">
                  {{ cert.issuer }}
                </td>
                <td class="text-center px-4 py-2.5 text-gray-400 font-mono text-xs">{{ cert.notAfter }}</td>
                <td class="text-center px-4 py-2.5">
                  @if (cert.isExpired) {
                    <span class="inline-flex items-center gap-1 text-xs font-medium text-red-700 bg-red-100 px-2 py-0.5 rounded-full">
                      <i class="fas fa-times-circle text-[10px]"></i> Expired
                    </span>
                  } @else if (cert.daysUntilExpiration <= 30) {
                    <span class="inline-flex items-center gap-1 text-xs font-medium text-amber-700 bg-amber-100 px-2 py-0.5 rounded-full">
                      <i class="fas fa-exclamation-triangle text-[10px]"></i> {{ cert.daysUntilExpiration }}d
                    </span>
                  } @else {
                    <span class="inline-flex items-center gap-1 text-xs font-medium text-green-700 bg-green-100 px-2 py-0.5 rounded-full">
                      <i class="fas fa-check-circle text-[10px]"></i> {{ cert.daysUntilExpiration }}d
                    </span>
                  }
                </td>
                <td class="text-center px-4 py-2.5">
                  <div class="flex items-center justify-center gap-1">
                    <button (click)="onWidgetAction('assistantMessage', { message: 'Describe el certificado ' + cert.name + ' del namespace ' + cert.namespace })"
                      class="p-1.5 rounded-lg text-gray-400 hover:text-rose-600 hover:bg-rose-900/30 transition-colors" title="Ver detalle">
                      <i class="fas fa-info-circle text-xs"></i>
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
export class AksCertificatesWidget extends BaseWidget<AksCertificatesWidgetData> {
  protected certificates = computed(() => this.config().data.data);
}
