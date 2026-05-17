import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { UserProfileComponent } from '../user-profile-component/user-profile-component';
import { PlatformLogoComponent } from '../platform-logo/platform-logo';

@Component({
  selector: 'app-nav-toolbar-component',
  imports: [RouterLink, UserProfileComponent, PlatformLogoComponent],
  templateUrl: './nav-toolbar-component.html'
})
export class NavToolbarComponent {

}
