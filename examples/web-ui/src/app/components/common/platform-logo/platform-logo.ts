import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'app-platform-logo',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <svg [class]="sizeClass()" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
      <!-- Central hub (agent brain) -->
      <circle cx="32" cy="28" r="8" stroke="currentColor" stroke-width="2.5" fill="currentColor" fill-opacity="0.15"/>
      <circle cx="32" cy="28" r="3" fill="currentColor"/>
      <!-- Connection lines to satellite nodes -->
      <line x1="26" y1="23" x2="16" y2="14" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" opacity="0.7"/>
      <line x1="38" y1="23" x2="48" y2="14" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" opacity="0.7"/>
      <line x1="26" y1="33" x2="14" y2="40" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" opacity="0.7"/>
      <line x1="38" y1="33" x2="50" y2="40" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" opacity="0.7"/>
      <!-- Satellite agent nodes -->
      <circle cx="14" cy="12" r="4" stroke="currentColor" stroke-width="1.5" fill="currentColor" fill-opacity="0.2"/>
      <circle cx="14" cy="12" r="1.5" fill="currentColor"/>
      <circle cx="50" cy="12" r="4" stroke="currentColor" stroke-width="1.5" fill="currentColor" fill-opacity="0.2"/>
      <circle cx="50" cy="12" r="1.5" fill="currentColor"/>
      <circle cx="12" cy="42" r="4" stroke="currentColor" stroke-width="1.5" fill="currentColor" fill-opacity="0.2"/>
      <circle cx="12" cy="42" r="1.5" fill="currentColor"/>
      <circle cx="52" cy="42" r="4" stroke="currentColor" stroke-width="1.5" fill="currentColor" fill-opacity="0.2"/>
      <circle cx="52" cy="42" r="1.5" fill="currentColor"/>
      <!-- Platform base layers -->
      <rect x="10" y="52" rx="2" ry="2" width="44" height="4" fill="currentColor" fill-opacity="0.5"/>
      <rect x="16" y="56" rx="1" ry="1" width="32" height="3" fill="currentColor" fill-opacity="0.3"/>
      <rect x="22" y="59" rx="1" ry="1" width="20" height="2.5" fill="currentColor" fill-opacity="0.15"/>
    </svg>
  `,
  host: { class: 'inline-flex' }
})
export class PlatformLogoComponent {
  sizeClass = input('w-8 h-8');
}
