import { Component, ChangeDetectionStrategy, input, output } from '@angular/core';

@Component({
  selector: 'app-error-card',
  imports: [],
  templateUrl: './app-error-card-component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class AppErrorCard {
  title = input($localize`:@@error-card-title:Error al cargar el contenido`);
  description = input($localize`:@@error-card-description:No se pudo cargar el contenido. Verifica tu conexión a internet e inténtalo de nuevo.`);
  retry = output<void>();
}
