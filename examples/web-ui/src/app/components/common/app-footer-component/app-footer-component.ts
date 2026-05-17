import { Component } from '@angular/core';

@Component({
  selector: 'app-app-footer-component',
  imports: [],
  templateUrl: './app-footer-component.html'
})
export class AppFooterComponent {
  currentYear = new Date().getFullYear();
}
