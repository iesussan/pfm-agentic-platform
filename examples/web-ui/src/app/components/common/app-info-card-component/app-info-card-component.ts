import { Component, input } from '@angular/core';

@Component({
  selector: 'app-info-card-component',
  imports: [],
  templateUrl: './app-info-card-component.html',
})
export class InfoCardComponent {
  message = input<string>('');
}
