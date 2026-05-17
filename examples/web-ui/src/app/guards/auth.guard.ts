import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { MsalService } from '@azure/msal-angular';

export const authGuard: CanActivateFn = (route, state) => {
  const msalService = inject(MsalService);
  const router = inject(Router);

  const accounts = msalService.instance.getAllAccounts();
  console.log('[authGuard] url:', state.url, '| accounts:', accounts.length);

  if (accounts.length > 0) {
    return true;
  }

  console.log('[authGuard] No accounts, redirecting to /login');
  return router.createUrlTree(['/login']);
};
